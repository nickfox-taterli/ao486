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
    u8 *ptr=nullptr;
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
        bytes=mem.ram.size();
        void *p=mmap(nullptr,bytes,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0x10000000);
        close(fd);
        if(p==MAP_FAILED) throw std::runtime_error("映射 HP0 的 DDR 失败");
        ptr=static_cast<u8*>(p);
        mem.ram.move_to(ptr);
        __sync_synchronize();
    }
    ~Shared() { if(ptr) munmap(ptr,bytes); }
};
