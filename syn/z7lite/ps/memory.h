#pragma once
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <vector>

using u8 = uint8_t;
using u16 = uint16_t;
using u32 = uint32_t;
using u64 = uint64_t;

enum Request : u32 { Idle, Fetch, Load, Store, Check, In, Out };
enum Flags : u32 {
    User=1<<7, Write=1<<8, Paging=1<<9, Protect=1<<10, Align=1<<11, Front=1<<12,
    Pending=1<<13, Accepted=1<<14, Running=1<<15, Mapping=1<<16, BusError=1<<17, IdeRead=1<<18
};
enum Result : u32 { Page=16, Alignment=32, Retry=64, Mapped=1<<11 };

// 先在普通内存里准备引导盘和 ROM. 确认 PL 版本和预留区之后再整体搬过去.
class GuestRam {
    std::vector<u8> local;
    u8 *shared=nullptr;
    size_t bytes;
public:
    explicit GuestRam(size_t n) : local(n), bytes(n) {}
    size_t size() const { return bytes; }
    u8 *data() { return shared ? shared : local.data(); }
    const u8 *data() const { return shared ? shared : local.data(); }
    const u8 &operator[](size_t i) const { return data()[i]; }
    u8 &operator[](size_t i) { return data()[i]; }
    void move_to(u8 *p) {
        memcpy(p,local.data(),bytes);
        shared=p;
        std::vector<u8>().swap(local);
    }
};

struct Memory {
    static constexpr u32 video_base=0xe0000000, video_size=8u<<20;
    // 这 8 MiB 在 HP0 模式下可以借给显卡. 同地址的普通内存仍保留在 PS.
    static constexpr u32 video_slot=64u<<20;
    // Win95 启动会反复访问 64 MiB 附近. 把这段换到 32 MiB, 让较少用到的地址留在 ARM.
    static constexpr u32 shadow=32u<<20;
    static_assert(shadow+video_size<=video_slot);
    bool fast_video=false;
    u8 *pixels=nullptr;
    u32 bank_offset=video_size;
    GuestRam ram;
    bool in_slot(u32 a) const { return pixels && a-video_slot<video_size; }
    bool in_shadow(u32 a) const { return pixels && a-shadow<video_size; }
    u32 mapped_ram(u32 a) const { return in_slot(a) ? shadow+(a-video_slot) : a; }
    u32 guest_ram(u32 a) const { return in_shadow(a) ? video_slot+(a-shadow) : a; }
    bool lfb(u32 a) const { return pixels && a-video_base<video_size; }
    u32 linear(u32 a) const { return video_slot+(a-video_base); }
    u64 video_maps=0, soft_ram=0;
    bool video_address(u32 a) const {
        return !flat && ((a>=0xa0000 && a<0xc0000) || (a-video_base<video_size));
    }
    u32 mask = ~0u;
    bool protect_rom = true, flat = false, video_shadow = false;
    bool readonly(u32 a) const {
        return protect_rom && a>=(video_shadow ? 0xd0000u : 0xc0000u) && a<0x100000;
    }
    u64 walks = 0, faults = 0, retries = 0;
    // PL 只缓存 PS 确认过的普通内存. 用物理块追踪代码写入, 不受虚拟地址别名影响.
    std::vector<u8> executable;
    bool cache=false, flush=false, bypass=false, direct=false;
    u64 maps=0;
    // 每次访问最多改两对页表项和两段数据, 只让 PL 扔掉碰过的行.
    u32 dirty[8]{}, edits=0;
    void changed(u32 a,u32 n) {
        if(!direct || edits>=7) { flush=true; return; }
        dirty[edits++]=a;
        if(((a+n-1)^a)&~15u) dirty[edits++]=a+n-1;
    }
    void stored(u32 a,u32 n) {
        // 跨页写和 A0000h 窗口都由 ARM 代写, 让 PL 丢掉它刚才读过的那条缓存行.
        if(lfb(a)) changed(linear(a),n);
        else if(!flat && a>=0xa0000 && a<0xc0000) {
            if(pixels && a<0xb0000 && bank_offset+a-0xa0000<video_size)
                changed(video_slot+bank_offset+a-0xa0000,n);
        } else if(a<ram.size() && !in_shadow(a) && !readonly(a)) changed(mapped_ram(a),n);
    }
    explicit Memory(unsigned mb) : ram(mb << 20), executable(mb << 13) {}
    void code(u32 a,u32 n) {
        executable[a>>7]=1;
        executable[(a+n-1)>>7]=1;
    }
    void modified(u32 a,u32 n) {
        if(executable[a>>7] || executable[(a+n-1)>>7]) {
            flush=true;
            executable[a>>7]=0;
            executable[(a+n-1)>>7]=0;
        }
    }
    void a20(bool on) {
        u32 next=on ? ~0u : ~(1u<<20);
        if(mask!=next) flush=true;
        mask=next;
    }

    // 上电从 0xfffffff0 取指. 低端 ROM 同时映射到最顶上的 64 KiB.
    u32 phys(u32 a) const {
        return a >= 0xffff0000 ? (a & 0xfffff) : (a & mask);
    }
    u32 pte(u32 a) const {
        a = phys(a);
        u32 v = 0xffffffff;
        if (a <= ram.size() - 4) memcpy(&v, &ram[a], 4);
        return v;
    }
    void mark(u32 a, u8 bits) {
        a = phys(a);
        if (a < ram.size() && (a < 0xa0000 || a >= 0x100000) && (ram[a]&bits)!=bits) {
            ram[a] |= bits;
            if(!in_shadow(a)) changed(mapped_ram(a),1);
        }
    }
    // 486 两级 4 KiB 页表. 权限取两级交集, CR0.WP 只改变内核写保护.
    u32 translate(u32 &a, u32 status, u32 cr3) {
        if (status & Paging) {
            ++walks;
            u32 d = cr3 + ((a >> 20) & 0xffc);
            u32 pde = pte(d);
            u32 t = (pde & ~4095u) | ((a >> 10) & 0xffc);
            u32 p = (pde & 1) ? pte(t) : 0;
            u32 rights = pde & p;
            bool user = status & User;
            bool wr = status & Write;
            if (!(rights & 1) || (user && !(rights & 4)) ||
                (wr && (user || (status & Protect)) && !(rights & 2))) {
                ++faults;
                return Page | ((unsigned(user)*4 + unsigned(wr)*2 + (rights & 1)) << 7);
            }
            // 推测取指时别提前改 A/D 位. 等前面的指令走完再请求一次.
            u8 bits = wr ? 0x60 : 0x20;
            if (!(pde & 0x20) || (p & bits) != bits) {
                if (!(status & Front)) { ++retries; return Retry; }
                mark(d, 0x20);
                mark(t, bits);
            }
            a = (p & ~4095u) | (a & 4095);
        }
        a = phys(a);
        return 0;
    }

    template<class Video> u64 get(Video &video, u32 a, u32 n) const {
        u64 v = 0;
        if (video_address(a)) {
            for (u32 i=0;i<n;++i) v |= u64(video.read(a+i)) << (8*i);
        } else if (a < ram.size()) {
            memcpy(&v, ram.data()+a, n);
        } else {
            v = ~0ull >> (64 - 8*n);
        }
        return v;
    }
    template<class Video> void put(Video &video, u32 a, u32 n, u32 v) {
        if (video_address(a)) {
            for (u32 i=0;i<n;++i) video.write(a+i, u8(v >> (8*i)));
        } else if (a < ram.size() && !readonly(a)) {
            memcpy(ram.data()+a, &v, n);
        }
    }

    // 跨页写一定先把两边都查完, 第二页缺页时第一页不能留半次写.
    template<class Video> u32 cycle(Video &video, u32 status, u32 cr3, u32 addr, u64 &value) {
        u32 op = status & 7;
        u32 n = (status >> 3) & 15;
        if ((op == Load || op == Store) && (status & Align) && (status & User) &&
            ((n == 2 && (addr & 1)) || (n == 4 && (addr & 3)))) return Alignment;
        u32 a = addr;
        u32 fault = translate(a, status, cr3);
        if (fault) { value=addr; return fault; }
        if (op == Check) return 0;
        u32 first = std::min(n, 4096 - (addr & 4095));
        if (op == Fetch) n = first;
        u32 b = addr + first;
        if (first != n) {
            fault = translate(b, status, cr3);
            if (fault) { value=addr+first; return fault; }
        }
        if (direct) {
            // 只有这页能放进 HP0 的窗口, 也确实允许这种访问, 才发回物理页号.
            // 含写意图的读也不能把只读 ROM 变成可写页.
            bool vga=!flat && a>=0xa0000 && a<0xc0000;
            bool rom=readonly(a);
            bool regular=a<ram.size() && !in_shadow(a) && !vga && !(rom && (status&Write));
            if ((status&Mapping) && first==n && (regular || lfb(a))) {
                ++maps;
                if(regular) value=mapped_ram(a)>>12;
                else {
                    ++video_maps;
                    value=linear(a)>>12;
                }
                return Mapped;
            }
            if (a<ram.size() && in_shadow(a)) ++soft_ram;
            if (op==Store) {
                stored(a,first);
                if(first!=n) stored(b,n-first);
            }
        } else if (cache) {
            bypass = a>=ram.size() || (a>=0xa0000 && a<0xc0000) || first!=n;
            if (op==Store && readonly(a)) bypass=true;
            if (op==Fetch && !bypass && n==8) code(a,n);
            if (op==Store) {
                if (a<ram.size()) modified(a,first);
                if (n!=first && b<ram.size()) modified(b,n-first);
            }
        }
        if (op == Store) {
            put(video,a,first,u32(value));
            if (n != first) put(video,b,n-first,u32(value >> (first*8)));
        } else {
            value = get(video,a,first);
            if (n != first) value |= get(video,b,n-first) << (first*8);
        }
        return n;
    }
};
