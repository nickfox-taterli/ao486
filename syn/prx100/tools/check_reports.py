"""从 Vivado 2024.2 的布线报告复核两块板的时序, 连通性, 资源和跨时钟结果."""
import argparse
import json
from pathlib import Path
import re


def field(text, pattern):
    match = re.search(pattern, text, re.M)
    if not match:
        raise ValueError("报告里缺少 "+pattern)
    return match[1]


def stage(text):
    # 布线后再挪过寄存器, Vivado 会换个名字. 几份报告仍要出自同一阶段.
    return field(text, r"^\| Design State\s*:\s*(.+?) *$")


def identity(text, design, state):
    if (field(text, r"^\| Design\s*:\s*(\S+)") != design or
            stage(text) != state):
        raise ValueError(f"需要 {design} 在 {state} 阶段的报告")
    part, device = (("xc7z010clg400-2", "7z010-clg400") if design == "z7_top"
                    else ("xc7a100tfgg676-2", "7a100t-fgg676"))
    if field(text, r"^\| Device\s*:\s*(\S+)") not in (part, device):
        raise ValueError("报告中的芯片与目标板不符")


def pins(text, report):
    # 逐个对上名字. 如果漏了一条网卡约束, 就算引脚总数没变也要报错.
    offsets = []
    for idx, name in enumerate(("no_input_delay", "no_output_delay", "multiple_clock"), 5):
        matches = list(re.finditer(rf"^{idx}\. checking {name} \((\d+)\)\n-+", text, re.M))
        if len(matches) != 1:
            raise ValueError("需要 check_timing -verbose 列出的 "+name)
        offsets.append(matches[0].end())
        if int(matches[0][1]) != report.get(name, 0):
            raise ValueError(f"{name} 的计数和时序汇总对不上")
    allowed_in, allowed_out = set(), set()
    if report["design"] == "prx100":
        # HDMI 配置线是开漏 I2C. CH9350 发来的是异步字节流.
        allowed_in.update(("hdmi_scl", "hdmi_sda", "usb_tx"))
        allowed_out.update(("hdmi_scl", "hdmi_sda", "hdmi_clk", "ddr3_reset_n", "usb_rst"))
        allowed_out.update(f"led[{i}]" for i in range(8))
    if "mdc_pc_raw_ns" in report:
        allowed_out.update(("eth_txc", "eth_mdc"))
    for i, (name, allowed) in enumerate((("no_input_delay", allowed_in), ("no_output_delay", allowed_out))):
        rows = text[offsets[i]:offsets[i+1]]
        names = re.findall(r"^([a-zA-Z_][\w\[\]]*) *$", rows, re.M)
        missing = sorted(set(names)-allowed)
        if missing or len(set(names)) != report[name] or len(names) != report[name]:
            raise ValueError(f"{name} 的引脚清单有问题, 额外引脚 {missing}")
        report[name+"_ports"] = sorted(names)


def timing(text):
    if "All user specified timing constraints are met." not in text:
        raise ValueError("布线时序没有通过")
    design = field(text, r"^\| Design\s*:\s*(\S+)")
    state = stage(text)
    if state not in ("Routed", "Physopt postRoute"):
        raise ValueError("需要布线或布线后优化完成时的报告")
    identity(text, design, state)
    clock = {"prx100": "pc_raw", "prx_wire_probe": "pc_raw", "z7_top": "raw"}[design]
    period = float(field(text, rf"^ *{clock} +\{{[^}}]+\}} +([\d.]+)"))
    summary = field(text, r"^ *WNS\(ns\).*TPWS Total Endpoints *\n[ -]+\n([^\n]+)")
    values = summary.split()
    if len(values) != 12:
        raise ValueError("时序汇总的列数不对")
    report = {"design": design, "stage": state, "period_ns": period}
    for offset, name in enumerate(("setup", "hold", "pulse")):
        slack, total, fails, count = values[offset*4:offset*4+4]
        if not (float(slack) >= 0 and float(total) == 0 and int(fails) == 0 and int(count) > 0):
            raise ValueError(name+" 时序没过或没有检查到路径")
        report[name+"_ns"] = float(slack)
    for item in ("no_clock", "constant_clock", "pulse_width_clock", "unconstrained_internal_endpoints",
                 "no_input_delay", "no_output_delay", "multiple_clock", "generated_clocks", "loops",
                 "partial_input_delay", "partial_output_delay", "latch_loops"):
        count = int(field(text, rf"^\d+\. checking {item} \((\d+)\)"))
        if item in ("no_input_delay", "no_output_delay"):
            report[item] = count
        elif count:
            raise ValueError(f"{item} 有 {count} 项")
    if design == "prx_wire_probe" or re.search(r"^ *rgmii_rx +\{", text, re.M):
        if float(field(text, r"^ *mdc +\{[^}]+\} +([\d.]+)")) != period*32:
            raise ValueError("MDC 不是 32 分频")
        # 只检查最大延时也会有一条看起来正常的汇总, 要看到两个方向的保持路径.
        for source, dest in (("mdc", "pc_raw"), ("pc_raw", "mdc")):
            row = field(text, rf"^ *{source} +{dest} +([^\n]+)").split()
            if len(row) != 8 or int(row[3]) <= 0 or row[3] != row[7]:
                raise ValueError(f"{source} 到 {dest} 的建立和保持检查未覆盖相同数量的端点")
            report[source+"_"+dest+"_ns"] = [float(row[0]), float(row[4])]
    return report


def check(path, divider=None):
    report = timing((path/"timing.rpt").read_text())
    if divider is not None and report["period_ns"] != divider:
        raise ValueError(f"时钟周期和分频数 {divider} 不符")
    area = (path/("total.rpt" if report["design"] == "z7_top" else "area.rpt")).read_text()
    detail = (path/"check-timing.rpt").read_text()
    identity(detail, report["design"], report["stage"])
    pins(detail, report)
    identity(area, report["design"], report["stage"])
    for name, row in (("lut", "Slice LUTs"), ("slices", "Slice"), ("bram", "Block RAM Tile")):
        report[name] = float(field(area, rf"^\| {row} +\| +([\d.]+) "))
    route = (path/"route.rpt").read_text()
    counts = [int(field(route, rf"# of {desc}\.+ : +(\d+) :")) for desc in (
        "routable nets", "fully routed nets", "nets with routing errors")]
    if not counts[0] or counts[0] != counts[1] or counts[2]:
        raise ValueError(f"布线有遗漏或报错 {counts}")
    report["nets"] = counts[0]
    drc = (path/"drc.rpt").read_text()
    identity(drc, report["design"], "Fully Routed")
    report["drc_warnings"] = int(field(drc, r"Checks found: (\d+)"))
    warnings = re.findall(r"^\| [\w-]+ +\| Warning +\| [^|]+\| +(\d+) +\|", drc, re.M)
    if sum(map(int, warnings)) != report["drc_warnings"] or re.search(r"\| (?:Critical|Error)", drc):
        raise ValueError("DRC 有严重问题, 或统计不完整")
    # 这里看汇总表. CDC-6 和 CDC-15 仍需结合格雷码指针和握手逐项看.
    cdc = (path/"cdc.rpt").read_text()
    identity(cdc, report["design"], report["stage"])
    if "CDC Report" not in cdc or "Critical" in cdc or "Error" in cdc:
        raise ValueError("CDC 报告缺失或有严重问题")
    counts = re.findall(r"^(CDC-\d+) +(?:Warning|Info) +(\d+) ", cdc, re.M)
    if not counts and "All paths are Safely Timed." not in cdc:
        raise ValueError("没有找到 CDC 汇总表")
    report["cdc"] = {key: int(n) for key, n in counts}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs="+", type=Path)
    parser.add_argument("--divider", type=int, help="另查 PC 的时钟周期, 单位 ns")
    args = parser.parse_args()
    for folder in args.reports:
        print(folder, json.dumps(check(folder, args.divider)))
