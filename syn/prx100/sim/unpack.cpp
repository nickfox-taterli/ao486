// 压缩交给标准库. 两侧独立暂停, 检查每个输出字节和握手, 包括跨字节重叠的情况.
#include "Vunpack4k.h"
#include <algorithm>
#include <array>
#include <iostream>
#include <random>
#include <stdexcept>
#include <vector>

extern "C" int LZ4_compress_HC(const char *, char *, int, int, int);
using Page = std::array<unsigned char, 4096>;
using Bytes = std::vector<unsigned char>;

int main() {
    Vunpack4k u;
    std::mt19937 rng(486);
    auto tick = [&]{
        u.clk = 1;
        u.eval();
        u.clk = 0;
        u.eval();
    };
    u.rst_n = 0;
    tick();
    u.rst_n = 1;
    auto run = [&](const Bytes &data, const Page *expected){
        u.start = 1;
        tick();
        u.start = 0;
        size_t i = 0, n = 0;
        bool hold = false;
        unsigned last = 0;
        for (int j = 0; j < 50000; ++j) {
            u.src_valid = i < data.size() && (u.src_valid || rng()%4);
            u.src = u.src_valid ? data[i] : rng();
            u.dst_ready = rng()%3 != 0;
            u.eval();
            if (hold && (!u.dst_valid || u.dst != last)) throw std::runtime_error("暂停时字节变了");
            last = u.dst;
            hold = u.dst_valid && !u.dst_ready;
            if (u.failed || u.done) break;
            bool send = u.src_valid && u.src_ready;
            if (u.dst_valid && u.dst_ready) {
                if (expected && (n >= 4096 || (*expected)[n] != u.dst))
                    throw std::runtime_error("解压数据不符");
                ++n;
            }
            tick();
            if (send) { ++i; u.src_valid = 0; }
        }
        if (expected ? (!u.done || n != 4096 || i != data.size()) : !u.failed)
            throw std::runtime_error("结束状态不对");
    };
    for (Bytes broken : {Bytes{0,0,0}, Bytes{0x10,42,2,0}, Bytes{0x10,1,1,16},
                         Bytes(20,255), Bytes{0x1f,7,1,0,255,255,255,255,255,255,255,255,255,
                                             255,255,255,255,255,255,255,255}})
        run(broken, nullptr);
    for (int i=0; i<1024; ++i) {
        Page p{};
        int period = i<10 ? 1<<i : 1+rng()%4096;
        for (int j=0; j<4096; ++j)
            p[j] = j<period || (i>=10 && !(rng()%113)) ? rng() : p[j-period];
        Bytes packed(4352);
        int bytes = LZ4_compress_HC((char*)p.data(), (char*)packed.data(), p.size(), packed.size(), 10);
        if (!bytes) throw std::runtime_error("压缩失败");
        packed.resize(bytes);
        run(packed, &p);
    }
    std::cout << "LZ4 的 1024 块逐字节核对通过, 拒绝 5 个越界输入\n";
}
