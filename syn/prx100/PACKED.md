# 在 256 MiB DDR 里运行 1 GiB 的 Windows 95 硬盘

压缩盘版在 PRX100-D 上使用同一个 ao486, HDMI 和 NE2000. 主机先把硬盘装进 DDR. 启动后, IDE 访问, 解压和写入都在 FPGA 上完成, 主机可以退出. 这条路径适合容量够用的系统盘. 镜像已经压缩过或预计要大量写入时, 可以用 [主机供盘](README.md) 直接访问原始镜像.

## 自备一张原始硬盘

在 `syn/prx100` 下运行. 需要 Python 3 和 `liblz4.so.1`. 下面以只有一个 FAT32 主分区的 MBR 硬盘为例. Windows 和打包后的系统盘都不在发行包里.

```sh
python3 tools/packed.py build windows95.img win.p4k --ram 32 --fat32
python3 tools/packed.py verify win.p4k
```

- `--fat32` 仅在打包副本中把已释放的簇置零. 分区起点, 簇号和文件位置不变. 两份 FAT 必须相同. 如果需要保留空闲区原字节, 或者用别的文件系统, 请省略此选项.
- `--ram` 指定客机内存, 从 16 到 224 MiB. 打包时已将地址写进表项, 改内存要重新打包. 可显式指定 `--chs C H S`. 盘的 CHS 容量上限为 4 GiB. 不足一柱面的部分读出零.
- 同一页的原文只存一份. 压缩省不下 16 字节时就存原文. 全零页只占表项. 工具会显示盘实际占用和还能改写的页数, 并逐页还原, 检查 SHA-256. 使用 `--fat32` 时内容摘要对应空闲区置零后的盘. `verify win.p4k --output restored.img` 可另存一份还原结果.
- 输入文件不被修改. 输出文件要用新文件名. 操作大镜像推荐使用 64 位主机.

## 下载并启动

双机包已经带有 `build/packed/prx100.bit`. 从源码构建可先运行 `make packed-bit audit-packed`. 在连接多块板时, 使用 PRX100 下载器的序列号. 下面的网口名请换成主机接入同一交换机的接口.

```sh
export SERIAL=ME10E06D1010
openFPGALoader -c digilent --ftdi-serial "$SERIAL" --freq 15000000 build/packed/prx100.bit
python3 tools/pcctl.py --serial "$SERIAL" boot --packed win.p4k --verify --upload-nic enp1s0
python3 tools/pcctl.py --serial "$SERIAL" status
```

也可以用 `make program-packed SERIAL=...`. 默认只通过 JTAG 传盘, 上例用 `--upload-nic` 加速. 省略这个参数就不需要网线. 加 `--ethernet` 才会在客机里打开 NE2000, 仅用网线传盘无需给客机装网卡驱动. 运行中可以用 `pcctl.py` 注入键鼠, 此模式无需 `--client`.

网线装盘仍要接 JTAG, 主机需要 AF_PACKET 权限. JTAG 在客机复位期间设置起止位置, 源 MAC 和本次随机标识. 主机把数据装进 EtherType 0x88b5 的二层帧, 每帧 1024 字节. 板上按顺序接收, 序号不对或不属于本次装盘的帧不写 DDR. 主机经 JTAG 读取进度并按需重发. 加 `--verify` 时, 网线传入的内容由 FPGA 从 DDR 读出逐行比对, 纯 JTAG 模式由主机逐字节回读. 两种模式都在最后才写入盘头并回读.

## 保留本次改动

请在 Windows 里正常关机, 等出现可以断电的画面. 确认盘已空闲后导出, 或者保留 DDR 里的盘直接再启动.

```sh
python3 tools/pcctl.py --serial "$SERIAL" save win.p4k result.img
python3 tools/pcctl.py --serial "$SERIAL" boot --packed win.p4k --reuse
```

`save` 只取回修改页, 在主机上与原来的 `.p4k` 合并为可直接使用的原始硬盘. `--reuse` 检查盘头, 配置和页表, 清掉客机内存再启动. 和 `--verify` 合用会额外回读盘上未修改的数据区. 不能和 `--upload-nic` 同用. 重新下载位流, 断电, 重新装盘或执行 DDR 全量测试都会使原会话失效. 想让下次上电带上改动, 可以把 `result.img` 重新打包.

## 硬件布局与余量

| 位置 | 内容 |
| --- | --- |
| 0 到客机内存末尾 | ao486 内存, 包括 BIOS 和显存窗口 |
| 客机内存之后 | 4 KiB 盘头, 每个逻辑页 4 字节的页表, 对齐到 4 KiB |
| 页表之后 | LZ4 数据或原页, 地址和存储长度以 16 字节为单位 |
| 压缩盘末尾到 0x0f600000 之前 | 写入时分配的整页, 每页 4 KiB |
| 0x0f600000 起 | 软盘, 0x0f7d0000 处另放解压暂存页 |
| 0x0f800000 起 | HDMI 四页帧缓存 |

首次修改一个逻辑页时, 控制器复制或解压旧页, 写入新页后再更新表项. 接着改同一页不会重复占用空间. 删除客机里的文件不会回收已分配的写入页. `status` 显示已用和剩余页数, 查表和解压次数, 以及以 16 字节为单位的读写量. 剩余页耗尽或数据异常会停住盘并锁存错误, 请预留好写入空间. 寄存器 14 是配置和状态, 15 是计数器, 16 控制网口装盘.

## 实板结果

2026-12-22 在 PRX100-D 上, 50 MHz 位流使用 41,343 个 LUT 和 135/135 BRAM. 布线后建立余量 +0.272 ns, 保持余量 +0.049 ns. DRC 有 131 项警告, CDC 关键项为 0. 频率按实际时钟配置计算.

| 测试 | 结果 |
| --- | --- |
| 全部 256 MiB DDR 写入和读回 | 432.2 秒 |
| FreeDOS 和 Linux 5.15.180 | 通过. 224 MiB Linux 到用户态 20.51 秒, 写入和核对 8 MiB 文件 15.63 秒 |
| 16 MiB 随机内容 | 2.4935 秒装入并在板上比对, 独立 JTAG 回读全部内容及两端哨兵通过 |
| 4 GiB 稀疏 IDE 盘 | 两次启动, 两次导出, 跨 1 GiB, 末扇区和共享页写入均通过 |
| 1 GiB Windows 95, CHS 2081/16/63 | 客机 32 MiB, 压缩后 188.797 MiB, 留有 6452 个写入页 |
| 同一诊断盘首次装入 | 千兆链路 24.60 秒, 2 次重试. 早期纯 JTAG 版带回读为 314.51 秒 |
| 首次启动和复用 | 分别导出 836 和累计 1470 页, E9h 报告逐字节吻合, 两次均核对 FAT 里的全部 16384 个字 |
| 两块板上同时运行 Windows 95 | PRX100 32 MiB, Z7-Lite 128 MiB, 两边均为 50 MHz. 2048 轮, 2097152 次 PL/PS 交换, 4099 条 TCP 连接, 64 KiB 整块通过, 无新增丢包 |

另用已安装联网程序的 1 GiB 盘做了长测. 这张盘经网线装入并校验用时 17.7259 秒, 无重试, 留有 6450 个写入页. Win95 桌面静置 7203 秒, 七个采样点的磁盘读写量不变, VGA 帧数和网卡收包数一直增加. 期间 VGA 丢帧计数保持为 1, 关机切换模式后为 5, 各点 HDMI 缺行均为 0.

随后用计算器算 `486 * 7010`, 通过剪贴板粘到记事本并保存为 `C:\CALC486.TXT`. 正常关机后导出累计 858 个修改页. 从 FAT32 读回的 8 个字节是一个空格和 `3406860`. 复用 DDR 重新开机, 再次打开文件. 三次采集里七位数字的黑白像素逐个一致. 可在双机包的 `syn/prx100` 下运行 `python3 tools/check_soak.py ../../tests/packed/soak --images` 复查.

`make test-packed sim-packed` 运行解码器, 控制器, 以太网加载器和整机回归. 实板可用 `python3 tools/check_packed.py --serial "$SERIAL"` 检查 4 GiB 边界, 会替换板上的盘. 压缩盘联网演示另见 [LAN.md](LAN.md).
