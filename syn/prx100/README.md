# PRX100-D 上的 ao486

目标板是北京智能芯片 PRX100-D, 器件为 XC7A100T-2FGG676, 板上有 50 MHz 晶振, 16 位 DDR3 和 ADV7511. 处理器执行仓库原有的 x86 RTL. FPGA 自己做取指, 分页, 中断, VGA 渲染, 软驱 DMA 和 IDE 传输.

有网线和 Z7-Lite 时可以直接看[双机联调](LAN.md). 联网版位流保留下面的自启动, DDR 和 HDMI, 另有一块 ISA NE2000. 这个目录的普通版和联网版可以独立构建.

用同一张 IDE 盘测试寄存器, 小块缓存和大块内存可看[两板对照](BENCH.md).

## 直接上板

从仓库根目录进入这里. 本机使用 Vivado 2024.2, GNU Make 4.4, Python 3.13, openFPGALoader, PyUSB, Pillow 和 FFmpeg. 另有 Icarus Verilog 和 Verilator 用于仿真. 编译和运行要保留本目录与仓库 rtl, sd 的相对位置.

```sh
cd syn/prx100
make bit
make program SERIAL=ME10E06D1010
python3 tools/pcctl.py status
python3 tools/capture.py build/screen.png
```

- 只有一个 Digilent 下载器时可以省略 SERIAL. 换安装位置时用 `make VIVADO=/opt/.../bin/vivado bit`. 下载只改 SRAM. 再次上电需重新下载.
- 已有发布包时不用跑 Vivado. 在这里运行 `openFPGALoader -c digilent --ftdi-serial ME10E06D1010 --freq 15000000 build/prx100.bit`.
- 位流下好后等几秒, 先显示彩条, 再进 FreeDOS 的 A 盘命令行. 不需要接 SD 卡或运行主机服务. 自启动压缩包在 35 块 RAMB36 中, 含 Bochs BIOS, VGA BIOS 和从原软盘提取的 KERNEL.SYS, COMMAND.COM 及新的 AUTOEXEC.BAT. 日期从 2026-01-01 中午开始. 主机加载时采用主机时间.
- 32 MiB 客户机内存, 另有约 7.9 MiB FAT16 临时 C 盘. `boot` 会重置整机和临时盘. `stop` 让 CPU 保持复位, 输出整屏彩条. `python3 tools/capture.py build/bars.png --bars` 会测量八条颜色和噪声. 采集使用 /dev/video0, YUYV 1280x720 30 fps.
- 板上 LED 为低有效. 从 led[0] 到 led[7] 依次表示 DDR 已校准, 主 PLL 锁定, ADV7511 已配置, 像素时钟锁定, CPU 运行, 磁盘访存, 主机供盘请求, 自启动或下载器忙.

## 操作整机

```sh
python3 tools/pcctl.py type --enter 'ver'
python3 tools/pcctl.py key --hold 0.1 ctrl+esc
python3 tools/pcctl.py mouse -24 18 --buttons 1 --click
python3 tools/pcctl.py console
python3 tools/view.py
```

打开 http://127.0.0.1:8042/ 看实时采集. 点击画面接管键鼠, Esc 释放, 按钮可发送被浏览器拦截的组合键. SSH 可转发本机 8042 端口. 一次只开一个采集窗口. 退出时在终端按 Ctrl+C. 浏览器工具运行时占用下载器和采集卡, 跑其他实板测试前先退出. 鼠标需客户机驱动启用, 支持三个按键. 美式键位, 文本限可打印 ASCII 和回车等控制键. `console` 读取并取走 COM1 及 E9 等调试端口输出.

用 `python3 tools/pcctl.py boot --verify` 切换到仓库原版 FreeDOS 软盘, 出菜单后可用 `python3 tools/pcctl.py key 2`. 用 `--floppy xxx.img` 换成任意 1.44 MiB 软盘. `--ram` 可选 16 到 224 MiB. `--verify` 回读核对上传区. 管理口走 FT2232H 的 USER1 链, 默认 TCK 30 MHz. 多块板时把 `--serial ME10E06D1010` 放在 pcctl 子命令之前. 连线环境不稳可用 `--divisor 1` 降到 15 MHz.

## IDE 硬盘

若要在装盘后退出供盘程序, 可用[压缩盘版](PACKED.md). 实板已经能在 256 MiB DDR 内放下 32 MiB 客机和一张压缩后的 1 GiB Windows 95 盘. 这张盘经千兆网线上传并比对用了 24.60 秒, 后续可直接复用 DDR 内的改动.

小镜像可以直接装到 DDR, 例如 `python3 tools/pcctl.py boot --ram 32 --hdd disk.img --verify`. 需要无头部的原始扇区镜像, 自动按 16 磁头和 63 扇区计算柱面数, 也可加 `--chs 柱面 磁头 扇区`. 镜像加内存超过 246 MiB 时启用按需供盘. 下面两组命令分别在两个终端运行.

```sh
python3 tools/pcctl.py boot --hdd disk.img --remote --ram 32 --verify
```

```sh
python3 tools/pcctl.py --client status
python3 tools/view.py --client
python3 tools/pcctl.py --client stop
```

供盘时进程保持在前台. 客户机访问真实 RTL IDE 端口, FPGA 每次用 8 KiB 交换区向主机请求 1 到 16 个扇区. 主机按需读文件, 默认把写入留在内存, 停止供盘后丢弃. 需要持久化时在第一条命令加 `--writeback`, 会修改指定的文件. 先在客户机内正常关机, 再执行 `--client stop`. 供盘期间其他 pcctl 命令都加 `--client`, 走本地 Unix 套接字. 这时 `--verify` 核对上板固件, 不会预读整张硬盘.

## Linux 和自动验收

```sh
make test
make sim-cache
make sim-boot
make linux JOBS=2
make check-board
make check-dos
make check-linux RAM=64
make check-linux RAM=224
make run-linux RAM=64
```

前四条无需板卡. 实板的 check 目标和 run-linux 都会重启客户机, 按顺序单独运行. 可指定 `SERIAL=...` 和采集卡 `DEVICE=/dev/video0`. 除了具体验收脚本外, 也能用 `python3 tools/board.py --full --divisor 0` 复位 CPU, 跑地址探针, 覆写整个 256 MiB 后再逐字节对比, 需要约七分钟. 之后重新加载软盘或位流.

| 目标 | 检查内容 |
| --- | --- |
| test | Verilog 2005 语法及 Verilator 检查, 设备和缓存测试, 自启动逐笔核对, HDMI 缩放, 主机工具 |
| prove-fifo | Yosys 0.52 归纳证明预取 FIFO 在任意读写, 清空和复位组合下保持对外行为 |
| sim-cache | 用 Verilator 执行实际 BIOS 和引导扇区, 数据写入后重新取指, 要求端口输出 ABBB |
| sim-boot | 同一套整机仿真跑原版 FreeDOS 软盘, 用 CYCLES 调整长度, 输出在 build 下 |
| check-board | 自修改代码, 软盘引导, IDE 扇区读写, 保护模式页探针, VGA 13h 八色图, JTAG 按键和 CH9350L 报文注入 |
| check-dos | 从键盘敲命令向 C 盘写入文件, 从主机直接读 DDR 校验 |
| check-linux | 上传后逐字节校验, 在 Linux 中挂载并重挂 FAT16, 浮点模拟, 按键和鼠标事件, 核对 COM1 和采集卡 |
| run-linux | 装载内核和 initramfs, 进入交互 shell, 无需连接采集卡 |

`make linux` 要用 Debian 上的 GCC 32 位后端, GNU binutils, make, flex, bison, bc, perl, libelf-dev, libssl-dev, Linux 用户态头文件, curl, tar, gzip, bzip2 和 xz. 下载的 Linux 5.15.180, musl 1.2.5 和 BusyBox 1.37.0 源码都在 build/linux 下做 SHA-256 校验. 根文件系统只在 RAM 里, 运行在 486SX 上, 浮点走内核软件模拟. 需要复用已有的内核时只运行 `make linux-loader`, 再用 `python3 tools/pcctl.py boot --ram 64 --kernel bzImage --initrd initramfs.cpio.gz`. 可加 `--append` 替换内核命令行. 必须是支持 i486 的 32 位 x86 内核.

## 移植细节

`core.tcl` 单独综合 CPU 并缓存网表. 导出前清除估频时钟, 在整机阶段重新检查 CPU 引脚确实接上 pc_raw. `make bit` 和 `make wire-bit` 默认 `PC_DIV=20`, 系统时钟 50 MHz. 也可显式设 `PC_DIV=22` 使用 1000/22 MHz. `build.tcl` 同时检查布线后的建立和保持裕量. 分频变化也会重新生成固件的时间参数. DDR 用原厂 MIG, 400 MHz CK, 100 MHz 用户接口, 一次读写 16 字节. 不需要 Quartus, Qsys 或 Nios II.

| DDR 字节范围 | 用途 |
| --- | --- |
| 0 到 RAM 末尾 | x86 物理地址空间, 复位向量别名落在 FFFF0h, A0000h 到 BFFFFh 由 VGA 处理 |
| RAM 末尾到 0F5FFFFFh | 板上 IDE 原始镜像或空白临时盘 |
| 0F600000h 到 0F767FFFh | 1.44 MiB 软盘 |
| 0F7E0000h 到 0F7E1FFFh | 主机供盘交换区 |
| 0F800000h 到 0FFFFFFFh | 四页画面, 每页 2 MiB |

- `pc/pc_memory.v` 把 Avalon 突发合并到 128 位总线, 处理 A20 和 VGA 锁存器. BIOS 没开 L1 时也能用 4 KiB 分布式 RAM 直写缓存. DMA 和主机写入会使对应的缓存行失效.
- 给此目标打开 `AO486_WRITE_THROUGH`. `boot/cache.S` 在板上先执行 A, 把指令改为 B, 经数据端回读, 执行 CPUID 后再取指, 最后 WBINVD 后重试. 原回写模式得到 ABAB, 表示第三步仍执行旧字节. 直写模式得到 ABBB.
- 原 VGA 的可见像素经异步队列写入 DDR, 每四个 RGB 像素一笔. 只提交完整的帧, 消隐期换页. ADV7511 固定输出 1280x720 60 Hz, 中间 960x720 显示 4:3 图像. 支持宽 320 到 960 且为四的倍数, 高 200 到 512 的可见区域. 重复的源行只取一次. 换模式时不完整帧计入丢帧. 溢出指 VGA 打包队列已满, 缺行指 HDMI 开始画这一行时数据还没到.
- `pc/ch9350.v` 接收板载 CH9350L 的 115200 8N1 信号. 兼容状态 0 和状态 2 的常用键鼠报文. 验收包括串行波形仿真和板上从字节层注入 B 键, 尚未验证人手操作实体 USB 键鼠. 两版都没有接声卡, SD 控制器和 HDMI 音频. 普通版不带网卡.
- 调试寄存器以 `pc/pc.v` 和 `tools/pcctl.py` 为准. `status` 里的周期, 访存和磁盘计数为 32 位, HDMI 帧数和视频错误计数为 16 位, 都会回绕. 读 `console` 会弹出队列内容, 用 `status` 不影响串口输出.

## 双机包的 50 MHz 版

普通版和联网版都在 PRX100-D 实板通过 FreeDOS 自动启动, 重新装载软盘, Linux 5.15.180 和 Windows 95. 下面的时钟是按输入晶振和分频设置计算的, 时序来自 Vivado 2024.2 布线报告. 两版都用了 4 个 DSP, 未约束的内部端点和 CDC Critical 均为 0. DRC 仍有 Warning. 详细的 I/O 延时和时钟边界见[下文](#时钟边界复查).

| 项目 | 普通版 | 联网版 |
| --- | ---: | ---: |
| LUT / 寄存器 | 39002 / 19619 | 40036 / 20457 |
| BRAM / 135 | 133.5 | 134 |
| 已布通网络 | 56586 | 58509 |
| WNS / WHS (ns) | +0.723 / +0.049 | +0.343 / +0.029 |
| DRC Warning | 118 | 117 |
| 整片 256 MiB 写入和回读 | 414.6 s | 416.7 s |
| 224 MiB Linux 到用户态 | 20.47 s | 20.45 s |
| Linux 写入并校验 8 MiB | 15.62 s | 15.59 s |
| Win95 可用物理内存 | 228872 KiB | 228872 KiB |
| Win32 自检 1 MiB 写查 | 2183 ms | 1536 ms |
| Win95 关机时 VGA 溢出 / HDMI 缺行 | 0 / 0 | 0 / 0 |

这些是现场记录的一次运行, 8 MiB 测试包含键盘输入, Win32 计时还受后台任务影响. 换模式时两版分别丢弃 4 和 5 个不完整帧. Windows 95 用 JTAG 按需供盘, 测试程序既读回了文件, 也通过 E9h 发出报告. 正常关机后从 FAT32 独立读出两个文件, 比较文本并重算了全部 16384 个数据字. 在 `tests/plain` 和 `tests/wire` 可找到采集卡画面, 控制台输出和导出的数据. [双机互测](LAN.md#实板记录)另有四组 224 MiB / 128 MiB 的系统组合.

```sh
python3 -B -S tools/check_release.py
python3 -B -S tools/check_reports.py ../../reports/plain ../../reports/wire --divider 20
python3 -B -S tools/check_win95.py ../../tests/plain/diag95
python3 -B -S tools/check_win95.py ../../tests/wire/diag95
```

## 第二版独立包的实测条件

以下数据对应保留的 `ao486-PRX100-v2.zip`. 双机包里的普通版和联网版另见[跨时钟复查](#时钟边界复查)和[联网验收](LAN.md).

2026-12-22 的 PRX100-D, Vivado 2024.2, 默认 PC_DIV=22. 整机布线后 39,020 / 63,400 LUT, 19,298 / 126,800 寄存器, 133.5 / 135 BRAM, 4 / 240 DSP. 布线 56,343 / 56,343, 无布线错误. WNS +0.940 ns, WHS +0.053 ns, 未约束内部端点为 0. 时序报告仍有未设置同步 I/O 延迟的端口, 包括异步键鼠输入, 控制信号和指示灯. DRC 保留了 MIG 缓冲, RAMB 异步控制和流水线等警告. 发布包 reports 内有完整报告.

Windows 95 验收使用自备的 1 GiB 原始镜像副本, 32 MiB RAM, CHS 2081/16/63. 测试副本来自 [windows95 v5.0.1](https://github.com/felixrieseberg/windows95/releases/tag/v5.0.1). 在副本中从启动组移出 W95Tools, 关闭 3D 迷宫屏保, 在 Windows 里改用 Standard Display Adapter (VGA), 在这套硬件配置里停用 NE2000. 原镜像与测试副本均未打包. 包内的 PRX100 位流只带 FreeDOS.

读写验收在 MS-DOS 窗口运行 `ver`, `echo ao486-PRX100-Win95>c:\prx100.txt` 和 `type c:\prx100.txt`. 用开始菜单关机, 看到可关闭电源后停止供盘. 这张盘的 FAT32 分区从 LBA 63 开始, 在主机上可用 `mtype -i disk.img@@32256 ::prx100.txt` 复核. 该偏移量只适用于分区起点相同的硬盘.

### Win32 实机验收程序

额外的 `win95/prxtest.c` 在 Windows 95 里读 CPUID 和系统版本, 用不同的数据填 1 MiB 内存再倒序核对, 写 64 KiB 文件后重新打开再读. 用 i486 指令集编译, 只导入 KERNEL32 和 USER32. Debian 可安装 gcc-mingw-w64-i686-posix 和 mtools. 发布包自带 build/prxtest.exe.

```sh
make win95-test
mcopy -i disk.img@@32256 build/prxtest.exe ::PRXTEST.EXE
python3 tools/pcctl.py boot --hdd disk.img --remote --ram 32 --writeback --verify
```

在已准备好的测试硬盘副本上运行, 此处仍假设分区从 LBA 63 开始. 开机等开始菜单可用后, 通过运行对话框执行 `C:\PRXTEST.EXE`. 会写入或覆盖 `C:\PRXLOG.TXT` 和 `C:\PRXDATA.BIN`. 正常关机后在第二个终端停止供盘并检查.

```sh
python3 tools/pcctl.py --client stop
python3 tools/check_win95.py disk.img
```

主机按首分区起点读 FAT, 对照版本, 厂商串和 16,384 个数据字. 厂商串按原版 ao486 的实际拼写 `GeniuneAO486` 校验.
发布包内附这次从盘上导出的两份文件, 不含 Windows 镜像. 解压后在本目录执行 `python3 tools/check_win95.py ../../tests/diag95` 可离线逐字复核.

### 自动启动自检并比对现场报告

双机包里的新版 PRXTEST 也会把同一份报告写到 E9h 调试端口. 在本目录, 用一份已经配好标准 VGA 和桌面登录的 Win95 盘制作自检副本. 第一个命令会清掉副本里的旧验收结果, 把新程序放到启动组.

```sh
python3 ../z7lite/tools/prepare_win95.py --prx-test source.img check95.img
python3 tools/pcctl.py --serial ME10E06D1010 boot --hdd check95.img --remote --writeback --verify
```

看到供盘进程就绪后, 在第二个终端进入同一目录等结果. 此时不要用其他程序读取 COM1.

```sh
python3 tools/check_win95.py --live build/diag95 --device /dev/video0
```

现场报告会存到 `PRXHOST.TXT`. 缺采集卡时省略 `--device`. 在 Win95 里关闭消息框并正常关机, 等提示可以关闭电源再停供盘. 然后从磁盘取回 `PRXLOG.TXT` 和 `PRXDATA.BIN`, 核对所有数据和现场报告. 最后一行可以反复离线执行.

```sh
python3 tools/pcctl.py --client stop
python3 tools/check_win95.py check95.img --out build/diag95
python3 tools/check_win95.py build/diag95
```

### 第二版独立包的运行结果

| 项目 | 观测结果 |
| --- | --- |
| 缓存和实板验收扇区 | ABBB 和 BDPMVKU. 第一个按键来自 JTAG, 第二个来自 CH9350L 字节注入 |
| FreeDOS | 自动启动和重新装载都能进 A 盘. 文件名, 长度, 两份 FAT 和内容一致 |
| Linux 64 MiB | 开启两套时间接口的内核从 CPU 启动到用户态报告用时 21.35 s, 不含上传时间. `sleep 3` 由主机计时 3.11 s |
| Linux 224 MiB | 从启动到用户态 22.11 s, 内核报告 223308 KiB. `sleep 3` 用时 3.11 s. tmpfs 上 8 MiB 零文件的 cksum 与主机相同, 为 2532515601 |
| Windows 95 | 首次在前一版保存的文件可以在新版记事本读回. 新版两次正常关机, 分别采到 25876 和 24839 帧, 溢出及缺行都为 0, 换模式舍弃 5 和 4 帧 |
| Win32 | Windows 4.00 build 1111 报告 32272 KiB. 1 MiB 写入及倒序核对 1554 ms, 64 KiB 文件在客机与宿主机均逐字通过. 鼠标点击正常 |

每个时间都是这台实板单次运行的观测值. 版本号, CPU 厂商串和计时由客户机输出. 运行 Win32 测试程序时, 主机从 JTAG 取到了 CS:EIP 为 `0137:0040115a` 的快照, 对应到可执行文件中的倒序读取循环. 打包时保留了屏幕, 日志, 反汇编片段和时序报告. tests 下带 PC4 字样的是上一版的持久化和输入测试.

## 时钟边界复查

`make audit` 检查普通版, `make audit-wire` 检查联网版. 两个目标重新打开 routed.dcp, 导出 check-timing.rpt, cdc.rpt 和每组前三条时序路径. `tools/check_reports.py` 可直接读发布包里的报告, 不需要 Vivado. 它检查布线, 端点, 建立和保持裕量, 脉宽, DRC 及 CDC 严重项, 同时列出未设置 I/O 延迟的端口个数.

第二版独立包的约束时序通过, 但报告里有 537 个 CDC Critical. 后续版本改了以下电路, 没有用 CDC 豁免消掉报告.

- DDR 读回先锁进 PC 时钟域, 在回送首字的那拍填充缓存. 这样分布式 RAM 的写数据来自本地寄存器. 主机读回也先锁进 PC 时钟域再回答下载器.
- `ddr_bridge` 分开同步读请求和写请求. 请求内容保持到应答返回, DDR 域不用从异步的字节使能判断方向. `make test-ddr` 使用三组不同时钟, 共检查 18000 笔.
- `host_port` 的命令在 Update-DR 锁存. PC 域完成一笔后锁住 128 位结果并翻转应答, TCK 域检测到变化再一起更新结果和序号. 主机每笔检查序号和溢出, TCK 最快 30 MHz. `make test-host-port` 覆盖变长应答, 计数回绕和忙时重提.
- 开机等待, 强制彩条和状态灯选择先在源时钟域锁存. PC, DDR, HDMI 和下载器之间的跨域数据有 10 ns 布线上限. RGMII 与 PC 之间用 8 ns.
- 普通版 `5bd8e92` 的独立复测用 45.455 MHz. 39140 LUT, 133.5 BRAM, WNS +0.978 ns, WHS +0.048 ns. 56772 条可布线网络全部连通. CDC Critical 为 0, CDC-6 有 2 项, CDC-15 有 909 项, 分别对应格雷码指针和使能控制的跨域通道. 仍要结合协议检查, 不能单凭报告断言没有跨时钟风险. DRC 保留 101 条 Warning, 包括 MIG 缓冲和 RAMB 控制信号. 未设 I/O 延迟的端口包括 ADV7511 的 I2C, CH9350L 的串口和复位, MIG 复位, 指示灯和转发的 HDMI 时钟. HDMI 数据与同步脚对转发时钟另设输出延迟.

## 预取队列的时序

50 MHz 的一次布线中, 最长的组合路径从写回级经译码级到预取队列的 RAM 写使能, 经过 21 层逻辑. 原队列满时能不能写入取决于这拍是否也读出, 这条路径影响全部 136 位. PRX100 现在打开 `AO486_PREFETCH_SPARE`, 利用 LUT RAM 的 32 个物理槽放最多 16 项. 满时写指针仍然指向空位, RAM 收到写请求就能先写, 只有真正接收时才推进指针.

`make test-fifo` 用原始和新队列各跑一次 136 位数据. `make prove-fifo` 直接使用两个实际 RTL 实例, 将读写指针和每个有效槽位的对应关系也作为要证明的断言. 每个数据位使用完全相同的地址和使能, 因此归纳证明取一位任意数据. 该证明只涉及这个队列的同步数字行为, 不覆盖整个 CPU 或时钟交叉.

## 补充检查

- i486 的 musl 1.2.5 在短时间睡眠时会调用 32 位 nanosleep. 初版精简内核缺 `COMPAT_32BIT_TIME`, BusyBox 的 sleep 会提前结束. 已经打开这个选项, 并在两块板上按串口消息的实际间隔复核. PRX100 第二版工程包里 `tests/linux-clock` 和 `tests/linux-clock64` 是修复后的日志. 位流和自启动固件没变.
- `python3 tools/check_os.py linux --ram 24 --big-file` 还会在 tmpfs 中建立 8 MiB 的文件, 把校验值送到串口, 与宿主机计算的值比较后清除文件. 这份内核和 initramfs 用 16 MiB 无法装入, 建议先用 64 MiB.
- 最终位流在 CPU 保持复位时从主机写满 DDR 再全部读回, 全部 256 MiB 一致, 加上探针测试共用约 425 秒. 这一步会覆盖内存和临时盘. 完成后重新下载位流可以恢复自启动的 FreeDOS.
