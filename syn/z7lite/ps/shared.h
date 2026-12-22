#pragma once
#include "memory.h"
#include <array>
#include <filesystem>
#include <fstream>
#include <stdexcept>
#include <fcntl.h>
#include <unistd.h>
#include <sys/mman.h>

// HP0 固定接这 128 MiB. 核对本次启动实际用的设备树, 不能猜内核给谁分了内存.
class Shared {
    u8 *ptr=nullptr, *screen=nullptr;
    size_t bytes=0;
    static bool reserved() {
        namespace fs=std::filesystem;
        const fs::path root="/proc/device-tree/reserved-memory";
        if(!fs::is_directory(root)) return false;
        const std::array<u8,8> target={0x10,0,0,0,0x08,0,0,0};
        for(const auto &entry:fs::directory_iterator(root)) {
            if(!entry.is_directory() || !fs::exists(entry.path()/"no-map")) continue;
            std::ifstream f(entry.path()/"reg",std::ios::binary);
            std::array<u8,8> reg;
            if(f.read(reinterpret_cast<char*>(reg.data()),8) && f.peek()==EOF && reg==target)
                return true;
        }
        return false;
    }
public:
    void share(Memory &mem) {
        if(!reserved() || mem.ram.size()>0x08000000)
            throw std::runtime_error("没有匹配的 128 MiB 预留区, 可用 --no-cache 走 GP0");
        int fd=open("/dev/mem",O_SYNC|O_RDWR);
        if(fd<0) throw std::runtime_error("打不开 /dev/mem");
        bool ok=map(mem,fd,0x10000000);
        close(fd);
        if(!ok) throw std::runtime_error("映射 HP0 的 DDR 失败");
    }
    // 仿真时用同样大小的稀疏文件代替板上的 DDR.
    bool map(Memory &mem,int fd,off_t start) {
        constexpr int rw=PROT_READ|PROT_WRITE;
        bytes=mem.ram.size();
        if(mem.fast_video) {
            // 先占好自己的连续地址, 再把两边换成 DDR, 中间留下普通内存给客机.
            constexpr size_t slot=Memory::video_slot, end=slot+Memory::video_size;
            void *p=mmap(nullptr,bytes,rw,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
            if(p==MAP_FAILED) return false;
            ptr=static_cast<u8*>(p);
            int flags=MAP_SHARED|MAP_FIXED;
            if(mmap(ptr,std::min(slot,bytes),rw,flags,fd,start)==MAP_FAILED ||
               (bytes>end && mmap(ptr+end,bytes-end,rw,flags,fd,start+end)==MAP_FAILED))
                return false;
            p=mmap(nullptr,Memory::video_size,rw,MAP_SHARED,fd,start+slot);
            if(p==MAP_FAILED) return false;
            screen=static_cast<u8*>(p);
            memset(screen,0,Memory::video_size);
            mem.pixels=screen;
        } else {
            void *p=mmap(nullptr,bytes,rw,MAP_SHARED,fd,start);
            if(p==MAP_FAILED) return false;
            ptr=static_cast<u8*>(p);
        }
        mem.ram.move_to(ptr);
        __sync_synchronize();
        return true;
    }
    ~Shared() {
        if(ptr) munmap(ptr,bytes);
        if(screen) munmap(screen,Memory::video_size);
    }
};
