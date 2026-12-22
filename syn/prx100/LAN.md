# 把两台 486 接到同一台交换机

PRX100-D 使用 FPGA 上的 ao486. Z7-Lite 可以用 FPGA 上的 ao486, 也可以让 A9 用 TCG 执行 x86, 此时端口运算交给 PL. 网页由 PRX100 上的客机提供. 浏览器给出随机的 32 位输入, PRX100 通过板载网口向 Z7 上的客机请求运算, 两台 486 和浏览器各算一次. 可以用两套 Linux 直接重现, 有装好网卡的 Windows 95 硬盘时也可以分别换系统.

## 从局域网直接访问

可以先用这一组命令. 板上运行 [Go 管理台](../z7lite/DESK.md), 浏览器直接连 Z7. 项目目录, 接线和工具见下节.

```sh
cd syn/prx100
export Z7_BOARD=root@192.168.31.79
export SERIAL=ME10E06D1010
python3 ../z7lite/tools/run.py deploy --hp
python3 ../z7lite/tools/desk.py deploy --a9 --pair --vbe-hp --cache 96 --start pl-net
python3 tools/pair_demo.py --serial "$SERIAL" --device /dev/video0 --trace \
    --desk 192.168.31.79:7010 --count 96 --out build/go-demo
```

- 打开 [局域网双机页](http://192.168.31.79:7010/pair/). 该入口在板上的 Go 服务里. 它把浏览器的请求转给 PRX100 客机, 接着把 PRX100 发起的第二条连接转给本机客机. 一次端口测试仍然经过两块网卡和两边的客机程序.
- 主机上的 [HDMI 双机预览](http://127.0.0.1:8048/#hdmi) 需要保留主机进程和采集卡. 只要局域网页面时加 `--check-only`. PRX100 使用 Linux 或压缩盘时, 验收结束后两端仍可运行. 使用 `--prx-hdd` 时供盘依赖主机进程.
- 测试结束后, 在 [管理台](http://192.168.31.79:7010/) 切换到任一网页服务启动项. 等它就绪后, 重新打开双机页, PRX100 可以继续使用同一套程序. 使用 PS 网页启动项时, A9 的虚拟网卡负责收发, 独立进程从 GP0 读取 FPGA 内的交换计数和就绪位, 与 QEMU 返回的计数核对.
- 两个网址中的管理地址和 `Z7_BOARD` 要指向同一块板. `--desk` 自动沿用当前客机, 和 `--gp`, `--z7-ram`, `--hdd` 分开使用. 给管理台加 `--pair` 时, 临时 IP 和路由由管理台维护到它停止为止.

## 通过主机转发跑两台 Linux

以下命令在双机包的 `syn/prx100` 下运行. 包里带位流, 引导程序, ARM 程序和 Linux. 直接使用源码时先看下方的构建步骤.

```sh
cd syn/prx100
export Z7_BOARD=root@192.168.31.79
export SERIAL=ME10E06D1010
python3 tools/pair_demo.py --serial "$SERIAL" --device /dev/video0 --trace --out build/demo
```

1. 两块板的 RJ45 接同一个二层网络. 主机需要能通过 SSH 免交互登录 Z7 上的 ARM Linux, 通过 Digilent 下载器连接 PRX100. 按实际情况换掉 SSH 地址, 下载器序列号和采集设备. Z7 不接 HDMI.
2. 主机用 Linux, Python 3.10 以上, PyUSB, Pillow, NumPy, SSH, rsync, openFPGALoader. 接入 HDMI 采集卡还要 FFmpeg. Z7 使用[这里的板上系统和 DDR 配置](../z7lite/README.md#对板上环境的要求), 另外需要 iproute2, libslirp0, 使用 `--trace` 时还要 tcpdump.
3. 脚本会重启两台 486. Z7 默认部署 HP0 版, 启动 128 MiB 客机. PRX100 下载 `build/wire/prx100.bit`, 完成板内自启动后再从下载器启动 64 MiB 客机. 两边都在 HTTP 监听成功后发出就绪标记. 主机随后检查网卡, 做五轮端口运算和一次数据传输, 保存两台客机画面并打开控制台服务.
4. 等终端提示可以打开页面后, 访问[双机联调页](http://127.0.0.1:8048/#hdmi). 展开 `同时看两台桌面` 并排预览实机, 收起或切走标签时暂停刷新. 点击预览或控制台链接, 分别查看[PRX100 的真实 HDMI 采集](http://127.0.0.1:8042/)和[Z7 的客机 VGA 显存](http://127.0.0.1:7010/). 点画面后发送键鼠, Esc 释放. Z7 单机服务在 [8086 端口](http://127.0.0.1:8086/). 从另一台电脑操作时用 SSH 把这四个 TCP 端口转发到本地.
5. 用 Ctrl+C 结束. 脚本收起自己启动的控制台, SSH 转发和 Z7 的临时地址. PRX100 如果使用主机供盘, 会同时停止供盘和 CPU. 使用板内盘的客机可以继续运行. 两块板的 PL 都只做易失性配置.

| 可选参数 | 用法 |
| --- | --- |
| 省略 `--device` | 不需要采集卡和 FFmpeg, 只提供 Z7 控制台. 打开 http://127.0.0.1:8048/ |
| `--count 96 --check-only` | 验收完成后自动退出, 可测 3 到 2048 轮. 测试过程中不要从别的窗口发请求, 脚本会核对全局计数 |
| `--ram 224` | 指定 PRX100 客机内存 MiB, 可用 16 到 224, 主机供盘的 Win95 也通过了 224 MiB 测试 |
| `--z7-ram 128` | 指定 Z7 客机内存 MiB, 选 32 或 128. Win95 和 GP0 默认 32, HP0 Linux 默认 128. 与 `--keep-z7` 互斥 |
| `--keep-z7` | 沿用 `tools/run.py` 已经启动的 PL 网页客机, 端口应为 8086. 使用带 `--pair` 的管理台时改用 `--desk` |
| `--skip-program` | PRX100 已有本项目带网口的位流, 跳过下载, 仍会重新启动客机 |
| `--gp` | Z7 没有 HP0 预留区时走 GP0, 使用 32 MiB 客机, 启动较慢 |
| `--port 8049` | 换一个本机联调页端口. Z7 控制台, PRX100 控制台和 Z7 单机网页端口不变 |

## 数据实际经过哪里

```text
浏览器 127.0.0.1:8048
  -> SSH 到 Z7 的 ARM
  -> Z7 eth0 192.0.2.70  ->  交换机  ->  PRX100 192.0.2.86:80
  -> PRX100 客机 socket, 读取请求

PRX100 客机另开一条 TCP 连接
  -> NE2000 0x300 IRQ10  ->  RGMII  ->  交换机  ->  Z7 eth0 192.0.2.70:8086
  -> ARM 上的 relay.py 或 Go 管理台  ->  127.0.0.1:8086  ->  libslirp
  -> Z7 客机 NE2000  ->  10.0.2.15:80
  -> Z7 上的 x86 客机通过 0x4864 和另一侧交换数据
```

- 两条 TCP 连接都经过网线. ARM 只在原来 eth0 上添加一个临时地址和到 .86 的单主机路由, 不改 DHCP 地址和网关. `net/relay.py` 只转发来自 .86 的连接. .70 和 .86 是本实验专用地址, 请确保同一条链路上没有其他设备使用它们.
- PRX100 的网口由 RTL 实现. 接收侧有八个 2 KiB 槽, 通过校验后进入 NE2000 的共享包内存. 两组 16 KiB 缓冲和启动 ROM 复用八块 RAMB36, 解压后才放行接收. 发送端另用半块 RAMB36. 网卡通过远程 DMA 端口与 486 交换字节.
- Z7 的网页请求走客机自己的 TCP/IP 和 NE2000 驱动. 物理网口由 PS 上的 Linux 使用, 虚拟网卡由 ARM 提供. `/probe/` 每次让 Z7 上的 486 执行 1024 轮 OUT 和 IN. `/block/` 让它生成 64 KiB, PRX100 校验并变换, 浏览器独立逐字复算. 网页显示的是这条完整路径的耗时.
- PRX100 用 Linux 时设置接收窗口上限, 给 NE2000 的 13 KiB 接收环留出余量. Linux 8390 驱动有时只写页号而不写开始或停止位, 网卡会保留原状态. Win95 在这块 16 位卡上采用的地址是 `02:02:48:48:60:60`, Linux 用 `02:48:60:01:00:01`. 切换系统时脚本会刷新 PS 上 .86 的动态邻居记录.

## 实板记录

2026-12-22 在同一台交换机上测试. PRX100 是 50 MHz, 224 MiB. Z7 用 HP0 时是 43.478 MHz, 128 MiB. 最后一行单独测 GP0, 33.333 MHz, 32 MiB. Windows 95 使用 4.00.1111. 这里 PRX100 的 Win95 用 JTAG 供盘. 各行都在百兆物理口抓包, 没有新增客机网卡丢包. 数据块时间是各轮末尾的一次实测, 含数据生成, 比对, 变换和转发.

| 记录目录 | PRX100 | Z7 | 轮数 | ARM 端口交换 | TCP 连接 | 64 KiB 用时 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| linux-linux | Linux | Linux | 2048 | 2097152 | 4099 | 0.542 s |
| win95-linux | Windows 95 | Linux | 96 | 98304 | 195 | 0.584 s |
| linux-win95 | Linux | Windows 95 | 96 | 98304 | 195 | 0.658 s |
| win95-win95 | Windows 95 | Windows 95 | 2048 | 2097152 | 4099 | 0.372 s |
| gp-linux | Linux | Linux | 32 | 32768 | 67 | 1.907 s |

双 Windows 的第一轮长测在第 57 次请求收到 HTTP 502. `tests/retry/early/pair.pcap` 中, PRX100 的 1081 端口向 Z7 的 8086 建立连接, 约 3 秒内没发出请求数据, Z7 客机的 `select` 已到时. 现在转发端等收到首批数据再接通 486. 上表双 Windows 从头重测, 没有跳过失败的轮次. Z7 沿用前一轮的客机, 所以桌面上累计次数更大. 每一组都用独立读取的开始和结束计数之差来验收.

## 复核结果

解开双机包后, 在 `syn/prx100` 用 Python 3.10 或更新版本即可复核表中五组记录, 不需要连板, 安装额外库或准备 Win95 盘. 第一条命令也检查文件清单, 位流, 时序, 内存遍历, Windows 自检和两板跑分. 后两条单独复核一组, 会把从网线重组的网页和实际 HTML 文件逐字节比较.

```sh
python3 -B -S tools/check_release.py
python3 -B -S tools/pair_trace.py ../../tests/pairs/win95-win95 --page net/pair.html
python3 -B -S tools/pair_trace.py ../../tests/pairs/linux-linux --page net/pair.html
```

本机另跑的记录可这样复查.

```sh
python3 tools/check_pair.py --replay build/demo --trace
python3 tools/pair_trace.py build/demo
```

第一行核对测试记录, 实线数据和计数, 第二行也可单独运行. `pair.json` 有每轮边界值或随机数, 客机回复和两端管理口的前后快照. `block.bin` 是 PRX100 处理后返回的 65536 字节. `prx.com1` 是 PRX100 客机日志, `z7.png` 为 Z7 显存画面, 接了采集卡还会有 `prx.png`. 多次验收时给每次指定不同的 `--out` 目录.

用 `--trace` 时会在 Z7 上以非混杂模式记录 .70 和 .86 之间端口 80 与 8086 的 TCP 流量到 `pair.pcap`. 离线工具核对 IP 和两块板的硬件地址, 按客户端初始序号区分复用的端口, 重组两条路径的每份 HTTP 报文, 将变换前后的 16384 个字分别重算. 没有抓包时只运行第一行并去掉 `--trace`. 16 位网卡计数按模 65536 求差. 不把客机上显示的一行 PASS 当作全部验收依据.

## 单独测 PRX100 网口

已运行 PC 时, `python3 tools/wire.py --serial "$SERIAL" --divisor 0` 只读状态, 主机供盘时则用 `python3 tools/pcctl.py --client status`. 下面的 `--check` 会停下 PC, 让 JTAG 代替 NE2000 驱动, 对端用同交换机的 Linux 主机网口. 帧只在两端硬件地址之间传输, 类型为 88b5h. 主机需要 AF_PACKET 权限. 普通整机位流没有网卡, 联网整机使用自动协商. 要逐档测试需下载独立探针.

```sh
make wire-probe
openFPGALoader -c digilent --ftdi-serial "$SERIAL" --freq 15000000 build/wire-probe/probe.bit
for m in 10 100 1000 auto; do
    python3 tools/wire.py --serial "$SERIAL" --divisor 0 --speed "$m" \
        --check enp1s0 --rounds 256 --bursts 128 --sample || break
done
```

`--speed` 通过管理线改变全双工通告能力, 保持自协商, 需交换机支持. `--sample` 读最近一帧的前 16 拍. 10 Mb/s 实测有时比 100 Mb/s 多一个前导半字节, 接收器在前导码末尾的 D 重新对齐, 帧内不会再改相位. 探针和联网版共用 MAC, RGMII 和 NE2000. 探针没有 CPU 和 HDMI, 检查结束后用 `make program-wire` 或双机脚本恢复联网整机.

| 探针档位 | 互发轮数 | 连续八帧组数 | 板卡发出 | 板卡收到 | 中断 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 10 Mb/s | 256 | 128 | 2304 | 3328 | 4736 |
| 100 Mb/s | 256 | 128 | 2304 | 3328 | 4736 |
| 1000 Mb/s | 512 | 256 | 4608 | 6656 | 9472 |
| 自动, 协商到 1000 Mb/s | 512 | 256 | 4608 | 6656 | 9472 |

每轮检查 9 种帧长, 比较全部字节, 短帧填充, 接收 FCS 和中断. 每组突发由主机连续送 8 个 1514 字节的包, 接收完只清一次中断. 表中四次独立测试的坏帧, 溢出和漏包计数都为 0. 表里是协商档位和测试帧数, 数据经 JTAG 逐帧检查, 无法据此推算吞吐上限.

另做了并发压力测试. 这台主机持续向 Z7 传大文件时, 混用系统的 fq_codel 发送队列曾在千兆档超时. 一次复现中, 主机队列累计丢包数从 5 增至 19, 本机抓到来自 PRX 的 1142 帧, 反向只抓到 1141 帧, 与 PRX 收发计数相符. 重测时加 `--direct` 使用 Linux 的 PACKET_QDISC_BYPASS. 这只影响测试套接字, 不改主机网口配置. 384 轮加 128 组突发实测发 3456 帧, 收 4480 帧, 中断 7040 次, 不补发. 这种模式下本机 tcpdump 可能只看到来自板卡的方向. 运行双机联调时仍使用正常的 TCP/IP.

PHY 地址为 1, 读出的 ID 为 `001cc915`. [RTL8211E 数据手册 9.6.1](https://www.t-firefly.com/download/firefly-rk3288/hardware/RTL8211E%28G%29-xx-CG_DataSheet_1.3.pdf#page=62) 给出的 MDC 周期下限 400 ns, MDIO 读出上限 300 ns, 建立和保持各需 10 ns. `net/paths.tcl` 按 32 分频和 PC 时钟的真实采样位置约束, 额外留 2 ns 走线偏差. RGMII 双沿各有输入输出延时, IDELAYE2 取第 11 档. 延时取值来自手册, 板卡接法和布线扫描, 没有示波器测量. 探针的 WNS +0.343 ns, WHS +0.114 ns. `tools/check_reports.py build/wire-probe` 检查最小和最大延时是否都覆盖端点, 脚本也可读发布包内的报告.

## 换成 Windows 95

两份磁盘都要是已安装好系统的原始盘. 不随包提供 Windows. 本次用 [windows95 v5.0.1 的本地副本](https://github.com/felixrieseberg/windows95/releases/tag/v5.0.1), 采用 Standard Display Adapter (VGA), 关闭屏保, 从启动组移出原来的集成工具, 设成能直接进入桌面. 在两份盘中启用 ISA NE2000, 端口 300h, IRQ 10, 安装并绑定 TCP/IP.

- PRX100 设静态地址 `192.0.2.86`, 掩码 `255.255.255.0`, 不用网关. 可先用 `python3 tools/pcctl.py --serial "$SERIAL" boot --hdd prx-base.img --ethernet --remote --ram 32 --writeback` 手动配网, 另开终端运行 `python3 tools/view.py --client` 操作. 正常关机后退出控制台并执行 `python3 tools/pcctl.py --client stop`.
- Z7 设 DHCP, 由 libslirp 分配 `10.0.2.15`. 参照 [Z7 的联网盘步骤](../z7lite/README.md#让-win95-提供网页). 下列命令以配好网络的两份盘为起点. 准备程序使用 mtools 复制硬盘, 清理相互冲突的启动项并回读核对程序, 不替你更改网卡配置.

```sh
python3 ../z7lite/tools/prepare_win95.py --prx prx-base.img prx-ready.img
python3 ../z7lite/tools/prepare_win95.py --web z7-base.img z7-ready.img
rsync -S z7-ready.img "$Z7_BOARD:/opt/ao486/"
python3 tools/pair_demo.py --serial "$SERIAL" --device /dev/video0 --trace \
    --prx-hdd prx-ready.img --hdd z7-ready.img --out build/two95
```

`--prx-hdd` 是主机上的文件名, PRX100 通过 JTAG 按需读写 IDE 扇区. `--hdd` 是 ARM 板上 `/opt/ao486` 下的文件名. 两个选项可以分别省略, 对应的板就用 Linux. 双机脚本默认不回写磁盘. 程序都通过 Winsock 1.1 提供服务, PRXPAIR 用 E9h 端口报告就绪, Z7WEB 用 4860h 端口报告就绪. Win95 桌面出现后还要等启动组运行完.

### 装入 DDR 后撤掉主机供盘

先按前面的步骤准备 `prx-ready.img`. 在已开 `--pair` 的 [Go 控制台](../z7lite/DESK.md) 选 Windows 95 网页服务, 等待网页可用. 下面的 `--desk` 会沿用已经启动的服务. 也能把 `--desk 192.168.31.79:7010` 换成 `--hdd z7-ready.img` 让脚本负责启动 Z7. 主机网口名以实际为准, 没有 AF_PACKET 权限就省略 `--upload-nic enp1s0`.

```sh
python3 tools/packed.py build prx-ready.img prx-ready.p4k --fat32 --ram 32
python3 tools/pair_demo.py --serial "$SERIAL" --device /dev/video0 --trace \
    --prx-packed prx-ready.p4k --upload-nic enp1s0 --desk 192.168.31.79:7010 --out build/packed-pair
```

这条路径直接选用 `build/packed/prx100.bit`, 详细布局和保存方法见 [PACKED.md](PACKED.md). 想复用尚在 DDR 的盘, 将 `--upload-nic enp1s0` 换成 `--reuse`. 联调结束后, 主机只撤掉临时的网络转发和网页. 客机所有 IDE 读写都留在 PRX100 上.

## 从源码构建

按 [PRX100 构建要求](README.md#linux-和自动验收)和 [Z7-Lite 构建要求](../z7lite/README.md#从源码构建)准备工具. 下面仍在 `syn/prx100` 执行. 用发布包直接验收可以跳过这一节.

```sh
make test test-wire
make wire-bit
make linux JOBS=2
make wire-linux
make -C ../z7lite runtime
make -C ../z7lite hp
make -C ../z7lite net RAM=128
```

GP0 版对应 `make -C ../z7lite pc` 和 `make -C ../z7lite net RAM=32`. Windows 程序用 `make wire-win95` 和 `make -C ../z7lite win95-net`. 两个工程用同一套 i486 联网内核和请求解析器. 普通 `make bit` 输出 `build/prx100.bit`, 联网版输出 `build/wire/prx100.bit`, 两者分开保存.
