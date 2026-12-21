/* 这段程序在 486 上跑. 收包走 Linux 自带的 NE2000 驱动, 端口运算由 ARM 答复. */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <net/if.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/io.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/sysinfo.h>
#include <sys/time.h>
#include <sys/utsname.h>
#include <unistd.h>

extern const unsigned char _binary_index_html_start[], _binary_index_html_end[];
static uint32_t block[16384], cpu[4], seq;
static struct utsname os;

static void fail(const char *why) {
    perror(why);
    exit(1);
}

static void address(int fd, struct ifreq *ifc, unsigned long op, const char *ip) {
    struct sockaddr_in value = {.sin_family = AF_INET, .sin_addr.s_addr = inet_addr(ip)};
    memcpy(&ifc->ifr_addr, &value, sizeof(value));
    if (ioctl(fd, op, ifc) < 0) fail(ip);
}

static void configure(int fd) {
    struct ifreq ifc = {.ifr_name = "eth0"};
    address(fd, &ifc, SIOCSIFADDR, "10.0.2.15");
    address(fd, &ifc, SIOCSIFNETMASK, "255.255.255.0");
    if (ioctl(fd, SIOCGIFFLAGS, &ifc) < 0) fail("eth0");
    ifc.ifr_flags |= IFF_UP;
    if (ioctl(fd, SIOCSIFFLAGS, &ifc) < 0) fail("IFF_UP");
}

static int send_all(int fd, const void *data, size_t n) {
    const char *p = data;
    while (n) {
        ssize_t k = send(fd, p, n, MSG_NOSIGNAL);
        if (k < 0 && errno == EINTR) continue;
        if (k <= 0) return 0;
        n -= k;
        p += k;
    }
    return 1;
}

static void reply(int fd, const char *status, const char *type, const void *body, size_t n) {
    char header[256];
    int len = snprintf(header, sizeof(header),
        "HTTP/1.0 %s\r\nContent-Type: %s\r\nContent-Length: %zu\r\n"
        "Connection: close\r\nCache-Control: no-store\r\n\r\n", status, type, n);
    if (len > 0 && len < (int)sizeof(header) && send_all(fd, header, len))
        send_all(fd, body, n);
}

/* 输入来自这一次 HTTP 请求. 请求者也能自己算出最后该读到什么. */
static void probe(int fd, uint32_t seed) {
    char report[512];
    struct sysinfo info;
    if (sysinfo(&info)) return;
    uint32_t v = seed;
    uint32_t before = inl(0x486c);
    uint32_t start = inl(0x4868);
    int ok = 1;
    for (uint32_t i = 0; i < 1024; i++) {
        uint32_t x = v ^ (i * 1777u);
        outl(x, 0x4864);
        v = inl(0x4864);
        if (v != ((x << 7) | (x >> 25)) + 0x01048610u) ok = 0;
    }
    uint32_t ms = inl(0x4868) - start;
    uint32_t count = inl(0x486c) - before;
    int len = snprintf(report, sizeof(report),
        "{\"request\":%u,\"machine\":\"%s\",\"vendor\":\"%.12s\",\"kernel\":\"%s\","
        "\"ram_kib\":%lu,\"uptime\":%ld,\"seed\":\"%08x\",\"answer\":\"%08x\","
        "\"count\":%u,\"ms\":%u,\"ok\":%s}\n",
        ++seq, os.machine, (char *)cpu, os.release, (info.totalram*info.mem_unit)/1024,
        info.uptime, seed, v, count, ms, (ok && count==1024) ? "true" : "false");
    if (len <= 0 || len >= (int)sizeof(report)) return;
    fputs(report, stdout);
    fflush(stdout);
    reply(fd, "200 OK", "application/json", report, len);
}

static void serve(int fd) {
    char buf[4096];
    struct timeval timeout = {.tv_sec = 3};
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
    for (size_t n = 0; ; ) {
        ssize_t len = recv(fd, buf+n, sizeof(buf)-1-n, 0);
        if (len <= 0) return;
        n += len;
        buf[n] = 0;
        if (strstr(buf, "\r\n\r\n")) break;
    }
    if (!strncmp(buf, "GET / ", 6)) {
        reply(fd, "200 OK", "text/html; charset=utf-8", _binary_index_html_start,
              (size_t)(_binary_index_html_end-_binary_index_html_start));
        return;
    }
    if (!strncmp(buf, "GET /favicon.ico ", 17)) {
        reply(fd, "204 No Content", "image/x-icon", "", 0);
        return;
    }
    if ((!strncmp(buf, "GET /probe/", 11) || !strncmp(buf, "GET /block/", 11)) &&
        strspn(buf+11, "0123456789ABCDEFabcdef")==8 && buf[19]==' ') {
        uint32_t seed = strtoul(buf+11, NULL, 16);
        if (buf[5]=='p') probe(fd, seed);
        else {
            for (unsigned i=0; i<16384; i++) block[i] = i*0x9e3779b9u ^ (i>>1) ^ seed;
            reply(fd, "200 OK", "application/octet-stream", block, sizeof(block));
        }
        return;
    }
    reply(fd, "404 Not Found", "text/plain", "Not found\n", 10);
}

int main(void) {
    uint32_t leaf;
    __asm__ volatile ("cpuid" : "=a"(leaf), "=b"(cpu[0]), "=d"(cpu[1]), "=c"(cpu[2]) : "a"(0));
    if (uname(&os)) fail("uname");
    if (ioperm(0x4860,16,1)) fail("ioperm");
    if (inl(0x4860)!=0x3031375au) fail("Z7 port");
    int fd=socket(AF_INET,SOCK_STREAM,0);
    if (fd<0) fail("socket");
    configure(fd);
    struct sockaddr_in host={.sin_family=AF_INET, .sin_addr.s_addr=inet_addr("10.0.2.15"),
                             .sin_port=htons(80)};
    int reuse=1;
    setsockopt(fd,SOL_SOCKET,SO_REUSEADDR,&reuse,sizeof(reuse));
    if (bind(fd,(struct sockaddr *)&host,sizeof(host)) || listen(fd,8)) fail("HTTP");
    printf("Z7 HTTP ready, %s %.12s 10.0.2.15:80\n", os.machine, (char *)cpu);
    fflush(stdout);
    for (;;) {
        int client=accept(fd,NULL,NULL);
        if (client<0) {
            if (errno==EINTR || errno==ECONNABORTED) continue;
            fail("accept");
        }
        serve(client);
        close(client);
    }
}
