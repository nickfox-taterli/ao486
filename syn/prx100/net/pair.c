/* 这台 Linux 486 同时做浏览器的服务端和另一台 486 的客户端. 两趟都走板载网口. */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <net/if.h>
#include <netinet/tcp.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/sysinfo.h>
#include <sys/time.h>
#include <sys/utsname.h>
#include <unistd.h>
#include <stdio.h>
#include <string.h>
#include "service.h"

static unsigned serial;
static struct utsname os;
static FILE *com;

static void fatal(const char *why) {
    perror(why);
    if (com) fprintf(com, "PRX HTTP error, %s\n", why);
    exit(1);
}

static void set_ip(int fd, struct ifreq *ifc, unsigned long op, const char *ip) {
    struct sockaddr_in value = {.sin_family=AF_INET, .sin_addr.s_addr=inet_addr(ip)};
    memcpy(&ifc->ifr_addr, &value, sizeof(value));
    if (ioctl(fd, op, ifc)<0) fatal(ip);
}

static void configure(int fd) {
    struct ifreq ifc = {.ifr_name="eth0"};
    set_ip(fd, &ifc, SIOCSIFADDR, LOCAL);
    set_ip(fd, &ifc, SIOCSIFNETMASK, "255.255.255.0");
    if (ioctl(fd, SIOCGIFFLAGS, &ifc)<0) fatal("eth0");
    ifc.ifr_flags |= IFF_UP;
    if (ioctl(fd, SIOCSIFFLAGS, &ifc)<0) fatal("IFF_UP");
    if (ioctl(fd, SIOCGIFHWADDR, &ifc)<0) fatal("MAC");
    const unsigned char *mac=(unsigned char *)ifc.ifr_hwaddr.sa_data;
    printf("  eth0   %02x:%02x:%02x:%02x:%02x:%02x   NE2000   0x300   IRQ 10\n",
           mac[0],mac[1],mac[2],mac[3],mac[4],mac[5]);
}

static void timeout(int fd, int seconds) {
    struct timeval t = {.tv_sec=seconds};
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &t, sizeof(t));
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &t, sizeof(t));
}

int connect_peer(void) {
    int fd=socket(AF_INET,SOCK_STREAM,0);
    if (fd<0) return -1;
    timeout(fd,12);
    // 网卡的接收环只有 13 KiB. 把 TCP 窗口限在四个大包, 别让高速发送端一口气灌满它.
    int window=4*1460;
    if (setsockopt(fd,IPPROTO_TCP,TCP_WINDOW_CLAMP,&window,sizeof(window))) {
        close(fd);
        return -1;
    }
    struct sockaddr_in target={.sin_family=AF_INET,.sin_port=htons(8086),
                               .sin_addr.s_addr=inet_addr(PS)};
    if (!connect(fd,(struct sockaddr *)&target,sizeof(target))) return fd;
    close(fd);
    return -1;
}

void close_peer(int fd) {
    close(fd);
}

int describe(struct system_info *info) {
    struct sysinfo s;
    if (sysinfo(&s)) return 0;
    *info=(struct system_info){"Linux",os.machine,os.release,
        (unsigned)(s.totalram*s.mem_unit/1024),(unsigned)s.uptime};
    return 1;
}

void report(const char *result, uint32_t seed, const char *value) {
    char line[144];
    snprintf(line,sizeof(line)," %5u  %-10s %08x  %-13s   Port %u   Data %u   Err %u",
             ++serial,result,seed,value,probes,blocks,failures);
    puts(line);
    if (com) fprintf(com,"%s\n",line);
}

int main(void) {
    uint32_t leaf;
    __asm__ volatile ("cpuid" : "=a"(leaf), "=b"(cpu[0]), "=d"(cpu[1]), "=c"(cpu[2]) : "a"(0));
    if (uname(&os)) fatal("uname");
    com=fopen("/dev/ttyS0","w");
    if (com) setvbuf(com,NULL,_IOLBF,0);
    setvbuf(stdout,NULL,_IOLBF,0);
    int fd=socket(AF_INET,SOCK_STREAM,0);
    if (fd<0) fatal("socket");
    printf("\n  PRX100    Linux %s   %s   %.12s\n",os.release,os.machine,(char *)cpu);
    configure(fd);
    struct sockaddr_in host={.sin_family=AF_INET,.sin_port=htons(80),.sin_addr.s_addr=inet_addr(LOCAL)};
    int yes=1;
    setsockopt(fd,SOL_SOCKET,SO_REUSEADDR,&yes,sizeof(yes));
    if (bind(fd,(struct sockaddr *)&host,sizeof(host)) || listen(fd,8)) fatal("HTTP");
    puts("  " LOCAL ":80  <---- Ethernet ---->  " PS ":8086   Z7-Lite\n");
    if (com) fprintf(com,"PRX HTTP ready, %.12s %s " LOCAL ":80\n",(char *)cpu,os.machine);
    for (;;) {
        struct sockaddr_in peer;
        socklen_t n=sizeof(peer);
        int client=accept(fd,(struct sockaddr *)&peer,&n);
        if (client<0) {
            if (errno==EINTR || errno==ECONNABORTED) continue;
            fatal("accept");
        }
        /* 只接板上中转口发来的请求, 不让网页指定上游地址. */
        if (peer.sin_addr.s_addr==inet_addr(PS)) {
            timeout(client,5);
            serve(client);
        }
        close(client);
    }
}
