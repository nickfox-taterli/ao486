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
static int delay_cycles;

static void step() {
    soc.clk = 0;
    soc.eval();
    soc.mem_done = 0;
    if (soc.mem_valid) {
        if (delay_cycles == 0) delay_cycles = 6 + (ticks % 5);
        if (--delay_cycles == 0) {
            uint8_t *p = &ram.at(soc.mem_line * 16);
            for (int i = 0; i < 16; i++)
                if ((soc.mem_be >> i) & 1)
                    p[i] = soc.mem_wdata[i / 4] >> (8 * (i % 4));
            std::memcpy(&soc.mem_rdata[0], p, 16);
            soc.mem_done = 1;
        }
    }
    soc.eval();
    soc.clk = 1;
    soc.eval();
    ticks++;
}

static void put(uint32_t address, uint32_t data) {
    soc.op = 4;
    soc.addr = address;
    soc.wdata[0] = data;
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
    if (argc != 4) {
        std::cerr << "用法: pc_sim 初始化文件 软盘镜像 周期数\n";
        return 2;
    }
    load(0xf0000, "../../sd/bios/bochs_legacy", 65536);
    load(0xc0000, "../../sd/vgabios/vgabios-lgpl", 32768);
    load(0xf600000, argv[2], 1474560);
    std::ifstream init(argv[1]);
    if (!init) return 2;
    for (int i = 0; i < 8; i++) step();
    uint32_t addr, data;
    while (init >> std::hex >> addr >> data) put(addr, data);
    if (!soc.running) return 2;
    uint64_t limit = std::stoull(argv[3]);
    std::vector<uint8_t> pixels;
    int height = 0, width = 0, x = 0, frames = 0;
    std::ofstream serial("build/console.log");
    bool booted = false;
    while (ticks < limit && !Verilated::gotFinish()) {
        if (!soc.op) soc.addr = 1;
        step();
        // 验证 BIOS 真的把软盘首扇区装进内存, 还要看到 CPU 跳到它的第一条指令.
        if (!booted && soc.addr == 1 &&
            ((soc.host_data[1] & 0xffff) * 16 + soc.host_data[0]) == 0x7c00 &&
            !std::memcmp(&ram[0x7c00], &ram[0xf600000], 512)) {
            std::cout << "启动扇区校验通过, cycle=" << ticks << std::endl;
            booted = true;
        }
        if (ticks % 100000 == 0) stats();
        if (soc.frame) {
            if (height && width && pixels.size() == size_t(width * height * 3)) {
                std::ofstream ppm("build/screen.ppm", std::ios::binary);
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
    soc.final();
    return frames && booted ? 0 : 1;
}
