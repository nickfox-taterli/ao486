/* 让主机先跑一遍客机的检查代码, 特别要测最后一个字和结果为假的回复. */
#include <assert.h>
#include <unistd.h>
#include "pair.h"
#include "pair_http.h"

static uint32_t data[WORDS];

static void test_stream(const char *length, int accept) {
    // 用有边界的本地套接字强制分段, 让长短两次读都能复现.
    int pair[2];
    assert(socketpair(AF_UNIX, SOCK_SEQPACKET, 0, pair)==0);
    const char text[]="HTTP/1.0 200 OK\r\nContent-Len";
    assert(send_all(pair[1],text,sizeof(text)-1));
    assert(send_all(pair[1],"gth: ",5));
    assert(send_all(pair[1],length,strlen(length)));
    assert(send_all(pair[1],"\r\n\r",3));
    assert(send_all(pair[1],"\n\x12\0",3));
    assert(send_all(pair[1],"\x34\x56",2));
    assert(!shutdown(pair[1],SHUT_WR));
    uint8_t bytes[4];
    size_t n=read_peer(pair[0],1,0xdeadbeef,bytes,sizeof(bytes));
    char request_line[256]={0};
    assert(recv(pair[1],request_line,sizeof(request_line)-1,0)>0);
    assert(begins(request_line,"GET /block/deadbeef HTTP/1.0\r\n"));
    if (accept) {
        assert(n==4);
        assert(!memcmp(bytes,"\x12\0\x34\x56",4));
    } else assert(n==0);
    close(pair[0]);
    close(pair[1]);
}

int main(void) {
    test_stream("4",1);
    test_stream("5",0);
    test_stream("4\r\nContent-Length: 4",0);
    test_stream("4xyz",0);
    test_stream("-4",0);
    char buf[512];
    struct peer remote;
    uint32_t seed;
    assert(request("GET /probe/Ff000001 HTTP/1.0", &seed)==PROBE && seed==0xff000001);
    assert(request("GET /block/00000000 HTTP/1.1", &seed)==BLOCK && seed==0);
    assert(request("GET /probe/0000000 HTTP/1.1", &seed)==UNKNOWN);
    int n = snprintf(buf, sizeof(buf), PROBE_FORMAT, 1u, "Windows 95", "i486",
                     "GeniuneAO486", "4.00.1111", 32272u, 58u, 0u, 0xa67718b9u, 1024u, 5u, "true");
    assert(verify_peer(&remote,buf,n,0));
    assert(!verify_peer(&remote,buf,n,1));
    assert(!verify_peer(&remote,buf,n-1,0));
    assert(!verify_peer(&remote,buf,n+1,0));
    char *vendor = strstr(buf,"GeniuneAO486");
    memcpy(vendor,"GenuineIntel",12);
    assert(verify_peer(&remote,buf,n,0) && !strcmp(remote.vendor,"GenuineIntel"));
    vendor[0]='x';
    assert(!verify_peer(&remote,buf,n,0));
    vendor[0]='G';
    *strstr(buf,"true") = 'f';
    assert(!verify_peer(&remote,buf,n,0));
    *strstr(buf,"frue") = 't';
    *strstr(buf,"a67718b9") = 'b';
    assert(!verify_peer(&remote,buf,n,0));
    for (unsigned i=0; i<WORDS; i++) data[i] = i*0x9e3779b9u ^ (i>>1);
    assert(transform(data,0));
    assert(data[0]==0x7010u);
    for (unsigned i=0; i<WORDS; i++) data[i] = i*0x9e3779b9u ^ (i>>1) ^ 1u;
    data[WORDS-1] ^= 0x80000000u;
    assert(!transform(data,1));
    puts("双机网页输入, 对端回复和 64 KiB 校验通过");
    return 0;
}
