# 在 Z7-Lite 上跑 ao486

Z7-Lite Rev 1.1 的 XC7Z010CLG400-2 上保留完整的 ao486 指令流水线. FPGA 跑 486SX, 单个 Cortex-A9 核负责缺页检查和 PC 外设, 另一个核留给板上的 Linux 和 SSH. 通过百兆网线看 VGA 和操作键鼠. 工程不占 HDMI, 也不需要主机帮忙执行 x86 指令.

实板已从 Bochs BIOS 启动 FreeDOS, i486 Linux 5.15.180 和 Windows 95 4.00.1111. Linux 和 Win95 都能通过客机自己的 TCP/IP 栈和 NE2000 提供网页, 浏览器点一次就能让 486 用 IN 和 OUT 和 ARM 往返 1024 次.

## 先跑起来

以下路径从项目根目录算起. 发布包附带两版位流, ARM 程序, DOS 软盘和 32/128 MiB 两档 Linux 启动包. 使用这些文件无需 Vivado. 源码仓库请先按后文构建.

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
