// 用和实板相同的管理口起机. 只有 DDR 由这里代替, 端口和磁盘控制器照跑 RTL.
#include "Vpc.h"
#include "verilated.h"
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

static Vpc soc;
static std::vector<uint8_t> ram(1 << 28);
static uint64_t ticks;
static uint64_t transactions;
static int delay_cycles;

static void step() {
    soc.clk = 0;
    soc.eval();
    soc.mem_done = 0;
    // 没应答就换掉总线上的数, 别让晚采一拍的读也混过去.
    for (int i = 0; i < 4; ++i) soc.mem_rdata[i] = 0xbad00000 + ticks + i;
    if (soc.mem_valid) {
        if (delay_cycles == 0) delay_cycles = 6 + (ticks % 5);
        if (--delay_cycles == 0) {
            uint8_t *p = &ram.at(soc.mem_line * 16);
            for (int i = 0; i < 16; i++)
                if ((soc.mem_be >> i) & 1)
                    p[i] = soc.mem_wdata[i / 4] >> (8 * (i % 4));
            std::memcpy(&soc.mem_rdata[0], p, 16);
            soc.mem_done = 1;
            ++transactions;
        }
    }
    soc.eval();
    soc.clk = 1;
    soc.eval();
    ticks++;
}

static void test_host() {
    for (int op = 2; op >= 1; --op) {
        for (unsigned i = 0; i < 64; ++i) {
            auto before = transactions;
            soc.addr = 0x30000 + i;
            soc.op = op;
            for (int j = 0; j < 4; ++j)
                soc.wdata[j] = (4 * i + j + 1) * 0x9e3779b9u;
            int left = 24;
            do step(); while (!soc.host_done && --left);
            if (!left || transactions != before + 1)
                throw std::runtime_error("管理口没等到这笔 DDR 应答");
            // 跟下载器一样, 要到下一个上升沿才取数据并撤掉请求.
            soc.clk = 0;
            soc.mem_done = 0;
            for (int j = 0; j < 4; ++j) soc.mem_rdata[j] = 0;
            soc.eval();
            for (int j = 0; j < 4; ++j)
                if (op == 1 && soc.host_data[j] != soc.wdata[j])
                    throw std::runtime_error("管理口读回的数据不对");
            step();
            soc.op = 0;
            step();
            if (soc.mem_valid || delay_cycles || transactions != before + 1)
                throw std::runtime_error("管理口把同一笔请求发了两次");
        }
    }
    std::memset(&ram[0x300000], 0, 64 * 16);
    std::puts("管理口 64 次写和 64 次读通过");
}

static void put(uint32_t address, std::string data) {
    soc.op = 4;
    soc.addr = address;
    // 压缩盘的页表配置有 68 位. 管理口按低位在前收完整的四个字.
    if (data.empty() || data.size() > 32) throw std::runtime_error("管理口数据长度不对");
    data.insert(0, 32 - data.size(), '0');
    for (int i = 0; i < 4; i++)
        soc.wdata[i] = std::stoul(data.substr(24 - i*8, 8), nullptr, 16);
    step();
    soc.op = 0;
}

static void load(uint32_t addr, const char *path, size_t size) {
    std::ifstream file(path, std::ios::binary);
    if (!file.read(reinterpret_cast<char*>(&ram.at(addr)), size))
        throw std::runtime_error(std::string("读镜像失败, ") + path);
}

static void stats() {
    std::printf("cycle=%llu", static_cast<unsigned long long>(ticks));
    for (int i = 1; i <= 4; i++) {
        soc.addr = i;
        soc.eval();
        std::printf(" r%d=%08x%08x%08x%08x", i, soc.host_data[3], soc.host_data[2],
                    soc.host_data[1], soc.host_data[0]);
    }
    std::puts("");
    std::fflush(stdout);
}

int main(int argc, char **argv) {
    Verilated::commandArgs(argc, argv);
    soc.usb_tx = 1;
    bool packed = argc == 6;
    if (argc != 4 && !packed) {
        std::cerr << "用法: pc_sim 初始化文件 软盘镜像 周期数 [压缩盘 原始盘]\n";
        return 2;
    }
    load(0xf0000, "../../sd/bios/bochs_legacy", 65536);
    load(0xc0000, "../../sd/vgabios/vgabios-lgpl", 32768);
    load(0xf600000, argv[2], 1474560);
    std::ifstream init(argv[1]);
    if (!init) return 2;
    for (int i = 0; i < 8; i++) step();
    test_host();
    uint32_t addr;
    std::string data;
    std::vector<uint8_t> expected(512);
    std::memcpy(expected.data(), &ram[0xf600000], 512);
    if (packed) {
        std::ifstream disk(argv[5], std::ios::binary);
        if (!disk.read(reinterpret_cast<char*>(expected.data()), 512)) return 2;
    }
    while (init >> std::hex >> addr >> data) {
        put(addr, data);
        if (packed && addr == 14) {
            soc.addr = 0;
            soc.eval();
            unsigned base = ((soc.host_data[0] >> 8) & 255) << 20;
            std::ifstream image(argv[4], std::ios::binary | std::ios::ate);
            size_t size = image.tellg();
            if (!size || size > 0xf600000-base) return 2;
            load(base, argv[4], size);
            soc.addr = 14;
            soc.eval();
            if (soc.host_data[3] != 0x5041434b || (soc.host_data[2] & 0xff00)) return 2;
        }
    }
    if (!soc.running) return 2;
    uint64_t limit = std::stoull(argv[3]);
    std::vector<uint8_t> pixels;
    int height = 0, width = 0, x = 0, frames = 0;
    std::ofstream serial(packed ? "build/pack-sim/console.log" : "build/console.log");
    bool booted = false;
    while (ticks < limit && !Verilated::gotFinish()) {
        if (!soc.op) soc.addr = 1;
        step();
        // 验证 BIOS 真的把所选盘的首扇区装进内存, 还要看到 CPU 跳到它的第一条指令.
        if (!booted && soc.addr == 1 &&
            ((soc.host_data[1] & 0xffff) * 16 + soc.host_data[0]) == 0x7c00 &&
            !std::memcmp(&ram[0x7c00], expected.data(), 512)) {
            std::cout << "启动扇区校验通过, cycle=" << ticks << std::endl;
            booted = true;
        }
        if (ticks % 100000 == 0) stats();
        if (soc.frame) {
            if (height && width && pixels.size() == size_t(width * height * 3)) {
                std::ofstream ppm(packed ? "build/pack-sim/screen.ppm" : "build/screen.ppm", std::ios::binary);
                ppm << "P6\n" << width << " " << height << "\n255\n";
                ppm.write(reinterpret_cast<char*>(pixels.data()), pixels.size());
                frames++;
            }
            x = width = height = 0;
            pixels.clear();
        }
        if (soc.active) {
            for (int shift = 16; shift >= 0; shift -= 8) pixels.push_back(soc.rgb >> shift);
            x++;
        } else if (x > 0) {
            width = x;
            height++;
            x = 0;
        }
        if (ticks % 128 == 0) {
            soc.addr = 7;
            soc.eval();
            if (soc.host_data[0] & 256) {
                serial.put(soc.host_data[0] & 255);
                serial.flush();
                soc.op = 3;
            }
        } else {
            soc.op = 0;
        }
    }
    stats();
    std::cout << "frames=" << frames << "\n";
    if (packed) {
        soc.addr = 14;
        soc.eval();
        if (soc.host_data[2] & 0xff00) throw std::runtime_error("压缩盘报错");
        soc.addr = 15;
        soc.eval();
        std::printf("查表 %u 解压 %u 读 %u 写 %u 行\n", soc.host_data[0], soc.host_data[1],
                    soc.host_data[2], soc.host_data[3]);
    }
    soc.final();
    return frames && booted ? 0 : 1;
}
