# 浏览器直接连板上的 Go 控制台

先把 [板卡和 ARM 程序](README.md#对板上环境的要求) 准备好. 以下命令从 `syn/z7lite` 运行. 只需要主机负责部署, 访问网页, 换系统, 看屏和操作客机都可直接走百兆网口. 板子不用接 HDMI. 本机地址是 `192.168.31.79`, 换板后改成实际地址.

```sh
export Z7_BOARD=root@192.168.31.79
python3 tools/run.py deploy --hp
python3 tools/desk.py deploy --a9 --vbe-hp --cache 128 --start pl-net
```

打开 [控制台](http://192.168.31.79:7010/). 看到 Linux 命令行和网页入口后, 点 [客机网页](http://192.168.31.79:7010/guest/). 选一个初值, 让客机做 1024 次端口交换, 再试传 64 KiB 数据. 当前系统, 计数和串口记录在控制台里都能看到. 页面和字体不依赖外部站点.

- CPU 0 跑 `desk-arm`. 它管理客机进程, 画面, 输入, 快照和网页转发. CPU 1 跑外设服务或 QEMU. 每次只有一个客机在运行.
- PL 档由 FPGA 上的 ao486 运行整个 x86 指令流. A9 处理外设和缺页, 客机写 0x4864 时由 A9 做旋转加法. 普通内存和可选的线性显存走 HP0.
- PS 档用一颗 A9 跑单线程 TCG. 两个网页启动项启用 `z7-io`. 同一段客机代码的 OUT 经过 QEMU 和 GP0 到 `rtl/z7_io.v`, IN 读出硬件结果和计数. 此时 PL 上的 ao486 保持复位. 协同渲染项还会用到 GP0 后面的乘法器和一行缓存. 其余 PS 启动项不需要实验端口.
- 部署工具监听网口的 7010 端口, 没有账号和 TLS, 同一网络上能连到它的人都能切换客机. `--port` 可改管理端口. 回环地址的 8086 留给当前客机. 网页不开放任意文件路径, SSH 或 QMP 命令入口.

从双机运行包执行 `tools/desk.py deploy` 还会把根目录的 `results.html` 一起放到板上. 点画面下的 [实板报告](http://192.168.31.79:7010/results.html) 可查看打包时的两套系统对照, 包括分项时间和现场原图. 这个入口只在板上有报告时显示. 当前管理台自己跑到的分数另外显示在画面下方. [计时方法和复测命令](PERFORMANCE.md) 说明了每项的起点和终点.

打开运行设置里的 **按实测选核心**, 选择在意的项目, 比如冷启动到任务栏, 再次展开菜单, 或编译后执行. 横条越短表示这项耗时越少. 点选用只会更新上面的 PL 或 PS 选项, 等你点启动才会切换客机. 这张表通过 HTTP 范围请求读包内报告的前 8 KiB. 它是当时那套时钟, 介质和翻译缓存下的结果, 换过配置请重新测试. 没有报告或没有对照数据的启动项不会显示这个选项.

## 怎么操作

1. 在运行设置里选 PL 或 PS, 再选启动项, 点启动. 缺少的文件会显示在列表里. 在新会话里按键, 旧浏览器标签页不能把上次的请求发到新客机.
2. 点击画面后直接敲键盘. 捕获鼠标后按 Esc 释放. 手机上可以用触摸和输入文本, 文本按美式键盘逐键发送, 每次最多 512 个字符. 需要组合键时用屏幕下方的按钮.
3. 切换前先保存需要带走的资料. 停止和切换会丢弃本次盘上的改动. 用原尺寸截图保留画面. 要写回原始盘, 在关掉控制台后另用 `tools/run.py disk --writeback`, 具体见 [Win95 自检](README.md#验证正常关机后的数据).
4. 选择 486 基准测试, Windows 95 性能测试或分形渲染, 等实板对测显示完整成绩后, 点切换核心. 两边分别从头跑, 管理台保留每项最近一次通过校验的结果. 重启管理台清空成绩. 这些是当前操作的单次结果. 分形每画完 16 行就更新进度, 最终要核对窗口里 245760 个像素的 RGB 才能计分. 在结束前别把窗口移出屏幕或盖住. 同一核心分别跑过纯 CPU 和协同渲染后, 还能对照绘图耗时和速度比.
5. 在协同渲染的首图验收完成后, 左键点图内某处放大, 右键退回上一级. 按回车以中心放大, 四个方向键每次平移四分之一屏. 数字 1, 2, 3 跳到三个细节, Home 回到全图. 最多放大 22 倍, 到顶后点击仍可移动中心. 每次重画都让 Win95 程序发起新计算, 不会改写首次对测的成绩.

| 启动项后缀 | 内存 | 客机文件和条件 |
| --- | ---: | --- |
| `dos` | 32 MiB | `dos.img` 和 `scratch.img` |
| `bench` | 32 MiB | `compare.img`, 从硬盘启动, 用 8254 计时 |
| `linux` | 128 MiB | PL 读 `linux-128.az7`, PS 读同版 `bzImage` 和 `initramfs.cpio.gz` |
| `lab` | 128 MiB | PL 读 `lab-128.az7`, PS 用同版 `bzImage` 和 `lab.cpio.gz`, 每次新建收件盘 |
| `net` | 128 MiB | PL 读 `net-128.az7`, PS 从 `net/` 读内核和初始文件系统. 两边都用 ISA NE2000 |
| `windows` | 128 MiB | `win95.img`, 可用 `--disk` 换成板上其他盘名 |
| `test` | 128 MiB | `race.img`, 启动组自动运行真彩色和 CPU 测试 |
| `mandel` | 128 MiB | `mandel.img`, 启动组自动运行 640 x 384 定点渲染, 由 486 每 32 步检查一次重复坐标, 桌面设为 1024 x 768 x 32 |
| `coop` | 128 MiB | `coop.img`, PL 跑 486 时请 A9 算迭代, PS 跑 486 时请 PL 算迭代 |
| `www` | 128 MiB | `net-vbe.img`, Win95 配好 NE2000 和 DHCP 后启动 Z7WEB |
| `resume` | 128 MiB | 仅 PS 档, 要先保存桌面 |

启动项编号由 `pl-` 或 `tcg-` 加表里的后缀组成. 例如 `tcg-net` 和 `pl-www`. 接 PRX100 时给部署命令加 `--pair`, 该选项在 eth0 临时添加 `192.0.2.70` 和到 `192.0.2.86` 的点对点路由. 启动任一网页客机后, 按 [双机联调](../prx100/LAN.md) 启动另一块板. 访问 [双机页](http://192.168.31.79:7010/pair/), 请求先交给 PRX100 的客机, 它再调用 Z7 的客机.

## 让 486 自己编译 C

选 `Linux C 工作台`, 或在部署命令里加 `--start pl-lab` 或 `--start tcg-lab`. 不需要 Windows 盘. 等工作台显示就绪, 点编译运行或按 Ctrl + Enter. 示例是 [11 皇后](desk/examples/queens.c), 输出首个棋盘和 2680 个解的总数. 把 `#define N 11` 改成 `#define N 8` 再交一次, 会得到 92 个解. 在编辑器上方切换核心会保留文本. 两边成功运行的源码摘要, 长度和输出一致时, 网页会列出最近一次的编译加运行时间. 刷新页面前可以下载 `main.c`.

Go 收下最多 8192 字节的单个 UTF-8 文件, 写到本次会话独享的 IDE 盘. 第 64 扇区最后写入序号, 长度和 FNV-1a 校验值. 486 每 250 ms 检查一次, 在客机里执行 `tcc -static -o program main.c`, 成功才运行新程序. 命令行里也可以手动敲 `tcc -static /queens.c -o /tmp/q && /tmp/q`. 网页提交的程序从空设备读标准输入, 输出和错误取前 4096 字节送回串口, 同时显示在客机屏幕上. 编译和运行各设 120 秒闹钟, 单文件写入上限 4 MiB.

工作台没有配置客机网卡. 连接管理台的人可以在客机内以 root 身份运行自己提交的代码. 这些计时和大小限制只方便调试, 请只在可信局域网上用. 程序卡住时可重启本次客机.

运行包已经带上编译器和静态库. 从源码做启动包时先 `make linux`, 再 `make lab`. [构建脚本](tools/build_lab.sh) 校验 [Debian 版 TinyCC](https://packages.debian.org/trixie/tcc) 源包, 给 486 另编一套不带 PIE 的 musl 1.2.5. 语法和扩展可查 [TinyCC 手册](https://bellard.org/tcc/tcc-doc.html).

## 准备系统和运行程序

运行包提供了 DOS, Linux 和对测程序, Windows 盘需自备. Windows 上启用真彩色用的是适配 VBE 的驱动, 此次测试桌面为 1024 x 768 x 32. 建议先配置好网卡, 关闭自动屏保并正常关机. 把同一份关机状态的原始硬盘放到主机当前目录, 然后按需制作不同的副本. 已有副本时请换一个空目录.

```sh
python3 tools/prepare_win95.py win95.img race.img --compare
python3 tools/prepare_win95.py win95.img dense.img --dense
python3 tools/prepare_win95.py win95.img mandel.img --mandel
python3 tools/prepare_win95.py win95.img coop.img --coop
python3 tools/prepare_win95.py win95.img net-vbe.img --web
rsync -azS win95.img race.img dense.img mandel.img coop.img net-vbe.img "$Z7_BOARD:/opt/ao486/"
```

PS 档在 armhf Debian 13 上使用 `seabios`, `qemu-system-data`, `qemu-utils` 和运行库. 本次板上已经装了 `qemu-system-x86`. `--a9` 只把专用程序放进 `/opt/ao486/qemu-a9/bin`, 目录下的固件链接指向系统文件. 省略该选项则用系统 QEMU. 只有实际支持 z7-io 并检测到 GP0 端口才列出 PS 网页项, 只有 ISA VGA 支持保存状态并装有 `qemu-img` 才提供保存桌面. PS 协同项要求位流通过 GP0 报告有行计算单元, 同时 QEMU 支持 `z7-io,rows=on`. 用 `python3 tools/run.py probe --rows` 可在不启动 Windows 时先验算一整张图和边界行, 测试前先停止客机.

`dense.img` 只用于[逐步计算对照](PERFORMANCE.md#重新跑), 日常使用管理台可以省掉这张盘. 逐步版和纯 CPU 判环版在 Windows 启动组里都叫 `MANDEL.EXE`. 判环版的标题带 `32-step checkpoints`.

在源码树中还需按 [构建步骤](README.md#从源码构建) 准备 HP0, 运行时和两套 Linux, 再执行如下命令. 管理台用 Go 1.22 或更新版的标准库, 不依赖 npm. 交叉构建 QEMU 用 Debian 13 的 armhf GCC, binutils, dpkg-source, pkg-config, Meson, Ninja 和 Python 3, 需要对应版本的 Debian QEMU 源包或 deb-src 索引.

```sh
make lab desk test-desk build/compare.img build/smc.img build/burst.img build/move.img win95-compare win95-test win95-net
make tcg-a9
```

### A9 编译选项

`make tcg-a9` 在 `build/tcg` 下解包 QEMU 10.0.13 的 Debian 源包, 核对三个文件的 SHA-256, 在独立目录取 armhf 依赖, 用 Cortex-A9 指令和链接时优化交叉编译. 双机包附带源码包, 发行版版权说明, 补丁和目标程序. 工具只从系统固件目录读 BIOS 和 VGA ROM.

额外的编译反馈按下面的顺序采集. 板上的临时 QEMU 会带计数器, 这一步的耗时不参与排名. 采样前会停止正在使用的管理台和客机. 这里用 GCC 14, 采样和反馈编译应当用同一套编译器, 源码和编译选项. 改过 QEMU 后要重新采样.

```sh
make runtime build/smc.img build/linux-128.az7
TCG_PGO=train make tcg-a9
python3 tools/train_tcg.py --windows
TCG_PGO=use make tcg-a9
python3 tools/desk.py deploy --a9 --vbe-hp --cache 128 --start pl-net
```

没有 Windows 盘时去掉 `--windows`, 仍会运行自修改代码盘和 Linux. `tools/train_tcg.py` 通过 SSH 取回 GCC 分支计数到 `build/tcg/counts`, 只在板上临时目录运行采样程序. 清单里的 `.gcda` 文件对应指定版本的编译器和源码. 只使用现成的管理台和模拟器时无需再做采样.

### 键鼠和画面

PL 客机写线性显存时, HP0 在写应答后记录脏范围, A9 在取出范围后再复制. 真彩色桌面由两个 ARM 进程共享一份带序号的画面. Go 跟上帧号时只读受影响的行, 跳帧或刚连上时补整屏. SSH 截图读完就放开文件锁, 在锁外压缩. 复制期间的写入留给下一帧. PS 客机从板上的 Unix 套接字取 RFB 增量画面, 收完一次更新才提交改动行, 用 QMP 送按键和相对鼠标事件. `tools/refresh.patch` 让 QMP 输入也唤醒显示刷新, 没有输入时仍能降频.

浏览器只连接 Go. `/api/frame?id=会话号&after=帧号&wait=1` 至多等 500 ms, 有更新就返回. 静止画面返回 HTTP 204. 去掉 `wait` 可以立即查询. 去掉 `after` 要求完整画面. 帧头按小端依次存 32 位帧号, 16 位宽和高. 后面每块先给 4 个 16 位数表示左上角坐标和宽高, 再跟逐行的 BGRX 像素. 管理台保留每个 32 x 32 块的最后修改帧号, 多个标签页可以按各自的进度补齐.

## 保存和恢复桌面

选 PS 的 Windows 95, 等桌面稳定后试一下开始菜单, 然后关闭菜单. 点保存桌面快照并停止. Go 先释放键鼠, 通过 [QMP](https://www.qemu.org/docs/master/interop/qemu-qmp-ref.html) 暂停机器并执行 `savevm desktop`. 退出后用 `qemu-img info` 确认有内存状态且底盘正确, 才替换上一次快照. 再选 Windows 95 恢复桌面.

[QEMU 的机器快照](https://www.qemu.org/docs/master/system/images.html#vm-snapshots) 位于板上的 `/opt/ao486/.ao486-resume/`. 保持原始盘和 QEMU 文件不变. 若替换它们或改动修改时间, 请重新保存. 恢复从同一状态重新开始, 重启后需要重建的网络连接由客机处理. 快照恢复的时间单独计, 不混入开机测试. 这块板上的原版 ISA VGA 缺少外层状态结构, 随包的 `tools/isa-vga.patch` 按 [上游 ISA VGA 实现](https://github.com/qemu/qemu/blob/master/hw/display/vga-isa.c) 补齐.

## 维护

```sh
python3 tools/desk.py log
python3 tools/desk.py stop
python3 tools/desk.py start --a9 --vbe-hp --cache 128 --start tcg-linux
```

`deploy` 先停止原客机再更新板上文件, `start` 直接使用板上文件. 重新上电后, 如果文件还在, 先运行 `python3 tools/run.py program`. 管理台日志在 `/dev/shm/ao486/desk.log`. 可以从浏览器查看 [/api/profiles](http://192.168.31.79:7010/api/profiles), [/api/status](http://192.168.31.79:7010/api/status) 和 [/frame.png](http://192.168.31.79:7010/frame.png). 客机网页超时时先检查网页启动项, 0x4860 就绪位和客机网卡配置.
