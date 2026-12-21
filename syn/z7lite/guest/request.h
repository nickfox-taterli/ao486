#pragma once
#include <stdint.h>

/* 两边都只接受固定路径. 输入正好八位十六进制, 末尾要跟空格. */
enum Request { UNKNOWN, HOME, ICON, PROBE, BLOCK };

static int begins(const char *s, const char *prefix) {
    while (*prefix) if (*s++ != *prefix++) return 0;
    return 1;
}

static enum Request request(const char *s, uint32_t *seed) {
    if (begins(s, "GET / ")) return HOME;
    if (begins(s, "GET /favicon.ico ")) return ICON;
    if (!begins(s, "GET /probe/") && !begins(s, "GET /block/")) return UNKNOWN;
    uint32_t v = 0;
    for (int i = 11; i < 19; ++i) {
        unsigned c = (unsigned char)s[i];
        if (c >= '0' && c <= '9') c -= '0';
        else if (c >= 'a' && c <= 'f') c -= 'a' - 10;
        else if (c >= 'A' && c <= 'F') c -= 'A' - 10;
        else return UNKNOWN;
        v = v * 16 + c;
    }
    if (s[19] != ' ') return UNKNOWN;
    *seed = v;
    return s[5] == 'p' ? PROBE : BLOCK;
}

#define PROBE_FORMAT "{\"request\":%u,\"system\":\"%s\",\"machine\":\"%s\",\"vendor\":\"%s\",\"kernel\":\"%s\"," \
    "\"ram_kib\":%u,\"uptime\":%u,\"seed\":\"%08x\",\"answer\":\"%08x\",\"count\":%u,\"ms\":%u,\"ok\":%s}\n"
