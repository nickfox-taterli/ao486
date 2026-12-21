/* 这台 Linux 486 同时做浏览器的服务端和另一台 486 的客户端. 两趟都走板载网口. */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <net/if.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/sysinfo.h>
#include <sys/time.h>
#include <sys/utsname.h>
#include <unistd.h>
#include "pair.h"

#define LOCAL "192.0.2.86"
#define PS "192.0.2.70"
extern const unsigned char _binary_pair_html_start[], _binary_pair_html_end[];

static uint32_t cpu[4], block[WORDS];
static unsigned serial, probes, blocks, failures;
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

static int send_all(int fd, const void *buf, size_t n) {
    const char *ptr = buf;
    while (n) {
        ssize_t len = send(fd, ptr, n, MSG_NOSIGNAL);
        if (len<0 && errno==EINTR) continue;
        if (len<=0) return 0;
        ptr += len;
        n -= len;
    }
    return 1;
}

/* 首次读头时, 一起到的正文也要保留. */
static char *header(int fd, char *buf, size_t capacity, size_t *extra) {
    for (size_t n=0; n<capacity-1;) {
        ssize_t received = recv(fd, buf+n, capacity-1-n, 0);
        if (received<0 && errno==EINTR) continue;
        if (received<=0) return NULL;
        n += received;
        buf[n]=0;
        char *end=strstr(buf,"\r\n\r\n");
        if (end) {
            end[2]=0;
            *extra=n-(end+4-buf);
            return end+4;
        }
    }
    return NULL;
}

static size_t read_peer(int fd, int binary, uint32_t seed, void *data, size_t limit) {
    char buf[2048];
    int len=snprintf(buf,sizeof(buf),"GET /%s/%08x HTTP/1.0\r\nHost: " PS "\r\n"
                     "Connection: close\r\n\r\n",binary?"block":"probe",seed);
    if (len<=0 || len>=(int)sizeof(buf) || !send_all(fd,buf,len)) return 0;
    size_t got;
    char *body=header(fd,buf,sizeof(buf),&got);
    if (!body || !begins(buf,"HTTP/1.0 200 OK\r\n")) return 0;
    const char *field=strstr(buf,"\r\nContent-Length: ");
    if (!field) return 0;
    char *end;
    unsigned long total=strtoul(field+18,&end,10);
    if (*end!='\r' || total>limit || total<got) return 0;
    memcpy(data,body,got);
    while (got<total) {
        ssize_t n=recv(fd,(char *)data+got,total-got,0);
        if (n<0 && errno==EINTR) continue;
        if (n<=0) return 0;
        got+=n;
    }
    return got;
}

static size_t query(int binary, uint32_t seed, void *data, size_t limit) {
    int fd=socket(AF_INET,SOCK_STREAM,0);
    if (fd<0) return 0;
    timeout(fd,12);
    struct sockaddr_in target={.sin_family=AF_INET,.sin_port=htons(8086),
                               .sin_addr.s_addr=inet_addr(PS)};
    size_t n=0;
    if (connect(fd,(struct sockaddr *)&target,sizeof(target))==0)
        n=read_peer(fd,binary,seed,data,limit);
    close(fd);
    return n;
}

static void reply(int fd, const char *status, const char *type, const void *data, size_t size) {
    char buf[256];
    int len=snprintf(buf,sizeof(buf),"HTTP/1.0 %s\r\nContent-Type: %s\r\nContent-Length: %zu\r\n"
                     "Cache-Control: no-store\r\nConnection: close\r\n\r\n",status,type,size);
    if (len>0 && len<(int)sizeof(buf) && send_all(fd,buf,len)) send_all(fd,data,size);
}

static void report(const char *result, uint32_t seed, const char *value) {
    char line[144];
    snprintf(line,sizeof(line)," %5u  %-10s %08x  %-13s   Port %u   Data %u   Err %u",
             ++serial,result,seed,value,probes,blocks,failures);
    puts(line);
    if (com) fprintf(com,"%s\n",line);
}

static int probe(int fd, uint32_t seed) {
    char json[512], result[1024];
    size_t size=query(0,seed,json,sizeof(json)-1);
    json[size]=0;
    struct peer p;
    struct sysinfo info;
    if (!size || !verify_peer(&p,json,size,seed) || sysinfo(&info)) return 0;
    int len=snprintf(result,sizeof(result),
        "{\"request\":%u,\"system\":\"Linux\",\"machine\":\"%s\",\"vendor\":\"%.12s\","
        "\"kernel\":\"%s\",\"ram_kib\":%u,\"uptime\":%u,\"seed\":\"%08x\","
        "\"answer\":\"%08x\",\"blocks\":%u,\"errors\":%u,\"peer\":%s}\n",
        ++probes,os.machine,(char *)cpu,os.release,(unsigned)(info.totalram*info.mem_unit/1024),
        (unsigned)info.uptime,seed,p.value,blocks,failures,json);
    if (len<=0 || len>=(int)sizeof(result)) return 0;
    reply(fd,"200 OK","application/json",result,len);
    snprintf(result,sizeof(result),"%08x OK",p.value);
    report(p.system,seed,result);
    return 1;
}

static void serve(int fd) {
    char buf[4096];
    size_t extra;
    timeout(fd,5);
    if (!header(fd,buf,sizeof(buf),&extra)) return;
    uint32_t seed;
    switch (request(buf,&seed)) {
    case HOME:
        reply(fd,"200 OK","text/html; charset=utf-8",_binary_pair_html_start,
              (size_t)(_binary_pair_html_end-_binary_pair_html_start));
        return;
    case ICON:
        reply(fd,"204 No Content","image/x-icon","",0);
        return;
    case PROBE:
        if (probe(fd,seed)) return;
        break;
    case BLOCK:
        if (query(1,seed,block,sizeof(block))==sizeof(block) && transform(block,seed)) {
            reply(fd,"200 OK","application/octet-stream",block,sizeof(block));
            ++blocks;
            report("64 KiB",seed,"16384/16384");
            return;
        }
        break;
    default:
        reply(fd,"404 Not Found","text/plain","Not found\n",10);
        return;
    }
    ++failures;
    report("ERROR",seed,"Z7 response");
    static const char error[]="Z7 request or verification failed\n";
    reply(fd,"502 Bad Gateway","text/plain",error,sizeof(error)-1);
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
        if (peer.sin_addr.s_addr==inet_addr(PS)) serve(client);
        close(client);
    }
}
