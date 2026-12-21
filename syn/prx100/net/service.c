/* 两种系统都在 486 上接收 HTTP 请求, 向对端要数据, 核对后再回给主机. */
#include "service.h"
#include "pair.h"
#include "pair_http.h"

#ifdef _WIN32
#define _binary_pair_html_start binary_pair_html_start
#define _binary_pair_html_end binary_pair_html_end
#endif
extern const unsigned char _binary_pair_html_start[], _binary_pair_html_end[];
uint32_t cpu[4];
unsigned probes, blocks, failures;
static uint32_t block[WORDS];

static size_t query(int binary, uint32_t seed, void *data, size_t limit) {
    int fd=connect_peer();
    if (fd<0) return 0;
    size_t n=read_peer(fd,binary,seed,data,limit);
    close_peer(fd);
    return n;
}

static void reply(int fd, const char *status, const char *type, const void *data, size_t size) {
    char buf[256];
    int len=format_reply(buf,sizeof(buf),"HTTP/1.0 %s\r\nContent-Type: %s\r\nContent-Length: %u\r\n"
                     "Cache-Control: no-store\r\nConnection: close\r\n\r\n",status,type,(unsigned)size);
    if (len>0 && len<(int)sizeof(buf) && send_all(fd,buf,len)) send_all(fd,data,size);
}

static int probe(int fd, uint32_t seed) {
    static char json[512], result[1024];
    size_t size=query(0,seed,json,sizeof(json)-1);
    json[size]=0;
    struct peer p;
    struct system_info info;
    if (!size || !verify_peer(&p,json,size,seed) || !describe(&info)) return 0;
    int len=format_reply(result,sizeof(result),
        "{\"request\":%u,\"system\":\"%s\",\"machine\":\"%s\",\"vendor\":\"%.12s\","
        "\"kernel\":\"%s\",\"ram_kib\":%u,\"uptime\":%u,\"seed\":\"%08x\","
        "\"answer\":\"%08x\",\"blocks\":%u,\"errors\":%u,\"peer\":%s}\n",
        ++probes,info.system,info.machine,(char *)cpu,info.kernel,info.ram_kib,
        (unsigned)info.uptime,seed,p.value,blocks,failures,json);
    if (len<=0 || len>=(int)sizeof(result)) return 0;
    reply(fd,"200 OK","application/json",result,len);
    format_reply(result,sizeof(result),"%08x OK",p.value);
    report(p.system,seed,result);
    return 1;
}

void serve(int fd) {
    // 服务一次只处理一个连接, 大缓冲留在静态区, Win95 不用额外扩栈.
    static char buf[4096];
    size_t extra;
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
