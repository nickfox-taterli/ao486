#include "network.h"
#include <cassert>
#include <sys/socket.h>
#include <unistd.h>

// 客机还没地址, 发一份只带消息类型的 DHCP Discover. 验证私网会发给它哪个 IP.
static void discover(Network &stack, Ne2000 &card) {
    u8 frame[14+20+8+300]{};
    memset(frame,0xff,6);
    memcpy(frame+6,card.page1+1,6);
    frame[12]=8;
    u8 *ip=frame+14, *udp=ip+20, *boot=udp+8;
    auto word=[](u8 *p,u16 value) { p[0]=value>>8; p[1]=value; };
    ip[0]=0x45;
    word(ip+2,20+8+300);
    ip[8]=64;
    ip[9]=17;
    memset(ip+16,0xff,4);
    u32 sum=0;
    for(int i=0;i<20;i+=2) sum+=ip[i]*256+ip[i+1];
    while(sum>>16) sum=(sum&65535)+(sum>>16);
    word(ip+10,~sum);
    word(udp,68);
    word(udp+2,67);
    word(udp+4,308);
    boot[0]=boot[1]=1;
    boot[2]=6;
    word(boot+4,0x486);
    boot[10]=0x80;
    memcpy(boot+28,card.page1+1,6);
    const u8 options[]={99,130,83,99,53,1,1,255};
    memcpy(boot+236,options,sizeof(options));
    stack.send(frame,sizeof(frame));
}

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
    auto *ip=card.ram.data()+card.page1[7]*256-0x4000+4+14;
    u64 before=card.received;
    discover(stack,card);
    for(int i=0;i<200 && card.received==before;i++) { stack.poll(); usleep(1000); }
    assert(card.received>before && ip[9]==17);
    auto *boot=ip+20+8;
    assert(boot[0]==2 && boot[4]==4 && boot[5]==0x86 && !memcmp(boot+16,addr,4));
    assert(boot[240]==53 && boot[241]==1 && boot[242]==2);
    puts("DHCP 10.0.2.15 PASS");
}
