#pragma once
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "request.h"
#include "service.h"

/* 对面只会发两种客机的信息. 校验格式, 运算结果和本轮的输入, 都对上了才交给浏览器. */
struct peer {
    char system[16], kernel[32], vendor[13];
    unsigned id, ram, up, seed, value, ms;
};

static uint32_t expected(uint32_t v) {
    for (uint32_t i=0; i<1024; i++) {
        v ^= i*1777;
        v = ((v << 7) | (v >> 25)) + 0x01048610u;
    }
    return v;
}

static int verify_peer(struct peer *p, const char *buf, size_t n, uint32_t seed) {
    char canonical[512];
    int fields = sscanf(buf,
        "{\"request\":%u,\"system\":\"%15[A-Za-z0-9 ]\",\"machine\":\"i486\","
        "\"vendor\":\"%12[A-Za-z0-9]\",\"kernel\":\"%31[0-9.]\",\"ram_kib\":%u,"
        "\"uptime\":%u,\"seed\":\"%8x\",\"answer\":\"%8x\",\"count\":1024,\"ms\":%u",
        &p->id, p->system, p->vendor, p->kernel, &p->ram, &p->up, &p->seed, &p->value, &p->ms);
    if (fields != 9 || (strcmp(p->vendor,"GeniuneAO486") && strcmp(p->vendor,"GenuineIntel")) ||
        (strcmp(p->system, "Windows 95") && strcmp(p->system, "Linux")) ||
        p->seed != seed || p->value != expected(seed)) return 0;
    int len = format_reply(canonical, sizeof(canonical), PROBE_FORMAT,
        p->id, p->system, "i486", p->vendor, p->kernel,
        p->ram, p->up, seed, p->value, 1024u, p->ms, "true");
    return len > 0 && len < (int)sizeof(canonical) && (size_t)len == n && !memcmp(canonical, buf, n);
}

enum { WORDS = 16384 };

/* 每个字都要先核对再改. 后面的机器可以逐字分辨出两块板各自做了哪一步. */
static int transform(uint32_t *data, uint32_t seed) {
    for (uint32_t i=0; i<WORDS; i++) {
        uint32_t x = data[i];
        if (x != (i*0x9e3779b9u ^ (i>>1) ^ seed)) return 0;
        data[i] = ((x << 11) | (x >> 21)) ^ (i*0x04860100u + 0x7010u);
    }
    return 1;
}
