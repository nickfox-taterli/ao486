/* 让主机先跑一遍客机的检查代码, 特别要测最后一个字和结果为假的回复. */
#include <assert.h>
#include "pair.h"

static uint32_t data[WORDS];

int main(void) {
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
