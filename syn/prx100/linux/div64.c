/* 主机的 32 位 libgcc 也可能带 ENDBR32. BusyBox 只需要以下几种 64 位除法. */
typedef unsigned long long u64;
typedef long long s64;

u64 __udivmoddi4(u64 dividend, u64 divisor, u64 *remainder)
{
    u64 quotient = 0, rem = 0;
    for (int i = 0; i < 64; ++i) {
        rem = (rem << 1) | (dividend >> 63);
        dividend <<= 1;
        quotient <<= 1;
        if (rem >= divisor) {
            rem -= divisor;
            quotient |= 1;
        }
    }
    if (remainder) *remainder = rem;
    return quotient;
}

s64 __divmoddi4(s64 a, s64 b, s64 *remainder)
{
    /* 在无符号范围内取绝对值, 最小负数也有对应的正值. */
    u64 rem;
    u64 q = __udivmoddi4(a < 0 ? 0ULL - a : (u64)a, b < 0 ? 0ULL - b : (u64)b, &rem);
    if (remainder) *remainder = a < 0 ? (s64)-rem : (s64)rem;
    return (a < 0) != (b < 0) ? (s64)-q : (s64)q;
}

u64 __udivdi3(u64 a, u64 b) { return __udivmoddi4(a, b, 0); }
s64 __divdi3(s64 a, s64 b) { return __divmoddi4(a, b, 0); }
u64 __umoddi3(u64 a, u64 b) { u64 rem; __udivmoddi4(a, b, &rem); return rem; }
s64 __moddi3(s64 a, s64 b) { s64 rem; __divmoddi4(a, b, &rem); return rem; }
