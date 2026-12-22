#include <stdio.h>

// 改 N 试试. 打印第一种摆法, 再数完所有解.
#define N 11
#define ALL ((1u << N) - 1)
static unsigned path[N], nodes, answers;

static void place(unsigned n, unsigned cols, unsigned left, unsigned right) {
    nodes++;
    if (n == N) {
        if (answers++ == 0) {
            for (unsigned y = 0; y < N; y++) {
                for (unsigned x = 0; x < N; x++)
                    putchar(path[y] == (1u << x) ? 'Q' : '.');
                putchar('\n');
            }
        }
        return;
    }
    unsigned free = ALL & ~(cols | left | right);
    while (free) {
        unsigned bit = free & -free;
        free ^= bit;
        path[n] = bit;
        place(n + 1, cols | bit, (left | bit) << 1, (right | bit) >> 1);
    }
}

int main(void) {
    place(0, 0, 0, 0);
    printf("N=%d   answers=%u   nodes=%u\n", N, answers, nodes);
    return 0;
}
