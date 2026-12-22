# 在 Z7-Lite 上跑 ao486

Z7-Lite Rev 1.1 的 XC7Z010CLG400-2 上保留完整的 ao486 指令流水线. FPGA 跑 486SX, 单个 Cortex-A9 核负责缺页检查和 PC 外设, 另一个核留给板上的 Linux 和 SSH. 通过百兆网线看 VGA 和操作键鼠. 工程不占 HDMI, 也不需要主机帮忙执行 x86 指令.

实板已从 Bochs BIOS 启动 FreeDOS, i486 Linux 5.15.180 和 Windows 95 4.00.1111. Linux 和 Win95 都能通过客机自己的 TCP/IP 栈和 NE2000 提供网页, 浏览器点一次就能让 486 用 IN 和 OUT 和 ARM 往返 1024 次.

要从手机或电脑直接操作这块板, 看 [Go 控制台](DESK.md). 同一套页面可以选 PL 上的 ao486 或 PS 上的单线程 TCG, 用相同的硬盘和客机程序对测, 还可从快照恢复 PS 上的 Win95 桌面.

还可以让另一块板上的 486 来调用这些接口. [PRX100 和 Z7-Lite 双机联调](../prx100/LAN.md) 使用这里的同一版 PL 和 ARM 程序, 通过百兆网口收发并复核数据.

## 先跑起来

以下路径从项目根目录算起. 发布包附带 HP0 和 GP0 两版位流, ARM 程序, DOS 软盘和 32/128 MiB 两档 Linux 启动包. 使用这些文件无需 Vivado. 源码仓库请先按后文构建.

```sh
cd syn/z7lite
export Z7_BOARD=root@192.168.31.79
python3 tools/run.py deploy --hp
python3 tools/run.py info
python3 tools/run.py net --ram 128
python3 tools/view.py --http
```

- 把地址改成板上 Linux 的 SSH 地址. 主机需要 Python 3.10 以上, Pillow, NumPy, SSH 和 rsync. 主机和板子用免交互 SSH, 可以先运行 `ssh "$Z7_BOARD" uname -a` 检查. 上传和重配时需要 root.
- 打开 [控制台](http://127.0.0.1:7010/). 看到命令行后点客机网页, 或访问 [486 服务](http://127.0.0.1:8086/). 服务在客机中启动后才会显示入口. 控制台所在终端保持运行. SSH 远程操作主机时可把 7010 和 8086 两个端口都转发回来.
- 点画面后发送按键和鼠标, Esc 释放, 常用组合键有独立按钮. 支持美式键盘和 ASCII 文本. 只有客机启用鼠标后才有指针. 控制台显示当前执行地址, 实际时钟配置, 内存路径, 命中和收发计数. 图像来自客机显存快照, 最高约 15 帧/秒.
- `deploy --hp` 把文件放到板上的 `/opt/ao486`, 用 Linux FPGA Manager 重配 PL, 等网口恢复, 再用带分页和硬件中断的 x86 ROM 分别检查开关直访两种情况. 日志里要看到两次 `Z7 x86 PASS`. `info` 可以在运行中读取板卡版本.
- 重新启动板上的 Linux 后需要再执行 `python3 tools/run.py program`, 再选一个客机. 原来从 SD 卡冷启动的工程保持不变. PL 里的旧 LiteUART 会被解绑, 重新上电恢复. 不改 FSBL, U-Boot 和启动分区.

### 对板上环境的要求

这次直接使用本机 `/root/code/z7lite` 配套的 512 MiB DDR 和 SD 上的 armhf Debian, 内核 6.6.40-xilinx, FCLK0 为 100 MHz. PS 已经初始化好 DDR, GEM0 走 EMIO MII, GPIO EMIO[4] 控制 PHY 复位. 需要双核, `/dev/mem`, `/sys/class/fpga_manager/fpga0`, Python 3, rsync, taskset, flock 和 SSH. 联网版还要在板上安装 `libslirp0`. 查看重配记录可用 `cat /dev/shm/ao486/program.log`. 如果重配后不能连回, 从板上 PS 串口以 115200 8N1 查看.

HP0 版沿用设备树 `/reserved-memory/rv32-memory@10000000`, 起点 `0x10000000`, 长度 `0x08000000`, 有 `no-map` 属性. 运行时检查实际 reg 和 no-map, 不依赖节点名字. ARM 程序和 PL 必须独占这块区域. 板上没有相同预留区时, 使用 `python3 tools/run.py deploy` 选择 GP0 版. 这版把 RAM 留在 ARM 进程中, 速度较低. GP0 控制寄存器在 `0x43c10000`, 两版通用.

### 切换客机和输入

在另一个终端中进入同一目录并设置同一个 `Z7_BOARD`. 每次启动都会停止上一台客机, 控制台可以继续开着. 默认所有硬盘写入只留在进程内存里, 停止时丢弃. 只有加 `--writeback` 才会真的改动指定的板上文件. 这种情况下请先在客机内正常关机再停止.

```sh
python3 tools/run.py dos
python3 tools/ctl.py line 'z7bench'
python3 tools/ctl.py text
python3 tools/ctl.py status
python3 tools/ctl.py frame build/screen.png
```

```sh
python3 tools/run.py linux --ram 128
python3 tools/ctl.py com1
python3 tools/ctl.py line 'cat /proc/cpuinfo'
python3 tools/ctl.py key ctrl esc
python3 tools/ctl.py mouse 0 40 --click
python3 tools/run.py stop
```

Linux 里等 `ao486:/#` 出现再输入命令. `net` 会多装入 ISA 网卡和客机网页程序. `dos` 和 `linux` 默认用自带的 FAT16 空盘 `scratch.img`. `disk --hdd foo.img` 从 IDE 盘启动, 路径按板上 `/opt/ao486` 计算, 也可以给绝对路径. 硬盘需要 512 字节对齐的原始扇区文件, 支持 CHS 和 LBA28. `--ram` 默认 32 MiB, HP0 直访上限 128 MiB. `--no-cache` 可在相同位流上关闭加速, 全部请求经 GP0 交给 ARM. 客机重启请求会让服务退出, 可再执行启动命令.

板上 `/dev/shm/ao486` 中的 `log` 记录运行进度, `status` 是周期更新的 JSON, `com1` 是原始串口输出. `tools/ctl.py serial` 可以从串口另一端注入文本. 工具只读快照, 没有不断访问 PL 的第二个调试线程. PS 的 PC 服务本身用轮询, 正常会占满一个 A9 核.

## 从源码构建

实测 Vivado 2024.2, GNU Make 4.4, GNU binutils, C++17, g++-arm-linux-gnueabihf, libslirp-dev, mtools, Icarus Verilog 和 Verilator. 主机按 x86-64 Debian 布置. 自编 Linux 还需要 [PRX100 的内核构建依赖](../prx100/README.md#linux-和自动验收). 建议按下面顺序在 `syn/z7lite` 运行. Vivado 与内核源码树占用较大, 不必并发构建.

```sh
make runtime
make hp
make linux RAM=128
make net RAM=128
make linux RAM=32
make net RAM=32
```

- `make hp` 输出 `build/hp/hp.bit` 和 Linux FPGA Manager 使用的 `hp.bin.swap`. `make pc` 生成 GP0 版. 两版各自检查布线后建立和保持时间. 使用非默认安装位置时传 `VIVADO=/path/to/vivado`. 走 Linux 重配时使用换好字节序的文件, 不直接传 .bit.
- `make runtime` 生成 `build/board`. 交叉编译器可通过 `ARM_CXX` 指定. 若编译时没有 libslirp-dev, 程序只能离线运行. 后来才安装头文件时用 `make -B runtime`. ARM 程序通过 dlopen 使用 libslirp, 离线运行不需要在板上装它.
- `linux` 和 `net` 依次使用仓库里的引导器, Linux 5.15.180, musl 1.2.5 和 BusyBox 1.37.0. 首次构建需要下载源码. `.az7` 文件包含引导盘, 内核和 initramfs 的载入地址, 内存大小要和启动时匹配. 网卡版另建内核树, 包含 ISA NE2000 和 ioperm, 启动时带 `ether=10,0x300,eth0`.
- `make win95-test win95-net` 使用 gcc-mingw-w64-i686-posix 和 binutils-mingw-w64-i686, 也可以显式传 `MINGW_CC=i686-w64-mingw32-gcc-posix` 和 `MINGW_LD=i686-w64-mingw32-ld`. 两个应用都用 i486 指令, 不依赖新版 Windows 运行库.

## 硬件和 ARM 各做什么

| 位置 | 职责 |
| --- | --- |
| PL | 仓库中的 ao486 取指, 译码, 读操作数, 执行, 写回, 段检查, 特权指令, 异常和中断入口. `AO486_SPLIT` 在访存和 I/O 处分界 |
| GP0 | 一次挂起一条访存或 I/O 请求. ARM 读取类型, 地址, 权限和数据, 返回结果或异常. PIC 向量通过独立握手提交 |
| HP0 | 授权后 PL 读写物理 DDR, 通过 32 位 AXI 连读四拍填充一行, 写带字节使能. 读缓存一次最多取 8 字节. 写入直达 DDR, 等写应答时允许读已命中的缓存行, 下一笔总线访问和 ARM 服务要等写应答 |
| PS | 4 KiB 两级页表遍历, A/D 位, CR0.WP 和用户权限检查, A20, 跨页异常, VGA, DMA, PIC, PIT, RTC, 8042, COM1, 软驱, IDE 和可选的 NE2000 |
| 操作主机 | 读显存和寄存器快照, 用客机字模和调色板还原文本, 16 色和 256 色画面. 转发键鼠与串口. 浏览器可直接验证客机返回的数据 |

`rtl/hp_cache.v` 放下 512 项页表缓存和 128 KiB 物理地址统一缓存, 每行 16 字节, 直接映射. 读权限不会自动升级为写权限. ARM 遍历页表, 写 A/D 位和执行软驱 DMA 后会通知 PL 失效. 在第二页缺页时, 跨页写不能修改第一页. VGA 和特殊端口始终由 PS 处理. GP0 备选版用 `rtl/hot_cache.v` 单独缓存取指和短数据, 未命中回到 ARM. 路径代号回绕时都会先清空再用.

PIT 默认用 ARM 单调时间推算 1193182 Hz 滴答. 要复现早期的固定步长可以用 `--ticks 8`. 它按轮询次数计时, 不适合比较真实秒数. 客机是 486SX, 没有 x87, Linux 使用内核浮点模拟. 没有接音频, USB 直通, PCI 或图形加速卡. VGA 键鼠通过快照和输入事件提供, 不能替代逐像素时序仿真.

### 486 上的网页

客机程序实际调用自己的 socket, bind, listen, accept, recv 和 send. Linux 走内核 TCP/IP, Windows 95 走 Winsock 1.1. x86 通过 0x300 的 ISA 网卡和 IRQ10 收发. PS 的 libslirp 使用受限网络, 将板上回环口 8086 转到 `10.0.2.15:80`, SSH 再经百兆网线把入口带到主机回环口. Linux 静态设置地址, Windows 从 DHCP 取得地址. 局域网里无需给客机再分配一个地址. `--port` 和 `view.py --http` 可同时改用其他端口.

| 32 位 I/O 端口 | 功能 |
| --- | --- |
| 0x4860 | 读出 0x3031375a. 客机进入监听状态后写 0x48545450 通知控制台 |
| 0x4864 | 写 32 位数, ARM 左旋 7 位再加 0x01048610, 读出结果 |
| 0x4868 | ARM 单调时钟的毫秒计数低 32 位 |
| 0x486c | 0x4864 写入次数低 32 位 |

浏览器给出初值, `/probe/12345678` 让 486 逐轮执行 1024 次 IN 和 OUT, 返回处理器信息和最终结果. `/block/12345678` 在客机内按初值生成 64 KiB. 主页和主机验收脚本分别重算每个 32 位字. 两套客机共用 `guest/index.html`, `guest/exchange.h` 和 `guest/request.h`.

## Windows 95

发布包只带自己写的 Win32 程序, 不带 Windows 或安装盘. 本次在 [windows95 v5.0.1](https://github.com/felixrieseberg/windows95/releases/tag/v5.0.1) 的 1 GiB 原始盘副本上测试. 先用 Windows 的 Standard Display Adapter (VGA), 关闭 3D 迷宫屏保, 从启动组移走 W95Tools. 示例使用英文系统的启动组. 其他语言可传 `--startup`. 准备工具从 MBR 第一个分区读 FAT 起点, 也可用 `--lba` 显式指定. 这张盘是 FAT32, 起点为 63.

### 验证正常关机后的数据

1. 先在 Windows 的设备管理器中为这个硬件配置停用 NE2000. 用下面命令把测试程序放进启动组, 清掉旧的两个结果文件, 将副本传至板卡.
2. 启动后等 Win32 对话框出现. 它会检查 CPUID 和 1024 次 32 位端口往返, 用 ARM 的时钟测量 1 MiB 填写和倒序核对的耗时, 写入 64 KiB 文件并重开校验. 关闭对话框后, 从开始菜单选择关机.
3. 看到可以关闭电源的画面后再停进程并取回硬盘. `check_win95.py` 用 mtools 直接从盘中取报告, 在主机上独立计算每个双字.

```sh
python3 tools/prepare_win95.py original.img diagnostic.img
rsync -azS diagnostic.img "$Z7_BOARD:/opt/ao486/"
python3 tools/run.py disk --hdd diagnostic.img --ram 128 --writeback
python3 tools/check_win95.py --live build/result
```

联网双机包提供了 `--live`. 它等启动组里的 Z7TEST 从 E9h 输出结果, 从 ARM 日志提取 `Z7HOST.TXT`, 同时取回 VGA 和 PS 状态. 工具核对开机设置, Windows 可用内存, 1024 次端口交换和 IDE 写入. 单次测试里 Windows 和 ARM 两个时钟最多容许相差 150 ms 或 ARM 时间的 10%, 取较大的数. 原 Z7 独立包没有这一行命令, 仍能从关机后的硬盘直接复验. 创建自检盘时给每次运行使用新的结果目录, 否则旧的现场记录可能与新盘冲突.

在画面上点 OK 后正常关机. 看到提示可以关电源再执行以下命令.

```sh
python3 tools/run.py stop
rsync -azS "$Z7_BOARD:/opt/ao486/diagnostic.img" readback.img
python3 tools/check_win95.py readback.img --export build/result
python3 tools/check_win95.py build/result
```

导出时会把盘上的 `Z7LOG.TXT` 与现场报告逐字节比较, 再检查 `Z7DATA.BIN` 的全部 16,384 个双字. 已有双机包时可以用 `python3 tools/check_win95.py ../../tests/z7hp25/diag95` 离线复查 128 MiB 的记录.

### 让 Win95 提供网页

如果要在另一份盘上先配网卡, 用 `disk --hdd 配置盘文件名 --port 8086 --writeback` 启动. 在设备管理器中启用兼容 NE2000 的 ISA 网卡, 设 0x300 和 IRQ10, TCP/IP 选 DHCP. 用 `winipcfg` 看是否为 10.0.2.15, 完成正常关机, 用上面步骤取回已配置的盘. 再做成下面的联网副本.

```sh
python3 tools/prepare_win95.py configured.img server.img --web
rsync -azS server.img "$Z7_BOARD:/opt/ao486/"
python3 tools/run.py disk --hdd server.img --ram 32 --port 8086
python3 tools/check_net.py --system 'Windows 95' --out build/win-net
```

当前这块板上准备好的联网盘叫 `win95-net-ready.img`, 在 `/opt/ao486` 下. 可直接用 `python3 tools/run.py disk --hdd win95-net-ready.img --port 8086`. 这份盘也保留了 `C:\Z7TEST.EXE`, 启动网页服务后仍可运行. 运行自动验收脚本时不要同时点击网页或另开自检, 脚本会逐次核对 ARM 上的全局端口计数.

## 自动验收

```sh
make test
make sim-net
make sim-ddr
```

`make test` 包括主机工具正反测试, 端口握手, 缓存, 页表, 外设, NE2000, 两种 Verilator 整核模型与 x86 自检 ROM. `sim-net` 在主机经 libslirp 实测转发, ARP 和 DHCP. `sim-ddr` 用 2 MiB 小模型完成自迁移检查. 单独运行 `make test-host` 仅需要 Python. 以下命令要接板卡, 会重启 486. 全地址测试会覆写预留区. DOS 与 Linux 验收使用单独的 `ao486-check.img`.

```sh
python3 tools/run.py ddr --ram 128
python3 tools/check_os.py --repeat 5 --out build/dos-on dos
python3 tools/check_os.py --no-cache --repeat 5 --out build/dos-off dos
python3 tools/check_os.py --ram 128 --big --out build/linux128 linux
python3 tools/check_clock.py --seconds 15 --out build/clock.json
python3 tools/run.py net --ram 128
python3 tools/check_net.py --system Linux --count 96 --out build/netcheck
```

在发布包里也可以只用 Python 复核已导出的记录. 不用连板卡或准备 Windows 镜像.

```sh
python3 tools/check_win95.py ../../tests/fast
python3 tools/check_net.py --replay ../../tests/fast/win-net/stress --system 'Windows 95'
python3 tools/check_net.py --replay ../../tests/fast/net/stress --system Linux
```

## 双机包的 HP0 版

`make hp` 默认设置 `HP_DIV=23`, 对应 43.478 MHz. 可用 `make hp HP_DIV=27` 复现原独立包的 37.037 MHz. GP0 和探针仍是 33.333 MHz. 用 `python3 tools/run.py info` 核对当前 PL 的实际配置. 升级版在换网口和内存前也能使用原来的 ARM 程序.

新 HP0 版布通 20,641 条线, 使用 15,431 LUT, 4,307 / 4,400 个 Slice 和 39.5 BRAM. WNS +1.363 ns, WHS +0.059 ns, 22 项 DRC 警告. 128 MiB 全地址 PL 写读和 ARM 复核耗时 67.116 s. Linux 进入命令行用时 27.359 s, 8 MiB 文件读写校验共用 18.76 s. Windows 95 上报 130572 KiB, 1 MiB 倒序核对的客机和 ARM 计时分别是 2595 和 2602 ms. 关机后调试口与盘上的文本逐字节相同, 64 KiB 二进制结果通过复算. 记录见 `tests/z7hp23`. 这些时间是现场测量值.

## 实板记录

下面这张表对应独立发布包的 `5a374104`. 2026-12-22 在上述 Z7-Lite 上测得, 单次时间是该次运行的观测值. `tests/fast` 放本版记录, `tests/hp` 和 `tests/pc2` 放较早的直访版和 GP0 版对照. 较早记录中 PIT 可能使用固定步长, 比较性能以 ARM 实时时间为准.

| 项目 | 实测 |
| --- | --- |
| 布线 | 20,690 / 20,690 条完成. LUT 15,431 / 17,600, 寄存器 4,877, Slice 4,292 / 4,400, BRAM 39.5 / 60, DSP 4 |
| 时序 | FCLK0 100 MHz, PLL 分频后 1000/27 MHz. WNS +1.531 ns, WHS +0.089 ns, WPWS +3.000 ns |
| x86 ROM | 直访与关闭加速都返回 `RPVFMCI` 和 0xa048600d. 包含保护模式, 跨页写失败, 页故障恢复, 中断和端口 |
| DDR | 486 先写读高端 127 MiB, 再搬过去检查低端 1 MiB, ARM 逐字复核. 两次全地址测试 79.652 s 和 77.047 s |
| FreeDOS | 32 MiB. 0.989 s 进入 A 盘, 关闭加速 6.689 s. 验证 C 盘 FAT16 写入, 客机和主机分别读回 |
| Linux | 32 MiB 进入命令行 30.10 s, 128 MiB 32.34 s. 实测 IDE 重挂, 串口双向, PS/2 键鼠, awk 浮点, 8 MiB 文件写入和 cksum 共用 22.17 s. `sleep 15` 主机观察 15.13 s |
| Win95 | 32 MiB, 1 GiB IDE 盘. 自动启动自检的 1 MiB 填写及倒序核对用 3049 ms, ARM 同时测得 3047 ms. 关机后取回整盘, 两端 SHA-256 相同, 独立核对 16,384 个字全部相符 |
| Linux 联网 | 128 MiB, 从启动到 HTTP 就绪 36.53 s. 96 次请求完成 98,304 次端口往返, 再传 64 KiB 用 0.264 s. 客机报告 IRQ10 中断 899 次, 收发无错包和丢包 |
| Win95 联网 | 32 MiB, 从启动到 HTTP 就绪 72.44 s. 96 次请求完成 98,304 次端口往返, 再传 64 KiB 用 0.247 s. 在服务继续运行时单独启动自检也通过 |

同一块板, 同一个直访位流, 同一套 FreeDOS 软件使用 ARM 单调时钟测五次, 下表是中位数. `--no-cache` 同时关闭 TLB, 缓存和 HP0 直访. 这组测试只代表这三段 486 代码.

| Z7BENCH.COM | HP0 | 关闭加速 |
| --- | ---: | ---: |
| 524288 轮 32 位旋转, 异或和加法 | 269 ms | 2817 ms |
| 重复使用 8 KiB 缓冲, 共写 256 KiB 并倒序读回 | 81 ms | 781 ms |
| 1024 次 PL 与 PS 端口往返 | 3 ms | 9 ms |

布局接近器件上限. 布线后仍有 15 项 DRC 警告, 包括 DSP 流水级, Slice 共享输入和 MII TX 时钟在普通引脚 L14 上的 PLCK-12. `mii.xdc` 按 [RTL8201F Rev 1.4](https://datasheet.lcsc.com/datasheet/pdf/c2e7c60ebc65f98d7d231878ebe1d643.pdf?productCode=C45044#page=56) 的 9.2.1 和 9.2.2 设置百兆收发时序. RX 偏差 1 ns 和 TX 往返 2 ns 为走线估计值, 尚未用示波器测量. MII 收发在这个约束下通过, 实板网口协商为 100 Mb/s 全双工. 网页耗时包含 SSH, libslirp 和客机处理时间.

32 MiB 联网 Linux 又跑了两组各 1024 次请求, 两次各完成 1,048,576 次端口往返, 没有新增丢包. 第一组发现 HTTP 日志会插在两行串口计时标记之间. 改为一行报告时间和标记后, 第二组传输时并发运行的 40 秒睡眠, 主机观测为 40.256 s, 客机 uptime 相差 40.240 s. 记录见 `tests/fast/net32/joint`.
