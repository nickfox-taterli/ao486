#pragma once
#include "memory.h"
#include <cstdio>
#include <fcntl.h>
#include <stdexcept>
#include <string>
#include <sys/file.h>
#include <unistd.h>

// 给同板的 Go 进程留一份完整画面. 连着读两次时只需拿中间被写过的行.
// 两边都锁这一份文件, 换分辨率或切出真彩色时另起一份, 不截短读者还在用的文件.
class Bands {
    int fd=-1;
    u32 w=0,h=0;
    u64 seq=0;
    void write_at(const void *data,size_t bytes,off_t offset) {
        if(pwrite(fd,data,bytes,offset)!=ssize_t(bytes))
            throw std::runtime_error("写共享画面失败");
    }
public:
    Bands()=default;
    Bands(const Bands &)=delete;
    Bands &operator=(const Bands &)=delete;
    ~Bands() { reset(); }
    void reset() {
        if(fd>=0) close(fd);
        fd=-1;
    }

    void update(const std::string &path,const u8 *pixels,u32 width,u32 height,u32 first,u32 rows) {
        bool fresh=fd<0 || width!=w || height!=h;
        if(fresh) {
            reset();
            auto temp=path+".bands";
            fd=open(temp.c_str(),O_WRONLY|O_CREAT|O_TRUNC|O_CLOEXEC,0600);
            if(fd<0) throw std::runtime_error("创建共享画面失败");
            w=width;
            h=height;
            first=0;
            rows=h;
        }
        if(!rows || first>=h || rows>h-first) throw std::runtime_error("共享画面行数不对");
        if(flock(fd,LOCK_EX)) throw std::runtime_error("锁定共享画面失败");
        // 序号 0 表示中途退出过, 别把没写完的画面当作新的一帧.
        const u64 invalid=0;
        write_at(&invalid,8,16);
        if(++seq==0) ++seq;
        const u32 header[]={0x31524256,w,h,32,u32(seq),u32(seq>>32),first,rows};
        u32 offset=first*w*4;
        write_at(pixels+offset,rows*w*4,sizeof(header)+offset);
        write_at(header,sizeof(header),0);
        if(flock(fd,LOCK_UN)) throw std::runtime_error("解锁共享画面失败");
        if(fresh && rename((path+".bands").c_str(),path.c_str()))
            throw std::runtime_error("发布共享画面失败");
    }
};
