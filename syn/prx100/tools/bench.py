#!/usr/bin/env python3
"""让两块板跑同一份 x86 代码, 用主机经过的时间交叉检查 8254 和中断."""
import argparse
from contextlib import closing
import hashlib
import json
import math
import os
from pathlib import Path
import re
import statistics
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
IMAGE = ROOT / "build/bench.img"
HZ = 1193182
TESTS = ("alu", "verify_2k", "read_2k", "verify_256k", "read_256k")
GO = b"\r\nGO\r\n"
PASS = b"AO486 BENCH PASS\r\n"
FAIL = b"AO486 BENCH FAIL"


def parse(raw, seconds):
    if raw.count(GO) != 1 or raw.count(b"AO486 BENCH 1 ") != 1 or FAIL in raw:
        raise ValueError("引导盘没有正常开始, 或客机报告校验失败")
    lines = raw.split(GO)[1].split(b"\r\n")
    if len(lines) != 10 or lines[5] or lines[7:] != [b"", PASS.strip(), b""]:
        raise ValueError("串口的轮数或结束标志不对")
    rows = []
    for i, line in enumerate(lines[:5], 1):
        if len(line) != 57 or not line.startswith(b"RUN %d  " % i):
            raise ValueError(f"第 {i} 轮编号或数据长度不对")
        fields = [line[n:n+10] for n in range(7, 57, 10)]
        if any(not re.fullmatch(rb" *[1-9][0-9]*", v) for v in fields):
            raise ValueError(f"第 {i} 轮数据格式不对")
        rows.append(list(map(int, fields)))
    if not re.fullmatch(rb"TOTAL   *[1-9][0-9]*", lines[6]):
        raise ValueError("缺少总计时")
    ticks = int(lines[6].split()[1])
    # 包含串口和屏幕打印, 总时间应该略大于所有小项之和.
    if not sum(map(sum, rows)) <= ticks < 2**32:
        raise ValueError("8254 总数不合理")
    duration = ticks / HZ
    if not math.isfinite(seconds) or seconds <= 0 or abs(seconds-duration) > max(.075, seconds*.02):
        raise ValueError(f"主机计时 {seconds:.3f} s 和 8254 的 {duration:.3f} s 差太多")
    ms = {name: round(statistics.median(values)*1000/HZ, 3)
          for name, values in zip(TESTS, zip(*rows))}
    return {"ticks": rows, "total": ticks, "median_ms": ms}


def collect(read, out, timeout):
    data = bytearray()
    start = None
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        chunk = read(len(data))
        now = time.monotonic()
        if chunk:
            data.extend(chunk)
            print(chunk.decode("ascii", "replace"), end="", flush=True)
            if start is None and GO in data:
                start = now
            if FAIL in data or PASS in data:
                break
        time.sleep(.01)
    (out/"serial.txt").write_bytes(data)
    if start is None or PASS not in data:
        raise RuntimeError("没有跑完, 请看串口输出")
    return round(now-start, 6)


def prx(args):
    from board import Board
    from capture import capture_pc
    from pcctl import boot, read_console
    with Board(args.serial, 0) as board:
        boot(board, floppy=None, hdd=IMAGE, verify=True)

        def read(_):
            data, lost = read_console(board)
            if lost:
                raise IOError("COM1 输出溢出")
            return data

        seconds = collect(read, args.out, args.timeout)
        hz = board.register(0) >> 32
        capture_pc(board, args.device, args.out/"screen.png")
    return {"board": "PRX100", "hz": hz, "seconds": seconds}


def zynq(args):
    sys.path.insert(0, str(ROOT.parent))
    from z7lite.tools.ctl import Console
    from z7lite.tools.run import Board
    sys.path.pop(0)
    board = Board(args.board)
    board.copy(IMAGE, name=IMAGE.name)
    with closing(Console(args.board)) as console:
        first = json.loads(board.start("disk", hdd=IMAGE.name, cache=not args.no_cache))
        seconds = collect(console.serial_since, args.out, args.timeout)
        time.sleep(.25)
        status = console.status()
        if (first["pid"] != status["pid"] or not status["run"] or status["ide_read"] != 4 or
                status["cache"] != int(not args.no_cache)):
            raise RuntimeError("读到的客机状态和这次启动不符")
        console.frame().save(args.out/"screen.png")
        (args.out/"status.json").write_text(json.dumps(status, indent=2)+"\n")
    mode = "HP0" if status["hp"] else "GP0" if status["cache"] else "ARM"
    return {"board": "Z7-Lite "+mode, "hz": status["hz"], "seconds": seconds}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=("prx", "z7", "replay"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--serial")
    parser.add_argument("--device", default="/dev/video0")
    parser.add_argument("--board", default=os.getenv("Z7_BOARD"))
    parser.add_argument("--no-cache", action="store_true", help="在 Z7 上关掉加速, 全部访存交给 ARM")
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()
    if args.target == "z7" and not args.board:
        parser.error("请指定 --board 或 Z7_BOARD")
    if args.no_cache and args.target != "z7":
        parser.error("--no-cache 只能给 Z7 用")
    digest = hashlib.sha256(IMAGE.read_bytes()).hexdigest()
    path = args.out/"record.json"
    if args.target == "replay":
        record = json.loads(path.read_bytes())
    else:
        args.out.mkdir(parents=True, exist_ok=True)
        record = (prx if args.target == "prx" else zynq)(args)
        record["sha256"] = digest
    result = parse((args.out/"serial.txt").read_bytes(), record["seconds"])
    if args.target == "replay":
        if record["sha256"] != digest or any(v != record[k] for k, v in result.items()):
            raise ValueError("盘镜像, 客机串口或统计结果不同")
    else:
        record.update(result)
        path.write_text(json.dumps(record, indent=2)+"\n")
    print(f'{record["board"]}  {record["hz"]} Hz  8254 {result["total"]/HZ:.3f} s  '
          f'主机 {record["seconds"]:.3f} s  五轮中位数 (ms)')
    print(json.dumps(result["median_ms"]))


if __name__ == "__main__":
    main()
