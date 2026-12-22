#pragma once
#include "memory.h"
#include "history.h"
#include "ide.h"
#include <memory>
#include <cstdio>
#include <cstdlib>
#include <stdexcept>
#include <fcntl.h>
#include <unistd.h>
#include <sys/mman.h>

#ifdef MODEL
#include "Vz7_pc.h"
struct Bus {
    Vz7_pc dut;
    u64 cycles = 0;
#ifdef MODEL_HP
    Memory *ddr=nullptr;
    u32 address=0, delay=0, enables=0, word=0;
    std::vector<u8> screen;
    void share(Memory &mem) {
        ddr=&mem;
        if(mem.fast_video) {
            screen.assign(Memory::video_size,0);
            mem.pixels=screen.data();
        }
    }
    // 和 PS 页表遍历共用同一份 RAM. 插入等待周期, 每拍只搬四个字节.
    void beat() {
        dut.ddr_rsp=0;
        if(!delay || --delay>3) return;
        auto *ptr=ddr->in_slot(address) ? ddr->pixels+(address-Memory::video_slot) : ddr->ram.data()+ddr->guest_ram(address);
        if(enables) {
            for(int i=0;i<4;i++) if(enables&(1u<<i)) ptr[i]=u8(word>>(8*i));
            dut.ddr_rsp=2ull<<32;
            delay=0;
        } else {
            memcpy(&word,ptr,4);
            dut.ddr_rsp=(u64(delay ? 1 : 3)<<32)|word;
            address+=4;
        }
    }
    void issue(u64 req) {
        if(!(req>>61)) return;
        if(!ddr || delay || req>>61==3) throw std::runtime_error("HP0 重叠请求");
        address=(req>>34)&0x07fffffc;
        enables=(req>>62) ? 0 : req&15;
        word=u32(req>>4);
        if(!enables) address&=~15u;
        if(!ddr->in_slot(address) && ddr->guest_ram(address)>=ddr->ram.size()) throw std::runtime_error("HP0 越界");
        delay=6+(cycles&3);
    }
#else
    void share(Memory &) { throw std::runtime_error("模型没启用 HP0"); }
#endif
    void tick() {
        dut.clk = 0;
#ifdef MODEL_HP
        beat();
#endif
        dut.eval();
#ifdef MODEL_HP
        if(dut.rst_n) issue(dut.ddr_req);
#endif
        dut.clk = 1;
        dut.eval();
        ++cycles;
    }
    Bus() {
        dut.rst_n = 0;
        dut.wr_en = 0;
        for(int i=0;i<6;i++) tick();
        dut.rst_n = 1;
        tick();
    }
    ~Bus() { dut.final(); }
    u32 read(u32 i) {
        dut.rd_reg = i;
        tick();
#ifdef MODEL_HP
        // 第 14 个寄存器在 z7_top 里接 HP0 的忙信号, 仿真由上面的延时计数代替.
        if(i==14) return (dut.rd_data&~1u)|(delay!=0);
#endif
        return dut.rd_data;
    }
    void write(u32 i,u32 v) {
        dut.wr_en = 1;
        dut.wr_reg = i;
        dut.wr_data = v;
        tick();
        dut.wr_en = 0;
        tick();
    }
};
#else
#include "shared.h"
struct Bus : Shared {
    volatile u32 *base;
    Bus() {
        int fd = open("/dev/mem", O_RDWR|O_SYNC);
        if(fd < 0) throw std::runtime_error("打不开 /dev/mem");
        void *p = mmap(nullptr,4096,PROT_WRITE|PROT_READ,MAP_SHARED,fd,0x43c10000);
        close(fd);
        if(p == MAP_FAILED) throw std::runtime_error("映射 GP0 失败");
        base = static_cast<volatile u32 *>(p);
    }
    ~Bus() { munmap(const_cast<u32 *>(base),4096); }
    u32 read(u32 i) { return base[i]; }
    void write(u32 i,u32 v) { base[i]=v; }
};
#endif

// 只有一个在途请求. 看到状态非空之后才读参数, 最后一下写就是回执.
struct Service {
    Bus bus;
    IdeBuffer ide;
    u64 counts[7] = {};
    u64 polls = 0, irqs = 0;
    bool verbose = false;
    std::unique_ptr<History> history;
    u64 purges=0;
    bool accelerated=false, hp=false, live=false;
    u32 hz=0;
    void halt() {
        bus.write(0,0);
        live=false;
        for(int i=0;i<8;++i) bus.read(0);
        if(hp) for(int i=0;bus.read(14)&1;++i)
            if(i==5000) throw std::runtime_error("等 HP0 排空超时");
    }
    ~Service() { if(live) bus.write(0,0); }
    // 单独看版本和时钟不需要打断正在跑的客机.
    u32 identify() {
        u32 id=bus.read(8);
        hp=id==0x5a374103 || id==0x5a374104;
        accelerated=hp || id==0x5a374102;
        if(!accelerated && id != 0x5a374101) throw std::runtime_error("PL 版本不符, 请先装入 pc 位流");
        hz=id==0x5a374104 ? bus.read(15) : accelerated ? 33333333u : 25000000u;
        return id;
    }
    void reset(Memory &mem,bool enabled=true) {
        identify();
        halt();
        mem.cache=enabled && accelerated;
        mem.direct=mem.cache && hp;
        if(mem.fast_video && !mem.direct) throw std::runtime_error("显存直连需要启用 HP0");
        if(mem.direct) bus.share(mem);
        bus.write(0,1);
        live=true;
        if(accelerated) bus.write(7,mem.cache);
    }
    void trace() {
        u32 ip=bus.read(4), mode=bus.read(5), ax=bus.read(6), sp=bus.read(7);
        fprintf(stderr,"cs:ip=%04x:%08x mode=%04x eax=%08x esp=%08x status=%04x\n",
                mode&65535,ip,mode>>16,ax,sp,bus.read(0));
    }
    void stats(const Memory &mem) {
        if(hp) fprintf(stderr,"hp=%d maps=%llu ifill=%u dfill=%u hp_store=%u\n",
            mem.direct,(unsigned long long)mem.maps,bus.read(11),bus.read(12),bus.read(13));
        if(accelerated) fprintf(stderr,"cache=%d ihit=%u dhit=%u flush=%llu\n",
            mem.cache,bus.read(9),bus.read(10),(unsigned long long)purges);
        fprintf(stderr,"poll=%llu fetch=%llu read=%llu write=%llu check=%llu in=%llu out=%llu "
                "irq=%llu walk=%llu fault=%llu retry=%llu\n",
                (unsigned long long)polls,(unsigned long long)counts[1],(unsigned long long)counts[2],
                (unsigned long long)counts[3],(unsigned long long)counts[4],(unsigned long long)counts[5],
                (unsigned long long)counts[6],(unsigned long long)irqs,(unsigned long long)mem.walks,
                (unsigned long long)mem.faults,(unsigned long long)mem.retries);
    }
    template<class PC> void step(PC &pc) {
        ++polls;
        u32 status = bus.read(0);
        if(status & BusError) throw std::runtime_error("HP0 传输失败, 请检查 DDR 和 PS 配置");
        if(status & Accepted) {
            ++irqs;
            pc.ack();
            bus.write(4,0);
        }
        if(!(status & Pending)) {
            int vector = pc.interrupt();
            if(vector >= 0) bus.write(4, 0x100 | vector);
        }
        u32 op = status & 7;
        if(!op) return;
        u32 n = (status >> 3) & 15;
        if(op > Out || !n || n > 8 || (n > 4 && op != Fetch && op != Load))
            throw std::runtime_error("PL 请求损坏");
        counts[op]++;
        u32 addr = bus.read(1);
        u64 value = (op == Store || op == Out) ? bus.read(2) : 0;
        // OUT AL 和 OUT AX 也会带着 EAX 的高位, 外设只该看本次写出的字节.
        if(op == Out && n<4) value &= (1u<<(8*n))-1;
        u32 result = n;
        pc.mem.bypass=false;
        u32 cr3=((op<In) && (status & Paging)) ? bus.read(3) : 0;
        if(op>=In && (status&IdeRead) && pc.mem.direct) ide.prepare(bus,op,addr,n);
        if(op == In) value = pc.in(addr,n);
        else if(op == Out) {
            pc.out(addr,n,u32(value));
            // IF 关着时 PIC 仍可能在等应答. 重新设向量或屏蔽以后, 老向量不能再送进去.
            // CPU 正等这次 OUT 完成, 趁现在更新向量, 不和 INTA 抢同一拍.
            if((addr & ~1u)==0x20 || (addr & ~1u)==0xa0) {
                int vector=pc.interrupt();
                bus.write(4,vector<0 ? 0 : (0x100|vector));
            }
        }
        else {
            if(pc.mem.direct) __sync_synchronize();
            result = pc.mem.cycle(pc.video,status,cr3,addr,value);
        }
        if(history) history->record(bus,status,addr,value,cr3,result);
        if(verbose) fprintf(stderr,"%04x a=%08x v=%016llx result=%x\n",status,addr,
                            (unsigned long long)value,result);
        // 写命令完成前就通知 PL 作废旧副本, 不能等下一轮轮询.
        if(pc.mem.direct) {
            __sync_synchronize();
            if(!pc.mem.flush)
                for(u32 i=0;i<pc.mem.edits;++i) bus.write(9,pc.mem.dirty[i]);
            pc.mem.edits=0;
        }
        if(pc.mem.cache && pc.mem.flush) {
            bus.write(7,1);
            ++purges;
            pc.mem.flush=false;
        }
        if(result==Mapped) {
            // 这次只填页号, 事务本身会由 PL 执行, 不能重复统计或回复.
            --counts[op];
            bus.write(8,u32(value));
        } else if(result & (Page | Retry | Alignment)) {
            if(result & Page) bus.write(1,u32(value));
            bus.write(3,result);
        } else if(op == Store || op == Out || op == Check) {
            bus.write(3,pc.mem.bypass ? 1024 : 0);
        } else if(pc.mem.bypass) {
            bus.write(1,u32(value));
            bus.write(2,u32(value>>32));
            bus.write(3,result|1024);
        } else if(result == n && n <= 4) {
            bus.write(5,u32(value));
        } else {
            bus.write(1,u32(value));
            if(result == n) bus.write(6,u32(value >> 32));
            else {
                bus.write(2,u32(value >> 32));
                bus.write(3,result);
            }
        }
    }
};
