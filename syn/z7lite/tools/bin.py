#!/usr/bin/env python3
"""把 Vivado 原始 bin 换成 Zynq Linux FPGA Manager 的字节序."""
import array
import pathlib
import sys

source, target = map(pathlib.Path, sys.argv[1:])
data = array.array("I", source.read_bytes())
if data.itemsize != 4 or bytes.fromhex("aa995566") not in data.tobytes()[:1024]:
    sys.exit("没找到同步字, 请传 write_bitstream -bin_file 生成的原始 bin")
data.byteswap()
target.write_bytes(data.tobytes())
