#pragma once
#include "memory.h"
#include "history.h"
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
    void tick() {
        dut.clk = 0;
        dut.eval();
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
struct Bus {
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
    u64 counts[7] = {};
    u64 polls = 0, irqs = 0;
    bool verbose = false;
    std::unique_ptr<History> history;
    u64 purges=0;
    bool accelerated=false;
    void reset(Memory &mem,bool enabled=true) {
        u32 id=bus.read(8);
        accelerated=id==0x5a374102;
        if(!accelerated && id != 0x5a374101) throw std::runtime_error("PL 版本不符, 请先装入 pc 位流");
        bus.write(0,0);
        for(int i=0;i<8;++i) bus.read(0);
        bus.write(0,1);
        mem.cache=enabled && accelerated;
        if(accelerated) bus.write(7,mem.cache);
    }
    void trace() {
        u32 ip=bus.read(4), mode=bus.read(5), ax=bus.read(6), sp=bus.read(7);
        fprintf(stderr,"cs:ip=%04x:%08x mode=%04x eax=%08x esp=%08x status=%04x\n",
                mode&65535,ip,mode>>16,ax,sp,bus.read(0));
    }
    void stats(const Memory &mem) {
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
        else result = pc.mem.cycle(pc.video,status,cr3,addr,value);
        if(history) history->record(bus,status,addr,value,cr3,result);
        if(verbose) fprintf(stderr,"%04x a=%08x v=%016llx result=%x\n",status,addr,
                            (unsigned long long)value,result);
        // 写命令完成前就通知 PL 作废旧副本, 不能等下一轮轮询.
        if(pc.mem.cache && pc.mem.flush) {
            bus.write(7,1);
            ++purges;
            pc.mem.flush=false;
        }
        if(result & (Page | Retry | Alignment)) {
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
