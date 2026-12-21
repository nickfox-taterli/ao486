#include "network.h"
#include <cassert>
#include <sys/socket.h>
#include <unistd.h>

// 只连到本机临时端口. 先核对 ARP, 回一个地址, 再检查送进网卡的 TCP 目标.
int main() {
    sockaddr_in host{};
    host.sin_family=AF_INET;
    host.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
    socklen_t len=sizeof(host);
    int fd=socket(AF_INET,SOCK_STREAM,0);
    assert(fd>=0 && bind(fd,reinterpret_cast<sockaddr*>(&host),len)==0);
    assert(!getsockname(fd,reinterpret_cast<sockaddr*>(&host),&len));
    close(fd);
    Ne2000 card;
    Network stack(card,ntohs(host.sin_port));
    card.cmd=0x22;
    card.rcr=4;
    card.tcr=0;
    card.begin=card.page1[7]=0x4c;
    card.end=0x80;
    card.boundary=0x7f;
    fd=socket(AF_INET,SOCK_STREAM,0);
    assert(fd>=0 && !connect(fd,reinterpret_cast<sockaddr*>(&host),len));
    auto packet=[&](unsigned count) {
        unsigned offset=card.page1[7]*256-0x4000+4;
        for(unsigned i=0;i<200 && card.received<count;i++) {
            stack.poll();
            usleep(1000);
        }
        assert(card.received>=count);
        return card.ram.data()+offset;
    };
    const u8 addr[]={10,0,2,15};
    const u8 *arp=packet(1);
    assert(arp[12]==8 && arp[13]==6 && arp[21]==1 && !memcmp(arp+38,addr,4));
    u8 answer[60]{};
    memcpy(answer,arp,42);
    memcpy(answer,arp+6,6);
    memcpy(answer+6,card.page1+1,6);
    answer[21]=2;
    memcpy(answer+32,arp+22,10);
    memcpy(answer+22,card.page1+1,6);
    memcpy(answer+28,addr,4);
    stack.send(answer,sizeof(answer));
    const u8 *tcp=packet(2);
    assert(!memcmp(tcp,card.page1+1,6) && tcp[12]==8 && tcp[13]==0 && tcp[23]==6);
    assert(!memcmp(tcp+30,addr,4) && tcp[36]==0 && tcp[37]==80);
    close(fd);
    puts("TCP -> ARP -> NE2000 PASS");
}
