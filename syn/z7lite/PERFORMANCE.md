# 在同一块 Z7-Lite 上比较两个 486

在双机包根目录打开 `results.html` 可以切换负载, 看每次冷启动的成绩, 对照实屏. 文件可直接离线打开. 离线页来自同包的 `tests/compare` 和 `tests/pairs`. 管理台里的成绩表则来自自己这次启动的客机, 每列只留本次管理台进程内该核心最近一次成功的成绩.

## 测的是什么

- PL 模式由 ao486 执行指令, 用物理地址统一缓存, 通过 HP0 读写板上 DDR. 页表未命中, 端口和虚拟外设交给 A9. PS 模式用 A9 单线程 TCG 和 `486,-fpu`, ISA 机型和 ISA VGA. 两者的 BIOS, 翻译方式和设备实现有差别, 结果代表这两套可用系统的表现.
- 客机工作线程都限制在 CPU 1, 板上控制程序或 Go 管理台用 CPU 0. 计时不含 SSH 部署镜像的时间. 同一类测试交替先跑 PL 和先跑 PS. 每次冷启动都重新启动进程和客机, 上一轮写入丢弃, 允许板上 Linux 保留文件缓存.
- 没有把分项相加当整机用时. Windows 中的驱动和启动项还会抢时间. 包里的屏幕和管理台分项读客机时钟, 离线 Windows 对照取 ARM 在 E9 标记之间的时间. 每项都核对两边的计时, 最大允许差值为 120 ms 或 ARM 耗时的 10%, 取较大者. 查 JIT 计数在 E9 完成和取图之后.
- Windows 分形程序绘制 640 x 384 个像素. `dense.img` 是逐步版, 按 32 位整数实际做 41,523,655 次迭代. `mandel.img` 和 `coop.img` 仍用相同的初值, 舍入和着色规则, 每 32 步留下一对定点坐标. 两个数都一位不差地重复才提前结束, 后面的轨迹也会重复. 这样只用算 6,458,079 次, 按逐步版的步数上色并报进度. `ps/orbit.h` 同时编进 486 和 A9, RTL 的同一算法在 `rtl/escape_row.v`. 纯 486 判环版另外报告 `ORBIT 32`. 三种版本都每 16 行调用一次 GDI 贴图并向 E9 报进度, 共 24 次. 启动用时截止到程序报告 `START`, 绘图用时从 `DRAW` 到 `ROW384`, 总用时是启动进程到 `ROW384`, 包括创建窗口的时间. 离线页可以拖动滑块对照两边画到同一行时的累计用时. `make sim-mandel` 用 Python 独立计算参考 RGB 和步数, `tools/check_mandel.py` 复查原始显存, 进度和客机时钟.
- 协同版 `coop.img` 在两边运行同一份 Win32 程序. 486 按行给出初值和步长, 对方计算逃逸步数和模方. 486 检查每一列, 自己着色并交给 GDI. PL 跑客机时由 A9 用 `ps/row.h` 算点, TCG 跑客机时由 PL 用 `rtl/escape_row.v` 算行. 计时包含端口开销. 按 `COOP A9` 或 `COOP PL` 检查来源和设备计数, 用和纯 CPU 相同的 RGB 摘要复核全部像素. `make sim-rows` 另外逐点比对硬件和 64 位参考实现. 四路分别算列号除以 4 余数相同的点. 每路一拍迭代一步, 每列再用一拍写结果. 仿真按每行最慢一路的工作量预测忙周期, 384 行合计 1,868,374 拍, 不含读走结果. 离线页把同一核心独立判环的绘图时间当作基准. 协同版要把省下的时间和逐点传输的开销放在一起看.
- 协同程序交卷后, `--views` 在同一客机里依次输入 1, 右方向键, 退格, 2, 3, Home, 回车. 每次都核对窗口原点, 采样步长, 累计迭代次数和全部 RGB. 这段时间不计入首次绘图. `make sim-views` 把客机的收发代码直接接到 ARM 的设备模型, `python3 -BS sim/views.py` 用 Python 整数运算独立复核七张图.
- `tools/check_burst.py --a9 --compare` 在同一份 A9 程序上交替开关 ISA IDE 的 REP 批量传输, 各跑五次. 读 4096 个扇区前后还要覆盖正反向传送, 16 位地址回绕和缺页重试. 这个测试与 PL 的 `tools/run.py pio` 起止点不同, 只用来对照同一核心上的改动.
- 给 `tools/check_burst.py --a9 --compare` 加 `--memory` 可单独开关 MOVS 和 STOS 的页内合并. 实模式和保护模式先检查正反方向, 地址回绕, 同一物理页的两个映射, 自修改代码和缺页重试, 再做 16 轮 4 MiB 清零和 4 MiB 复制. 用时包括前面的检查. 两个版本使用同一份自举盘.
- `compare_desktop.py` 从收到的 BGRX 更新重建画面, 用任务栏, 开始菜单区域和鼠标附近的像素判断操作完成. 计时包含百兆网往返, 桌面合成和主机解析. 浏览器自己的显示器刷新没有计入. 先让桌面运行 18 秒, 首次开菜单单列. `check_resume.py` 会在同一个已打开和关闭过菜单的快照上重复恢复, 每次都要求整帧并再次操作菜单.
- Linux 文件测试由管理台发键盘命令, 用串口等到 `cksum` 和结束标记. `dd` 向内存文件系统写 8 MiB 零再读回校验. `--logs` 另外生成 576 行固定的访问日志, 先核验长度和校验和, 再计时运行 BusyBox 的 `awk`. 结果应有 512 条成功记录, 共 262144 字节, 另有 64 条 404. 两次都从送回车开始, 包括命令启动和串口回传. 联网测试从 Go 接收启动命令开始, 到客机报告 HTTP 已经监听. 每轮同时核对输入值, 端口的运算结果和计数器. PL 的端口服务由 A9 算, TCG 的 `z7-io` 把同样的运算交给 PL. 两边再分别生成一块 64 KiB 数据, 主机按字核对.
- [C 工作台](DESK.md#让-486-自己编译-c) 每边开机三次. 每次先编译运行 11 皇后四遍, 分开统计第一次和后面三次. 编译链接与执行由客机在 fork 前和 waitpid 后读取单调时钟, 总计在单次内相加后才取中位数. 端到端从主机提交到看到完整的 COM1 回执, 包括收件盘轮询和网络. 另外故意交一份错程序, 确认没有执行上次的文件, 再改成 8 皇后, 检查棋盘, 解数, 递归次数和回执序号.
- `tools/compare.py` 对每个核心做七次冷启动, 每次跑五轮. 五轮合计只计从串口 `GO` 到 `BENCH PASS`, 固件到 `GO` 单列. 每次写入后逆序核验, 连续读后核对累加和. 32 MiB 的裸机程序不启动操作系统.

## 重新跑

主机当前目录为 `syn/z7lite`. 先按 [管理台说明](DESK.md) 准备文件. Win95 桌面盘, 性能测试盘, 分形盘和联网盘都需自备. 以下操作会停止或替换当前客机. 主机要有 Python 3, Pillow 和 NumPy.

```sh
export Z7_BOARD=root@192.168.31.79
web=192.168.31.79:7010
d=$(mktemp -d)
python3 tools/run.py deploy --hp
python3 tools/desk.py deploy --a9 --vbe-hp --cache 128 --start pl-dos
python3 tools/desk.py stop
python3 tools/run.py probe --rows
python3 tools/run.py pio --sectors 4096 --repeat 5
python3 tools/check_smc.py --a9 --out "$d/smc.json"
python3 tools/check_burst.py --a9 --compare --out "$d/burst.json"
python3 tools/check_burst.py --a9 --compare --memory --out "$d/move.json"
python3 tools/compare.py --a9 --repeat 7 --out "$d/bench"
python3 tools/compare_win95.py --a9 --vbe-hp --repeat 5 --out "$d/win95"
python3 tools/compare_win95.py --a9 --vbe-hp --mandel --disk dense.img --repeat 3 --out "$d/dense"
python3 tools/compare_win95.py --a9 --vbe-hp --mandel --repeat 3 --out "$d/mandel"
python3 tools/compare_win95.py --a9 --vbe-hp --coop --repeat 3 --out "$d/coop"
python3 tools/desk.py start --a9 --vbe-hp --cache 128 --start pl-dos
python3 tools/check_desk.py --desk "$web" --mode dos bench test --identify --out "$d/console"
python3 tools/check_desk.py --desk "$web" --mode mandel coop --views --identify --out "$d/render"
python3 tools/check_desk.py --desk "$web" --mode linux --repeat 3 --logs --identify --out "$d/linux"
python3 tools/check_lab.py --desk "$web" --repeat 3 --identify --out "$d/lab"
python3 tools/compare_desktop.py --desk "$web" --repeat 3 --samples 6 --identify --out "$d/desktop"
python3 tools/compare_net.py --desk "$web" --repeat 3 --count 256 --identify --out "$d/net"
python3 tools/desk.py start --a9 --vbe-hp --cache 128 --start tcg-windows
python3 tools/check_resume.py --desk "$web" --save --repeat 7 --out "$d/resume"
```

`--save` 会替换原有桌面快照. 已经有对应版本的快照时, 也能去掉它直接测恢复. 没有 Windows 盘可以跳过 Windows 各项和 `--mode mandel coop`, 把 `--mode dos bench test` 改成 `--mode dos bench`, 给 `compare_net.py` 加 `--modes net`.

## 从记录复查

运行包根目录执行下面的命令. 首条用标准库检查清单, 实际部署程序摘要, 时序, 内存, 网络链路, 双机抓包和 Win95 原始帧, 并重建离线对照页. 第二条同时检查 PNG, 键鼠事件和桌面快照.

```sh
python3 -BS syn/prx100/tools/check_release.py
python3 -B syn/prx100/tools/check_release.py --images
```

从源码复查一组单独的对照时, 把运行命令里的测试参数换成 `--replay --out 结果目录`. `check_lab.py` 用 `--replay 结果目录 --identify`. `check_desk.py` 用 `--replay 结果目录` 并保持原来的 `--mode` 和 `--repeat`. `check_smc.py` 和 `check_burst.py --a9 --compare` 都可加 `--replay 记录文件`. `check_resume.py` 支持 `--replay 结果目录`.
