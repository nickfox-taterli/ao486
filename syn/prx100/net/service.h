#pragma once
#include <stdint.h>

#define LOCAL "192.0.2.86"
#define PS "192.0.2.70"

#ifdef _WIN32
// 老版 MSVCRT 只有带下划线的入口. 超长时返回负数, 调用处也会检查.
#define format_reply _snprintf
#else
#define format_reply snprintf
#endif

/* Linux 和 Win95 共用页面和核对逻辑. 平台代码只负责网口, 系统信息和显示. */
struct system_info {
    const char *system, *machine, *kernel;
    unsigned ram_kib, uptime;
};
extern uint32_t cpu[4];
extern unsigned probes, blocks, failures;

void serve(int fd);
int describe(struct system_info *info);
void report(const char *result, uint32_t seed, const char *value);
int connect_peer(void);
void close_peer(int fd);
