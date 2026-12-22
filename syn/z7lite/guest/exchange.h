#pragma once
#include <stdint.h>

/* 两种核心跑同一段 IN 和 OUT. 哪边跑 486, 就交给另一边算. 初值由浏览器决定. */
typedef struct {
    uint32_t value, count, ms;
    int ok;
} Result;

static inline uint32_t read_port(uint16_t port) {
    uint32_t v;
    __asm__ volatile ("inl %1,%0" : "=a"(v) : "d"(port));
    return v;
}

static inline void write_port(uint16_t port, uint32_t v) {
    __asm__ volatile ("outl %0,%1" : : "a"(v), "d"(port));
}

static Result exchange(uint32_t seed) {
    uint32_t before = read_port(0x486c);
    uint32_t start = read_port(0x4868);
    Result r = {seed, 0, 0, 1};
    for (uint32_t i = 0; i < 1024; i++) {
        uint32_t x = r.value ^ (i * 1777u);
        write_port(0x4864, x);
        r.value = read_port(0x4864);
        if (r.value != ((x << 7) | (x >> 25)) + 0x01048610u) r.ok = 0;
    }
    r.ms = read_port(0x4868) - start;
    r.count = read_port(0x486c) - before;
    if (r.count != 1024) r.ok = 0;
    return r;
}

static void fill_block(uint32_t *block, uint32_t seed) {
    for (unsigned i=0; i<16384; i++) block[i] = i*0x9e3779b9u ^ (i>>1) ^ seed;
}
