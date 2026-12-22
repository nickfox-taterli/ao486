#!/usr/bin/env python3
"""离线复查双机包. 只用 Python 标准库, 不打开 USB 或 SSH, 不用 Windows 硬盘."""

from contextlib import redirect_stdout
import argparse
import array
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import check_packed_runs
import check_reports
import check_runs
import check_soak
import pair_trace

PRX = Path(__file__).resolve().parents[1]
Z7 = PRX.parent/"z7lite"
ROOT = PRX.parents[1]
TESTS = ROOT/"tests"


def file_digest(path):
    # Linux 源包比运行时大得多. 边读边算, 内存里最多留一个块.
    value=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            value.update(chunk)
    return value.hexdigest()


def sums(root):
    # 对照压缩包自带的文件清单. 本地后来生成的文件不参与.
    seen = set()
    for line in (root/"SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        file = (root/name).resolve()
        if not file.is_relative_to(root) or file in seen or not file.is_file():
            raise ValueError(f"文件缺失, 位置不对或清单重复, {name}")
        if file_digest(file) != digest:
            raise ValueError(f"校验和不同, {name}")
        seen.add(file)
    needed = (ROOT/"results.html", PRX/"build/prx100.bit", PRX/"build/wire/prx100.bit", PRX/"build/wire-probe/probe.bit",
              PRX/"build/packed/prx100.bit", Z7/"build/hp/hp.bin.swap", Z7/"build/pc/pc.bin.swap",
              Z7/"build/desk-arm", Z7/"build/board/ao486", Z7/"build/qemu-a9/qemu-system-i386",
              Z7/"build/board/pio", Z7/"build/board/pio.rom", Z7/"build/compare.img", Z7/"build/smc.img",
              Z7/"build/race.exe", Z7/"build/dense.exe", Z7/"build/mandel.exe", Z7/"build/coop.exe", Z7/"build/burst.img", Z7/"build/move.img",
              Z7/"desk/mandel.json", Z7/"desk/examples/queens.c", Z7/"build/lab.cpio.gz", Z7/"build/lab-128.az7",
              PRX/"tools/rebuild_linux.sh", PRX/"build/linux/linux-5.15.180.tar.xz",
              PRX/"build/linux/musl-1.2.5.tar.gz", PRX/"build/linux/busybox-1.37.0.tar.bz2",
              Z7/"build/tcg/src/qemu_10.0.13+ds.orig.tar.xz",
              Z7/"build/lab/src/tcc_0.9.27+git20200814.62c30a4a.orig.tar.bz2")
    if not seen.issuperset(needed):
        raise ValueError("清单里缺少位流, 启动文件或测试程序")
    print(f"SHA-256 核对了 {len(seen)} 个文件")


def tool(file, *args):
    # 分开运行, 避免把两块板各自的同名工具混在一起.
    result = subprocess.run([sys.executable, "-B", "-S", file, *args], stdout=subprocess.PIPE, text=True)
    if result.returncode:
        raise ValueError(f"{file.name} 验收失败, {args}")
    return result.stdout.splitlines()


def bitstreams():
    for board in ("hp", "pc"):
        path = Z7/"build"/board/(board+".bit")
        data = array.array("I", path.with_suffix(".bin.swap").read_bytes())
        data.byteswap()
        if data.itemsize != 4 or len(data) < 256 or not path.read_bytes().endswith(data.tobytes()):
            raise ValueError(f"{board} 的 Linux 部署文件和 Vivado 位流不同")
    for file, design, device in ((PRX/"build/prx100.bit", b"prx100", b"7a100tfgg676"),
                                 (PRX/"build/wire/prx100.bit", b"prx100", b"7a100tfgg676"),
                                 (PRX/"build/packed/prx100.bit", b"prx100", b"7a100tfgg676"),
                                 (PRX/"build/wire-probe/probe.bit", b"prx_wire_probe", b"7a100tfgg676"),
                                 (Z7/"build/hp/hp.bit", b"z7_top", b"7z010clg400"),
                                 (Z7/"build/pc/pc.bit", b"z7_top", b"7z010clg400")):
        head = file.read_bytes()[:1024]
        if design+b";" not in head or device not in head or bytes.fromhex("aa995566") not in head:
            raise ValueError(f"{file.name} 的设计名, 器件或同步字不对")
    print("六份位流的文件头和两份 ARM 部署文件通过")


def clocks():
    frequencies = {}
    for name, design in (("plain", "prx100"), ("wire", "prx100"), ("packed", "prx100"),
                         ("probe", "prx_wire_probe"),
                         ("hp", "z7_top"), ("pc", "z7_top")):
        rpt = check_reports.check(ROOT/"reports"/name)
        if (rpt["design"] != design or ("mdc_pc_raw_ns" in rpt) != (name in ("wire", "packed", "probe"))):
            raise ValueError(f"{name} 位流和时序报告不符")
        frequencies[name] = int(1e9/rpt["period_ns"])
        print(f"{name} {frequencies[name]} Hz, 建立 {rpt['setup_ns']} ns, 保持 {rpt['hold_ns']} ns, "
              f"DRC 警告 {rpt['drc_warnings']}")
    return frequencies


def markers(folder, checks):
    for filename, required in checks.items():
        text = (folder/filename).read_text()
        for message in required:
            if message not in text:
                raise ValueError(f"{folder.name}/{filename} 未通过, 缺少 {message}")


def os_checks(path, hz):
    markers(path, {"poweron.log": [f"CPU {hz} Hz "],
                   "selftest.log": ["一级缓存自修改代码检查通过", "HID 报文注入和 HDMI 验收通过"],
                   "dos.log": ["FreeDOS 命令行和 IDE 写盘通过"],
                   "linux.log": ["IDE 卸载再挂载, 浮点模拟和 PS/2 键鼠通过",
                                 "tmpfs 写入并校验 8 MiB 文件通过"]})


def runs(hz):
    probe = TESTS/"probe"
    for name, speed, count in (("10", 10, 256), ("100", 100, 256),
                                ("1000", 1000, 512), ("auto", 1000, 512)):
        print(name, check_runs.frames((probe/(name+".log")).read_text(), speed, count, count//2))
    for name in ("plain", "wire"):
        path = TESTS/name
        os_checks(path, hz[name])
        print(name, check_runs.prx_memory((path/"DDR-256.log").read_text()))
    print("wire", check_runs.frames((TESTS/"wire/packets-long.log").read_text(), 1000, 512, 128))
    packed = TESTS/"packed"
    os_checks(packed, hz["packed"])
    if hashlib.sha256((PRX/"build/packed/prx100.bit").read_bytes()).hexdigest() != (packed/"bit.sha256").read_text().split()[0]:
        raise ValueError("压缩盘实际使用的位流和包里的位流不一致")
    check_packed_runs.check(packed, hz["packed"])
    hp = TESTS/"hp"
    info = json.loads((hp/"info.json").read_bytes())
    if not (info["ports"] and info["hp"] and info["ide_buffer"] and info["rows"] and info["hz"]==hz["hp"]):
        raise ValueError("HP0 的 ARM 时钟读数与报告不符")
    if hashlib.sha256((Z7/"build/hp/hp.bin.swap").read_bytes()).hexdigest() != (hp/"bit.sha256").read_text().split()[0]:
        raise ValueError("HP0 实际部署的位流与双机包不同")
    if (hp/"deploy.log").read_text().count("Z7 x86 PASS") != 2:
        raise ValueError("未通过 Z7 两种模式的 x86 ROM 检查")
    markers(hp, {"dos.log": ["FreeDOS 读写 IDE 通过", "主机单独读回 FAT 文件通过"],
                 "linux.log": ["COM1 接收和发送通过", "tmpfs 8 MiB 文件写入和校验通过",
                               "主机单独读回 FAT 文件通过"]})
    print(check_runs.z7_memory((hp/"ddr128.log").read_text()))
    print(check_runs.z7_memory((hp/"video128.log").read_text(), True, True))
    print(check_runs.z7_pio((hp/"pio.log").read_text(), hz["hp"], 3))
    markers(hp, {"ports.log": ["Z7 GP0 1024 d65a8e06 PASS"], "rows.log": ["Z7 GP0 640x384 41523655 PASS"]})
    for board, folder in ((PRX, TESTS/"diag95"), (PRX, TESTS/"plain/diag95"),
                          (PRX, packed/"diag95"), (PRX, packed/"restart"), (Z7, hp/"diag95")):
        prefix = "PRX" if board == PRX else "Z7"
        if not (folder/(prefix+"HOST.TXT")).is_file():
            raise ValueError(f"缺少现场报告, {folder}")
        result = tool(board/"tools/check_win95.py", folder)
        print(folder.relative_to(TESTS), result[-1])
    for file in sorted(hp.glob("**/network.json")):
        result = tool(Z7/"tools/check_net.py", "--replay", file.parent)
        print(file.parent.relative_to(TESTS), result[0])
    benches = sorted((TESTS/"bench").glob("*/record.json"))
    if not benches:
        raise ValueError("找不到两板的同盘测试")
    for file in benches:
        result = tool(PRX/"tools/bench.py", "replay", "--out", file.parent)
        print(file.parent.name, result[0])


def media():
    # 用交给 TCG 的两个文件, 重新拼出 PL 的启动包. 包里还要能读到真机用过的同版内核.
    with tempfile.TemporaryDirectory() as root:
        for name,paths in (
            ("linux",(PRX/"build/linux/bzImage",Z7/"build/initramfs.cpio.gz")),
            ("lab",(PRX/"build/linux/bzImage",Z7/"build/lab.cpio.gz")),
            ("net",(Z7/"build/net/bzImage",Z7/"build/net/initramfs.cpio.gz")),
        ):
            for size in (("128",) if name=="lab" else ("32","128")):
                dest=Path(root)/f"{name}-{size}.az7"
                opts=["--nic"] if name=="net" else []
                tool(Z7/"tools/media.py",dest,"--kernel",paths[0],"--initrd",paths[1],"--ram",size,*opts)
                if dest.read_bytes()!=(Z7/"build"/dest.name).read_bytes():
                    raise ValueError(f"{dest.name} 与 TCG 使用的内核或根文件系统不同")
        if (PRX/"build/wire/bzImage").read_bytes()!=(Z7/"build/net/bzImage").read_bytes():
            raise ValueError("两板的联网内核不同")
    print("两种内存配置的五个 Linux 启动包, 同盘对照使用的内核和初始文件系统核对通过")


def performance(hz,images):
    # 只认本次交付的两个程序. 两个对照组还要用同一版 QEMU 和相同的翻译缓存.
    root=TESTS/"compare"
    programs={"pl":"board/ao486", "tcg":"qemu-a9/qemu-system-i386"}
    hashes={k:hashlib.sha256((Z7/"build"/v).read_bytes()).hexdigest() for k,v in programs.items()}
    def data(name):
        return json.loads((root/name).read_bytes())
    bench=data("bench/runs.json")
    win=data("win95/run.json")
    dense=data("dense/run.json")
    drawing=data("mandel/run.json")
    coop=data("coop/run.json")
    net=data("net/summary.json")
    smc=data("smc.json")
    if (bench["before"]!=hashes or any(win["before"]["hashes"][k]!=v for k,v in hashes.items()) or
        smc["binary"]!=hashes["tcg"] or not smc["a9"] or not win["a9"] or not win["vbe_hp"]):
        raise ValueError("板上运行的程序和发布程序不同")
    if (win.get("mandel") or dense.get("coop") or drawing.get("coop") or not coop.get("coop") or
        len({r["before"]["hashes"]["disk"] for r in (win,dense,drawing,coop)})!=4):
        raise ValueError("Win95 分项, 逐步计算, 重复检测和协同渲染没有分开")
    for group,run in (('dense',dense),('mandel',drawing),('coop',coop)):
        if (not run.get("mandel") or run["repeat"]<3 or
            any(run[k]!=win[k] for k in ("a9","vbe_hp","tb")) or run["hw"]["hz"]!=hz["hp"] or
            any(run["before"]["hashes"][k]!=v for k,v in hashes.items())):
            raise ValueError("Win95 分形与分项测试的程序, 硬件参数或轮数不对")
        for cpu in ("pl","tcg"):
            for i in range(1,run["repeat"]+1):
                raw=(root/group/f"{cpu}-{i}/race.log").read_bytes()
                if raw.splitlines().count(b"ORBIT 32")!=int(group=="mandel"):
                    raise ValueError(f"{group} 第 {i} 次 {cpu} 的纯 CPU 重复检测回执不对")
    for record in ("burst.json","move.json"):
        if data(record)["before"]["binary"]!=hashes["tcg"]:
            raise ValueError(f"{record} 实板传输测试使用的程序与发布程序不同")
    identity=data("net/run.json")["before"]
    files={"ao486":"board/ao486","probe":"board/probe","qemu-a9/bin/qemu-system-i386":programs["tcg"],
           "pc.bin.swap":"hp/hp.bin.swap","desk-arm":"desk-arm","net/bzImage":"net/bzImage",
           "net/initramfs.cpio.gz":"net/initramfs.cpio.gz","net-128.az7":"net-128.az7"}
    for board,path in files.items():
        if identity[board]!=hashlib.sha256((Z7/"build"/path).read_bytes()).hexdigest():
            raise ValueError(f"网络对照使用的 {board} 和包里的文件不同")
    tb=win["tb"]
    desk=data("desktop/plan.json")
    common=("ao486","probe","qemu-a9/bin/qemu-system-i386","pc.bin.swap","desk-arm","vgabios-vbe.bin")
    if (desk["before"]!=desk["after"] or any(desk["before"][k]!=identity[k] for k in common) or
        set(desk["cores"])!={"pl","tcg"} or desk["samples"]<3 or desk["repeat"]<2):
        raise ValueError("桌面和网页对照环境不同, 或缺少重复操作")
    for i in range(desk["repeat"]):
        for cpu in ("pl","tcg"):
            row=data(f"desktop/{i+1}-{cpu}/run.json")
            for side in ("before","after"):
                state=row[side]
                if (state["profile"]["disk"] not in desk["before"] or
                    (cpu=="tcg" and state["cache"]!=tb) or
                    (cpu=="pl" and state["pl"]["hz"]!=hz["hp"])):
                    raise ValueError("桌面系统盘, 翻译缓存或 PL 时钟不符")
    # 成绩页, 渲染图和 Linux 日志各自读板上文件. 系统盘只带摘要, 仍能核对两次启动用的是否同一份.
    media_hashes={name:hashlib.sha256(path.read_bytes()).hexdigest() for name,path in {
        "bzImage":PRX/"build/linux/bzImage",
        "initramfs.cpio.gz":Z7/"build/initramfs.cpio.gz",
        "linux-128.az7":Z7/"build/linux-128.az7",
        "lab.cpio.gz":Z7/"build/lab.cpio.gz",
        "lab-128.az7":Z7/"build/lab-128.az7",
        "dos.img":Z7/"build/board/dos.img",
        "compare.img":Z7/"build/compare.img"}.items()}
    media_hashes["race.img"]=win["before"]["hashes"]["disk"]
    media_hashes["mandel.img"]=drawing["before"]["hashes"]["disk"]
    media_hashes["coop.img"]=coop["before"]["hashes"]["disk"]
    media_hashes["scratch.img"]=data("linux/plan.json")["before"]["scratch.img"]
    expected={**identity,**media_hashes}
    lab=data("lab/plan.json")
    if (lab["before"]!=lab["after"] or any(expected[k]!=value for k,value in lab["before"].items()) or
            lab["repeat"]<3 or lab["hz"]!=hz["hp"] or lab["cache"]!=tb or set(lab["cores"])!={"pl","tcg"}):
        raise ValueError("编译工作台的文件, 时钟, 缓存或重复次数不符")
    args=["--replay",root/"lab","--identify","--repeat",str(lab["repeat"]),"--cpu",*lab["cores"]]
    tool(Z7/"tools/check_lab.py",*args,"--raw-only")
    if images:
        subprocess.run([sys.executable,"-B",Z7/"tools/check_lab.py",*args],check=True)
    for group,modes,repeat in (("console",["dos","bench","test"],1),
                               ("render",["mandel","coop"],1),("linux",["linux"],3)):
        plan=data(f"{group}/plan.json")
        if (plan["before"]!=plan["after"] or
                any(expected[k]!=value for k,value in plan["before"].items())):
            raise ValueError(f"{group} 和板上其余对照使用的文件不一致")
        args=["--replay",root/group,"--mode",*modes,"--repeat",str(repeat),"--identify"]
        if group=="linux":
            args.append("--logs")
        if group=="render":
            args.append("--views")
        tool(Z7/"tools/check_desk.py",*args,"--raw-only")
        if images:
            subprocess.run([sys.executable,"-B",Z7/"tools/check_desk.py",*args],check=True)
        for cpu in ("pl","tcg"):
            for mode in modes:
                for i in range(repeat):
                    state=data(f"{group}/{cpu}-{mode}-{i+1}/session.json")["status"]
                    if (state["profile"]["disk"] not in plan["before"] or
                        (cpu=="pl" and state["pl"]["hz"]!=hz["hp"]) or
                        (cpu=="tcg" and state["cache"]!=tb)):
                        raise ValueError("管理台时钟, 翻译缓存或启动盘不对")
    if (f"tcg,thread=single,tb-size={tb}" not in bench["args"]["tcg"] or
        net["cache_mib"]!=tb or len(bench["runs"])<10 or win["repeat"]<3):
        raise ValueError("翻译缓存或对照轮数不符")
    if (net["hz"]!=hz["hp"] or win["hw"]["hz"]!=hz["hp"] or
        any(r["hz"]!=hz["hp"] for r in bench["runs"] if r["core"]=="pl")):
        raise ValueError("PL 对照使用的时钟与布线结果不符")
    tool(Z7/"tools/check_smc.py","--replay",root/"smc.json")
    print(tool(Z7/"tools/check_burst.py","--a9","--compare","--replay",root/"burst.json")[-1])
    print(tool(Z7/"tools/check_burst.py","--a9","--compare","--memory","--replay",root/"move.json")[-1])
    for name,script in (("bench","compare"),("win95","compare_win95"),("dense","compare_win95"),
                        ("mandel","compare_win95"),
                        ("coop","compare_win95"),("net","compare_net")):
        opts=["--raw-only"] if name in ("win95","dense","mandel","coop") else []
        tool(Z7/"tools"/(script+".py"),"--replay","--out",root/name,*opts)
    for cpu in ("pl","tcg"):
        b=data("bench/summary.json")[cpu]
        w=data("win95/summary.json")[cpu]
        full=data("dense/summary.json")[cpu]
        draw=data("mandel/summary.json")[cpu]
        mix=data("coop/summary.json")[cpu]
        if cpu=="tcg" and any(len(x["jit"])!=r["repeat"] for x,r in ((w,win),(full,dense),(draw,drawing),(mix,coop))):
            raise ValueError("没有每次启动后的翻译块统计")
        if any(net[cpu+"-"+mode]["n"]<96 for mode in ("net","www")):
            raise ValueError("Linux 或 Win95 网页样本不足")
        print(f"{cpu} 实板基准 {b['wall_s']:.3f} s, Win95 启动 {w['boot_s']:.3f} s, "
              f"含测试 {w['ready_s']:.3f} s, 逐步渲染 {full['draw_s']:.3f} s, 重复检测 {draw['draw_s']:.3f} s, 从开机到画完 {draw['ready_s']:.3f} s, "
              f"协同 {mix['draw_s']:.3f} s, 从开机到画完 {mix['ready_s']:.3f} s")
    if images:
        for script,args in (
            ("compare_win95",["--replay","--out",root/"win95"]),
            ("compare_desktop",["--replay","--out",root/"desktop"]),
            ("check_resume",["--replay",root/"resume"]),
            ("compare_win95",["--replay","--out",root/"dense"]),
            ("compare_win95",["--replay","--out",root/"mandel"]),
            ("compare_win95",["--replay","--out",root/"coop"]),
        ):
            subprocess.run([sys.executable,"-B",Z7/"tools"/(script+".py"),*args],check=True)
        print("管理台交互, 切核跑分, 显存截图和桌面恢复通过")


def pairs(hz):
    page = (PRX/"net/pair.html").read_bytes()
    combinations = {}
    fallback = False
    local_disk = {}
    names = ("Linux", "Windows 95")
    for file in sorted((TESTS/"pairs").glob("*/pair.json")):
        record = json.loads(file.read_bytes())
        sample = record["before"]
        ps,prx=sample["ps"],sample["prx"]
        tcg=ps.get("gp0",False)
        engine="tcg" if tcg else "pl"
        kind="hp" if tcg or ps["hp"] else "pc"
        bit="packed" if "packed" in prx else "wire"
        if prx["hz"] != hz[bit] or ps["hz"] != hz[kind]:
            raise ValueError(f"运行频率和布线报告不同, {file}")
        row = record["probes"][0]
        a, b = row["system"], row["peer"]["system"]
        n = len(record["inputs"])
        if kind=="hp" and prx["ram"]==224 and ps["ram"]==128 and bit=="wire":
            combinations[engine,a,b]=max(n,combinations.get((engine,a,b),0))
        if bit=="packed" and kind=="hp" and a=="Windows 95" and prx["ram"]==32 and ps["ram"]==128:
            local_disk[engine,b]=max(n,local_disk.get((engine,b),0))
        if kind=="pc" and a==b=="Linux" and ps["ram"]==32 and n>=32:
            fallback=True
        with redirect_stdout(io.StringIO()):
            pair_trace.evidence(file.parent, page=page)
        print(f"{file.parent.name}  {a} / {b} ({engine}), {n} 轮, {n*1024} 次交换, {2*n+3} 条 TCP 连接")
    if not fallback:
        raise ValueError("未找到 32 MiB GP0 备选版的互测记录")
    for engine in ("pl","tcg"):
        if any(combinations.get((engine,a,b),0)<(2048 if a==b else 96) for a in names for b in names):
            raise ValueError(f"{engine} 缺少 224 和 128 MiB 下的 Linux 与 Windows 95 互测记录")
        if any(local_disk.get((engine,b),0)<96 for b in names):
            raise ValueError(f"{engine} 缺少板内盘 Win95 和两套 Z7 客机的实测记录")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images",action="store_true",help="同时用 Pillow 和 NumPy 检查 PNG, 键鼠交互和快照")
    args=parser.parse_args()
    if not (ROOT/"SHA256SUMS").is_file():
        raise SystemExit("请在解压的双机包中运行, 源码目录不含实板测试记录")
    sums(ROOT)
    bitstreams()
    hz = clocks()
    runs(hz)
    check_soak.check(TESTS/"packed/soak",hz["packed"],args.images)
    media()
    performance(hz,args.images)
    pairs(hz)
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp)/"results.html"
        tool(Z7/"tools/results.py","--out",page)
        if page.read_bytes()!=(ROOT/"results.html").read_bytes():
            raise ValueError("离线对照页与实测数据不符")
    print("离线对照页与逐轮记录一致, 双机包复核通过")
