# 在两块板上跑同一张 486 测试盘

两边的 CPU 都在 FPGA 内执行 `boot/bench.S`. 用同一个 Bochs BIOS 从 IDE 读 4 个扇区, 32 MiB RAM, 实模式, 关掉其它可屏蔽中断, 打开 486 的缓存控制位. 串口和 VGA 都会打印原始计数. 测试会重启客机. Z7 不用 HDMI.

## 实测中位数

每项五轮, 时间单位 ms, 越小越快. 每组都用同一个 `bench.img`. 这里只测列出的指令序列, 不代表完整应用的速度.

| 板卡和配置 | 主频 MHz | 寄存器 | 2 KiB 写查 | 2 KiB 读 | 256 KiB 写查 | 256 KiB 读 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| PRX100 普通版 | 45.455 | 230.698 | 56.441 | 24.603 | 76.085 | 36.818 |
| Z7 HP0 | 40.000 | 314.621 | 77.307 | 29.653 | 80.655 | 33.077 |
| Z7 HP0 位流关闭加速 | 40.000 | 2731.429 | 760.868 | 332.370 | 759.507 | 331.625 |
| Z7 HP0 | 37.037 | 339.796 | 83.491 | 32.023 | 87.148 | 35.710 |
| Z7 GP0 备选位流 | 33.333 | 1137.018 | 174.043 | 36.420 | 267.602 | 126.612 |
| Z7 HP0 位流关闭加速 | 37.037 | 2806.496 | 783.069 | 341.330 | 781.231 | 340.234 |

在同一块 Z7 上, 用同一个 37.037 MHz 位流开关加速, 256 KiB 写查缩短到原来的约 1/9. `--no-cache` 同时关闭 PL 侧 TLB, 缓存和 HP0 直访. 取指也要走 GP0 找 ARM, 因此连寄存器循环都会变慢. GP0 备选位流有自己的取指和数据缓存, 主频也不同. 小范围反复访问与大范围顺序访问分开列出, 每列的数据量相同.

40 MHz 下同样开关 HP0 加速, 256 KiB 写查相差 9.42 倍, 顺序读相差 10.03 倍. 40 MHz 加速组五轮的 8254 总计和主机各为 2.683 s. 关掉加速后分别为 24.586 s 和 24.581 s. 关掉加速的同时仍在运行同一颗 PL 里的 486, ARM 负责每次取指和数据访存.

## 测试内容

- 寄存器循环重复 524288 次 32 位 ROL, XOR, ADD, DEC, JNZ. 最后要得到 `d180407e`.
- 写查一项写 256 KiB, 倒过来逐字比较 256 KiB. 小范围在同一片 2 KiB 上重复 128 次, 每次换起始值. 大范围从物理地址 10000h 一次写到 4ffffh, 四个段内容不同, 从最后一个段倒着读到第一个段.
- 读一项顺序加总 65536 个双字. 小范围重复读最后一次写入的 2 KiB, 大范围读全部 256 KiB. 两个和的低 32 位分别是 `524c8000` 和 `18cd8000`. 不在各小项间强制刷缓存, 第一次的启动开销保留在原始记录中.
- 8254 通道 0 用模式 2, 输入 1193182 Hz. IRQ0 记录计数器回绕, 读锁存值期间遇到中断就重来. 各小项不含串口打印, 总数包含打印开销. `tools/bench.py` 还用主机单调时钟记录从 GO 到 PASS 的间隔. 两者相差超过 75 ms 且超过主机用时的 2% 就报错.

## 复测

在 `syn/prx100` 下执行. 先用 `make program` 或 `make program-wire` 下载 PRX100, 也可以用发布包自带的位流. Z7 按[板上配置](../z7lite/README.md)启动 Linux 并准备好 DDR 预留区. 已有测试盘和两套 Z7 位流时可跳过编译.

```sh
make build/bench.img
python3 tools/bench.py prx --serial ME10E06D1010 --device /dev/video0 --out build/bench/prx
export Z7_BOARD=root@192.168.31.79
python3 ../z7lite/tools/run.py deploy --hp
python3 tools/bench.py z7 --out build/bench/hp
python3 tools/bench.py z7 --no-cache --out build/bench/arm
python3 ../z7lite/tools/run.py deploy
python3 tools/bench.py z7 --out build/bench/gp
python3 tools/bench.py replay --out build/bench/gp
```

最后一行可以离线重算. 双机包里把 `--out` 换成 `../../tests/bench/plain22`, `../../tests/bench/hp25`, `../../tests/bench/arm25`, `../../tests/bench/hp27`, `../../tests/bench/arm27` 或 `../../tests/bench/gp30`. 每个目录有 `serial.txt`, `screen.png` 和 `record.json`. 后者含镜像的 SHA-256, 运行频率, 主机用时, 计数和中位数, 复验时会检查当前镜像和串口数据是否一致.
