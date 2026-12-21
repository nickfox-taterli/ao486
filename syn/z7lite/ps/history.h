#pragma once
#include "memory.h"
#include <cstdio>
#include <stdexcept>
#include <string>

// 调系统启动时, 只留最近一段请求. 一旦退出分页模式就落盘, 免得被后面的死循环冲掉.
class History {
    struct Event {
        u32 mode, ip, status, address, high, low, cr3, result;
    };
    static constexpr u32 capacity=32768;
    std::vector<Event> log;
    std::string name;
    u32 pos=0, count=0, dump_id=0;
    bool was_paged=false;

public:
    explicit History(const std::string &base) : log(capacity), name(base) {}
    void save() {
        if(!count || dump_id>=8) return;
        auto file=name+"-"+std::to_string(dump_id++)+".log";
        FILE *f=fopen(file.c_str(),"w");
        if(!f) throw std::runtime_error("无法写入访存记录");
        for(u32 i=count;i;--i) {
            auto &e=log[(pos-i)&(capacity-1)];
            fprintf(f,"%04x:%08x %04x %04x %08x %08x%08x %08x %x\n",e.mode&65535,
                    e.ip,e.mode>>16,e.status,e.address,e.high,e.low,e.cr3,e.result);
        }
        fclose(f);
        fprintf(stderr,"history=%s records=%u\n",file.c_str(),count);
        count=0;
    }
    template<class Bus> void record(Bus &bus,u32 status,u32 addr,u64 value,u32 cr3,u32 result) {
        u32 op=status&7;
        if(op==In || op==Out) {
            if(!was_paged) return;
        } else {
            if(!(status&Paging)) {
                if(was_paged) save();
                was_paged=false;
                return;
            }
            was_paged=true;
        }
        if(dump_id>=8) return;
        auto &e=log[pos];
        e={bus.read(5),bus.read(4),status,addr,u32(value>>32),u32(value),cr3,result};
        pos=(pos+1)&(capacity-1);
        if(count<capacity) ++count;
    }
};
