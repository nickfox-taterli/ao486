#pragma once
#include "ne2000.h"
#include <chrono>
#include <cstdio>
#include <dlfcn.h>
#include <list>
#include <stdexcept>
#include <string>
#include <poll.h>
#include <libslirp.h>

// 只有指定了 --http 才加载 libslirp. 客机不改板上的路由, 也不用给 eth0 切桥接模式.
class Network final : public Ne2000::Link {
    struct Library {
        void *handle=dlopen("libslirp.so.0",RTLD_NOW|RTLD_LOCAL);
        template<class F> F find(const char *name) {
            if(!handle) throw std::runtime_error("联网需要在板上安装 libslirp0");
            auto f=reinterpret_cast<F>(dlsym(handle,name));
            if(!f) throw std::runtime_error(std::string("libslirp 少了接口 ")+name);
            return f;
        }
        ~Library() { if(handle) dlclose(handle); }
    } lib;
    decltype(&slirp_new) open=lib.find<decltype(open)>("slirp_new");
    decltype(&slirp_cleanup) close=lib.find<decltype(close)>("slirp_cleanup");
    decltype(&slirp_input) input=lib.find<decltype(input)>("slirp_input");
    decltype(&slirp_add_hostfwd) forward=lib.find<decltype(forward)>("slirp_add_hostfwd");
    decltype(&slirp_pollfds_fill) fill=lib.find<decltype(fill)>("slirp_pollfds_fill");
    decltype(&slirp_pollfds_poll) handle=lib.find<decltype(handle)>("slirp_pollfds_poll");
    Ne2000 &nic;
    SlirpCb cb{};
    Slirp *net;
    std::vector<pollfd> fds;
    struct Alarm {
        SlirpTimerCb callback;
        void *arg;
        int64_t when;
    };
    std::list<Alarm> alarms;
    static int64_t now(void *) {
        using namespace std::chrono;
        return duration_cast<nanoseconds>(steady_clock::now().time_since_epoch()).count();
    }
    static Network &self(void *p) { return *static_cast<Network*>(p); }
    static int add_fd(int fd,int events,void *p) {
        short e=0;
        if(events&SLIRP_POLL_IN) e|=POLLIN;
        if(events&SLIRP_POLL_OUT) e|=POLLOUT;
        if(events&SLIRP_POLL_PRI) e|=POLLPRI;
        auto &v=self(p).fds;
        v.push_back({fd,e,0});
        return int(v.size()-1);
    }
    static int ready(int i,void *p) {
        short e=self(p).fds.at(i).revents;
        int result=0;
        if(e&POLLIN) result|=SLIRP_POLL_IN;
        if(e&POLLOUT) result|=SLIRP_POLL_OUT;
        if(e&POLLPRI) result|=SLIRP_POLL_PRI;
        if(e&(POLLERR|POLLNVAL)) result|=SLIRP_POLL_ERR;
        if(e&POLLHUP) result|=SLIRP_POLL_HUP;
        return result;
    }
public:
    Network(Ne2000 &card,int port) : nic(card) {
        if(port<1 || port>65535) throw std::runtime_error("端口号超出范围");
        cb.send_packet=[](const void *data,size_t len,void *p) -> slirp_ssize_t {
            self(p).nic.receive(static_cast<const u8*>(data),len);
            return len;
        };
        cb.guest_error=[](const char *msg,void *) { fprintf(stderr,"slirp %s\n",msg); };
        cb.clock_get_ns=now;
        cb.timer_new=[](SlirpTimerCb fn,void *arg,void *p) -> void* {
            auto &q=self(p).alarms;
            q.push_back({fn,arg,-1});
            return &q.back();
        };
        cb.timer_free=[](void *timer,void *p) {
            self(p).alarms.remove_if([=](Alarm &a){return &a==timer;});
        };
        cb.timer_mod=[](void *timer,int64_t ms,void *) { static_cast<Alarm*>(timer)->when=ms; };
        cb.register_poll_fd=[](int,void *) {};
        cb.unregister_poll_fd=[](int,void *) {};
        cb.notify=[](void *) {};
        SlirpConfig cfg{};
        cfg.version=4;
        cfg.restricted=1;
        cfg.in_enabled=true;
        cfg.disable_dns=true;
        // Linux 用静态地址. Windows 95 的 TCP/IP 驱动向这条私有链路要地址.
        cfg.disable_dhcp=false;
        cfg.disable_host_loopback=true;
        cfg.vnetwork.s_addr=inet_addr("10.0.2.0");
        cfg.vnetmask.s_addr=inet_addr("255.255.255.0");
        cfg.vhost.s_addr=inet_addr("10.0.2.2");
        cfg.vdhcp_start.s_addr=inet_addr("10.0.2.15");
        cfg.vnameserver.s_addr=inet_addr("10.0.2.3");
        net=open(&cfg,&cb,this);
        if(!net) throw std::runtime_error("创建客机网络失败");
        in_addr loopback{htonl(INADDR_LOOPBACK)};
        if(forward(net,0,loopback,port,cfg.vdhcp_start,80)<0) {
            close(net);
            throw std::runtime_error("不能在板上监听指定端口");
        }
        fprintf(stderr,"NE2000 IRQ10 127.0.0.1:%d -> 10.0.2.15:80\n",port);
        nic.link=this;
    }
    ~Network() override { nic.link=nullptr; close(net); }
    void send(const u8 *data,size_t len) override { input(net,data,int(len)); }
    void poll() override {
        fds.clear();
        uint32_t timeout=0;
        fill(net,&timeout,add_fd,this);
        int status=::poll(fds.data(),fds.size(),0);
        handle(net,status<0,ready,this);
        // 回调有权删除自己的定时器, 下一轮重新找, 不保留旧迭代器.
        if(alarms.empty()) return;
        int64_t ms=now(nullptr)/1000000;
        auto due=[=](const Alarm &a){return a.when>=0 && a.when<=ms;};
        auto it=std::find_if(alarms.begin(),alarms.end(),due);
        if(it!=alarms.end()) {
            it->when=-1;
            it->callback(it->arg);
        }
    }
};
