"""不用下载器也能检查初始化表, 键鼠事件和镜像校验."""

from contextlib import redirect_stdout
from datetime import datetime
from io import BytesIO, StringIO
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image

import bench
import capture
import check_os
import check_reports
import check_runs
import check_win95
import firmware
import hdmi_stream
import inputs
import ide_host
import net_load
import packed
import pcctl
import view
import wire


class HDMI(unittest.TestCase):
    def test_preview(self):
        origin = "http://127.0.0.1:8049"
        for method, path, caller, allow in (
                ("GET", "/preview?t=5", origin, True), ("GET", "/preview", origin+"0", False),
                ("GET", "/live", origin, False), ("POST", "/input", origin, False),
                ("GET", "/preview", None, False)):
            req = object.__new__(view.Viewer)
            req.command, req.path = method, path
            req.request_version = "HTTP/1.1"
            req.wfile = BytesIO()
            req.server = Mock(preview=origin)
            req.headers = {"Origin": caller}
            req.end_headers()
            data = req.wfile.getvalue()
            with self.subTest(path=path, origin=caller):
                self.assertEqual(b"Access-Control-Allow-Origin" in data, allow)
                self.assertEqual(b"same-origin" in data, not allow)

    def test_multipart(self):
        jpeg = b"\xff\xd8test\r\n\r\n\xff\xd9"
        frame = b"--ffmpeg\r\nContent-type: image/jpeg\r\nContent-length: %d\r\n\r\n" % len(jpeg)
        stream = (frame+jpeg+b"\r\n")*3
        # 头和数据都可能跨几次管道读取, 也可能一口气读出多帧.
        for width in (1, 3, 11, len(frame), len(stream)):
            buf = bytearray()
            out = []
            for i in range(0, len(stream), width):
                buf.extend(stream[i:i+width])
                out.extend(hdmi_stream.packets(buf))
            self.assertEqual(out, [jpeg]*3)
            self.assertEqual(buf, b"\r\n")
        for raw in (b"x"*1025, frame+b"x"*len(jpeg), b"Content-type: image/jpeg\r\n\r\n",
                    b"--ffmpeg\r\nContent-length: 4194304\r\n\r\n"):
            with self.assertRaises(IOError):
                list(hdmi_stream.packets(bytearray(raw)))


class Runs(unittest.TestCase):
    def test_pio(self):
        raw=("IDE 55555555 Hz sectors=16 buffer=0 words=2048 calls=3072 PL=0 bytes 0.012345 s PASS\n"
             "IDE 55555555 Hz sectors=16 buffer=1 words=2048 calls=40 PL=8080 bytes 0.011300 s PASS\n")
        a,b=raw.splitlines(True)
        check_runs.z7_pio(a+b+b+a,55555555,2)
        for bad in (a,b+a,raw*2,raw.replace("8080","8192"),raw.replace("3072","3071"),
                    raw.replace("0.011300","0.000000"),raw.replace("2048","4096"),raw.replace("PASS","FAIL")):
            with self.assertRaises(ValueError):
                check_runs.z7_pio(bad)

    def test_ddr(self):
        prx = "DDR3 回读通过, 26 个地址探针, 3 x 64 KiB\n"
        for offset, op in ((0, "写入"), (256, "校验")):
            prx += "".join(f"已{op} {n} MiB, 用时 {offset+n}.0 s\n" for n in range(16,257,16))
        check_runs.prx_memory(prx)
        for change in (prx.replace("校验 128", "校验 129"), prx.replace("384.0", "0.1"), prx[:-3]):
            with self.assertRaises(ValueError):
                check_runs.prx_memory(change)
        z7 = ("PL phase=1 [00100000,08000000) write 30.1 s\n"
              "PL phase=2 [00100000,08000000) read 33.0 s\n"
              "PS phase=2 133169152 bytes PASS 4.0 s\n"
              "PL phase=3 [00000000,00100000) write 0.3 s\n"
              "PL phase=4 [00000000,00100000) read 0.3 s\n"
              "PS phase=4 1048576 bytes PASS 0.03 s\n"
              "DDR + ao486 + ARM 128 MiB, 67.73 s PASS\n")
        check_runs.z7_memory(z7)
        for old, new in (("1048576", "1048575"), ("PASS", "FAIL"), ("67.73", "62.73"), ("00000000", "00001000")):
            with self.assertRaises(ValueError):
                check_runs.z7_memory(z7.replace(old, new))

    def test_frames(self):
        start = dict(mbps=100, phy="001cc915", present=1, calibrated=1, enabled=1, link=1, full=1,
                     tx=0, rx=0, irq_count=0, missed=0, irq=0, bad=3, overrun=0)
        end = dict(start, tx=9, rx=25, irq_count=20)
        raw = json.dumps(start)+"\n第 1 轮通过, 共 9 种帧长,\n2 串通过, 每串连续接收 8 个 1514 字节的帧,\n"
        check_runs.frames(raw+json.dumps(end), 100, 1, 2)
        for key in ("mbps", "rx", "irq_count", "bad", "missed", "overrun"):
            wrong = dict(end)
            wrong[key] += 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_runs.frames(raw+json.dumps(wrong), 100, 1, 2)


class Reports(unittest.TestCase):
    def test_design(self):
        raw = "| Design : z7_top\n| Device : 7z010-clg400\n| Design State : Routed\n"
        check_reports.identity(raw, "z7_top", "Routed")
        for state in ("Physopt postRoute", "Fully Routed"):
            check_reports.identity(raw.replace("Routed", state), "z7_top", state)
        # 同一颗芯片上布线前后有不同的报告. 拿错阶段也得拦住.
        for a, b in (("Routed", "Synthesized"), ("Routed", "Physopt postRoute"),
                     ("Routed", "Fully Routed"), ("z7_top", "prx100"), ("7z010", "7z020")):
            with self.subTest(item=a), self.assertRaises(ValueError):
                check_reports.identity(raw.replace(a, b), "z7_top", "Routed")

    def test_io(self):
        raw = ("5. checking no_input_delay (1)\n------\nusb_tx\n\n"
               "6. checking no_output_delay (2)\n------\nled[5]\neth_mdc\n\n"
               "7. checking multiple_clock (0)\n------\n")
        summary = dict(design="prx100", no_input_delay=1, no_output_delay=2, mdc_pc_raw_ns=[1, 2])
        check_reports.pins(raw, summary)
        self.assertEqual(summary["no_output_delay_ports"], ["eth_mdc", "led[5]"])
        for a, b in (("usb_tx", "eth_rxd[0]"), ("eth_mdc", "eth_mdio"), ("led[5]", "eth_mdc"),
                     ("(1)", "(2)"), ("(2)", "(1)"), ("eth_mdc", ""), ("multiple_clock", "loops")):
            with self.subTest(a=a, b=b), self.assertRaises(ValueError):
                check_reports.pins(raw.replace(a, b), summary.copy())
        del summary["mdc_pc_raw_ns"]
        with self.assertRaises(ValueError):
            check_reports.pins(raw, summary)


class Bench(unittest.TestCase):
    def test_samples(self):
        rows = b"".join(b"RUN %d  " % n + (b"%10d" % (n*40000))*5 + b"\r\n"
                        for n in range(1, 6))
        data = b"AO486 BENCH 1 " + bench.GO + rows + b"\r\nTOTAL     3001000\r\n\r\n" + bench.PASS
        seconds = 3001000/bench.HZ
        result = bench.parse(data, seconds)
        self.assertEqual(result["median_ms"]["alu"], round(120000000/bench.HZ, 3))
        for old, new in ((b"RUN 2", b"RUN 4"), (b"40000", b"4000"), (b" 40000", b" -1000"),
                         (b"3001000", b"2999999"), (b"PASS", b"FAIL"), (bench.GO, b"")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                bench.parse(data.replace(old, new), seconds)
        for bad in (.25, 3, float("nan")):
            with self.assertRaises(ValueError):
                bench.parse(data, bad)


class Dummy:
    def __init__(self):
        self.control = 0
        self.mem = {}
        self.init = []

    def status(self):
        return 15

    def register(self, addr, val=None):
        if addr == 0:
            if val is not None:
                self.control = val
            return (31250000 << 32) | self.control
        if addr == 5:
            if val:
                self.lines = val
                self.mem = {addr: data for addr, data in self.mem.items() if addr >= 16 * val}
            return 0
        if addr == 3 and val == 1:
            self.acked = True
            return
        if addr == 11:
            return getattr(self, "phy", 0)
        raise AssertionError(addr)

    def registers(self, pairs):
        self.init = list(pairs)
        self.register(*self.init[-1])

    def write(self, addr, data):
        self.mem[addr] = data

    def read(self, addr, length):
        return self.mem.get(addr, bytes(length))


class NetLoad(unittest.TestCase):
    def setUp(self):
        self.dev = Mock()
        self.dev.register.side_effect = self.register
        self.sock = Mock()
        self.sock.send.side_effect = self.send
        self.host = bytes.fromhex("abcd12345678")
        self.data = bytes(i%251 for i in range(11*1024))
        self.ptr, self.limit = 0, 0
        self.drop = True
        self.readback = False
        self.aborted = False
        self.ignored = 0
        self.fault = 0

    def register(self, idx, val=None):
        self.assertEqual(idx, 16)
        if val == 0:
            self.aborted = True
            self.ptr = self.limit
            return
        if val is not None:
            self.assertEqual(val >> 80, int.from_bytes(self.host,"little"))
            self.token = val>>48 & 0xffffffff
            self.assertNotEqual(self.token, 0)
            self.ptr, self.limit = val & 0xffffff, val>>24 & 0x7fffff
            self.readback = val>>47 & 1
            self.assertEqual((self.ptr,self.limit),(8,19))
            return
        return (net_load.MAGIC<<88 | self.fault<<80 | self.readback<<73 | (self.ptr<self.limit)<<72 |
                self.ignored<<48 | self.limit<<24 | self.ptr)

    def send(self, packet):
        self.assertEqual(len(packet), 1056)
        self.assertEqual(packet[:16], bytes.fromhex("024860010042")+self.host+b"\x88\xb5AO")
        token, index = struct.unpack_from("<II", packet, 16)
        self.assertEqual(token, self.token)
        self.assertEqual(packet[24:32], b"P4KLOAD1")
        self.assertEqual(packet[32:], self.data[(index-8)*1024:(index-7)*1024])
        self.assertLess(index, self.ptr+6)
        if self.drop and index == 12:
            self.drop = False
        elif self.ptr == index:
            self.ptr += 1
        else:
            self.ignored += 1
        return len(packet)

    def test_hello(self):
        driver = Mock()
        sent = []
        driver.send.side_effect = sent.append
        def receive(n):
            if len(sent)==1:
                raise TimeoutError()
            return sent[0]
        self.sock.recv.side_effect = receive
        self.assertEqual(net_load.handshake(driver,self.sock,self.host),1)
        self.assertEqual(sent[0],sent[1])
        self.sock.recv.side_effect = [b"old", TimeoutError()]+[TimeoutError()]*15
        with self.assertRaises(TimeoutError):
            net_load.handshake(driver,self.sock,self.host)
        self.assertEqual(len(sent),18)
        self.assertNotEqual(sent[0],sent[-1])

    def test_retry(self):
        result = net_load.transfer(self.dev, self.sock, self.host, self.data, 8192, True)
        self.assertEqual(self.ptr, 19)
        self.assertTrue(self.readback)
        self.assertFalse(self.aborted)
        self.assertEqual(result["retries"], 1)
        self.assertEqual(result["extra"], self.ignored+1)
        self.assertEqual(result["packets"], 11+result["extra"])

    def test_cancel(self):
        self.sock.send.side_effect = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            net_load.transfer(self.dev, self.sock, self.host, self.data, 8192, False)
        self.assertFalse(self.readback)
        self.assertTrue(self.aborted)

    def test_invalid(self):
        for offset in (-1024,1,firmware.FD_BASE-1024):
            with self.assertRaises(ValueError):
                net_load.transfer(self.dev, self.sock, self.host, self.data, offset, False)
        self.dev.register.assert_not_called()
        self.fault = 2
        with self.assertRaisesRegex(IOError, "回读"):
            net_load.transfer(self.dev, self.sock, self.host, self.data, 8192, True)
        self.sock.send.assert_not_called()


class PackedBoard(Dummy):
    def __init__(self):
        super().__init__()
        self.tag = 0
        self.params = 0
        self.phy = 0x4e45 << 112

    def register(self, addr, val=None):
        if addr == 14:
            if val is not None:
                assert self.control & 35 == 33
                self.params = val
            return self.tag | self.params
        if addr in (3, 15):
            return 0
        if addr == 0 and val == 0:
            self.params = 0
        return super().register(addr, val)

    def registers(self, pairs):
        self.init = list(pairs)
        for addr, val in self.init:
            if addr < 256:
                self.register(addr, val)

    def read(self, addr, length):
        for pos, data in self.mem.items():
            if pos <= addr and addr+length <= pos+len(data):
                return data[addr-pos:addr-pos+length]
        raise AssertionError(addr)


class HostTest(unittest.TestCase):
    def test_wire_send(self):
        sock = Mock()
        data = bytes(61)
        for result in (0, 60, BlockingIOError()):
            sock.send.side_effect = [result, 61]
            with self.subTest(result=result), self.assertRaises(OSError):
                wire.transmit(sock, data)
            sock.send.assert_called_once_with(data)
            sock.reset_mock()
        sock.send.side_effect = [len(data)]
        wire.transmit(sock, data)
        sock.send.assert_called_once_with(data)

    def test_wire_probe(self):
        board = Mock()
        board.register.return_value = 0
        with self.assertRaises(RuntimeError):
            wire.speed(board, '100')
        board.register.assert_called_once_with(14)
        # 即使链路已连通, 也等速率变了并连续稳定后才返回.
        tag = 0x4d44494f << 16
        board.register.side_effect = [tag, 0, 0, tag|2]
        old = dict(phy='001cc915', status='ad02', mbps=1000, link=1, full=1, calibrated=1)
        new = dict(old, mbps=100, status='6cc2')
        now = 0
        def wait(dt):
            nonlocal now
            now += dt
        with patch.object(wire,'info',lambda b: old if now<1.5 else new), \
             patch.object(wire.time,'sleep',wait), patch.object(wire.time,'monotonic',lambda:now):
            wire.speed(board, '100')
        self.assertGreaterEqual(now, 2)
        # 半字节按到达顺序输出, 包含拼接位和错误位.
        board.register.side_effect = [tag, 3<<112 | 5<<96 | 5<<24 | 37<<18 | 5<<12 | 37<<6 | 61]
        with redirect_stdout(StringIO()) as log:
            wire.sample(board)
        self.assertIn('5555d, 拼接 01011, 错误 00001',log.getvalue())

    def test_cmos(self):
        now = datetime(2026, 12, 21, 23, 28, 51)
        table = firmware.cmos((1024, 16, 63), 128, False, now)
        self.assertEqual(table[:6:2], bytes.fromhex("51 28 23"))
        self.assertEqual(sum(table[16:46]), struct.unpack_from(">H", table, 46)[0])
        self.assertEqual(struct.unpack_from("<H", table, 52)[0], 112 * 16)
        self.assertEqual(table[0x2d], 0)

    def test_capacity(self):
        with self.assertRaises(ValueError):
            list(firmware.setup(31250000, 32, (1024, 16, 63)))
        table = list(firmware.setup(31250000, 32, (1024, 16, 63), False, True))
        self.assertEqual(table[-1], (0, 0x2007))
        self.assertEqual(dict(table)[0x305], 1032192)
        self.assertEqual(dict(table)[0x306], 0)

    def test_boot(self):
        dev = Dummy()
        pcctl.boot(dev, verify=True)
        self.assertEqual(dev.control, 0x2003)
        self.assertEqual(dev.mem[0xf0000], firmware.BIOS.read_bytes())
        self.assertEqual(dev.mem[firmware.FD_BASE][510:512], b"\x55\xaa")
        self.assertEqual(len([v for a, v in dev.init if a == 0x300]), 128)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "ide.img"
            path.write_bytes(bytes(65536) + bytes([78]) * 512)
            pcctl.boot(dev, floppy=None, hdd=path, verify=True)
            self.assertEqual(dev.lines, (32 * 1048576 + 516096) // 16)
            self.assertEqual(dev.mem[(32 << 20) + 65536], bytes([78]) * 512)

    def test_packed_boot(self):
        dev = PackedBoard()
        dev.control = 0x2003
        with tempfile.TemporaryDirectory() as d:
            src = Path(d)/"a.img"
            dest = Path(d)/"a.p4k"
            src.write_bytes(b"K"*8192)
            packed.create(src, dest, chs=(2081, 16, 63))
            volume = packed.Volume(dest)
            with self.assertRaisesRegex(RuntimeError, "program-packed"):
                pcctl.boot(dev, floppy=None, volume=volume)
            dev.tag = packed.IDENT<<88
            for options in (dict(hdd=src), dict(remote=True), dict(chs=[1,1,1]), dict(ram=33)):
                with self.assertRaises(ValueError):
                    pcctl.boot(dev, volume=volume, **options)
            self.assertEqual(dev.control, 0x2003)
            self.assertEqual(dev.mem, {})
            pcctl.boot(dev, floppy=None, volume=volume, verify=True, ethernet=True)
            self.assertEqual(dev.control, 0x2033)
            self.assertEqual(dev.lines, volume.base >> 4)
            self.assertEqual(dev.init[:3], [(0, 0), (0, 0x2031), (14, volume.config())])
            self.assertEqual(dict(dev.init)[0x306], 0)
            self.assertEqual(dev.read(volume.base, 4096), volume.header)
            self.assertNotIn(firmware.FD_BASE, dev.mem)

    def test_ethernet(self):
        dev = Dummy()
        dev.control = 0x2003
        with self.assertRaisesRegex(RuntimeError, "program-wire"):
            pcctl.boot(dev, ethernet=True)
        self.assertEqual(dev.control, 0x2003)
        self.assertEqual(dev.mem, {})
        dev.phy = 0x4e45 << 112
        pcctl.boot(dev, ethernet=True, verify=True)
        self.assertEqual(dev.control, 0x2013)
        table = list(firmware.setup(31250000, 64, remote=True, ethernet=True))
        self.assertEqual(table[-1], (0, 0x4017))

    def test_remote(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "ide.img"
            path.write_bytes(bytes([27]) * 1024)
            dev = Dummy()
            for mode in ("rb", "r+b"):
                with path.open(mode) as file:
                    disk = ide_host.Drive(file, 1024)
                    dev.mem[firmware.MAILBOX] = bytes([99]) * 512
                    disk.transfer(dev, (1 << 32) | (1 << 8) | 0x61)
                    disk.transfer(dev, (3 << 8) | 0x21)
                    self.assertEqual(dev.mem[firmware.MAILBOX],
                                     bytes([27]) * 512 + bytes([99]) * 512 + bytes(512))
                    self.assertTrue(dev.acked)
                    self.assertEqual(path.read_bytes()[512], 27 if mode == "rb" else 99)
                    with self.assertRaises(IOError):
                        disk.transfer(dev, (1023 << 32) | (2 << 8) | 0x21)

    def test_fat_check(self):
        dev = Dummy()
        base = 64 << 20
        # DOS 常用第 2 簇, Linux 还可能从第 3 簇开始找空位.
        for cluster in (2, 3):
            root = bytearray(512)
            root[32:43] = b"TEST    TXT"
            struct.pack_into("<HI", root, 32 + 26, cluster, 4)
            dev.write(base + 128*512, root)
            dev.write(base + (160 + 2*(cluster-2))*512, b"data" + bytes(508))
            fat = bytearray(512)
            struct.pack_into("<H", fat, 2*cluster, 0xffff)
            dev.write(base + 64*512, fat)
            dev.write(base + 96*512, bytes(512))
            self.assertFalse(check_os.file_matches(dev, 64, b"TEST    TXT", b"data"))
            dev.write(base + 96*512, fat)
            self.assertTrue(check_os.file_matches(dev, 64, b"TEST    TXT", b"data"))
            self.assertFalse(check_os.file_matches(dev, 64, b"TEST    TXT", b"dato"))

    def test_windows(self):
        report = (b"Windows 4.00   build 1111\r\nCPUID   GeniuneAO486     RAM   32272 KiB\r\n\r\n"
                  b"1 MiB memory pattern    PASS   (1554 ms)\r\n64 KiB file round trip     PASS\r\n"
                  b"\r\nResult   PASS\r\n")
        data = bytearray()
        value = 0
        for i in range(16384):
            data.extend(struct.pack("<I", value ^ (i//2) ^ 0x486a555a))
            value = (value + 0x9e3779b9) % (1 << 32)
        check_win95.verify(report, data)
        start = b"PRXTEST BEGIN\r\n" + report
        self.assertIsNone(check_win95.debug_report(start + b"PRXTEST P"))
        self.assertEqual(check_win95.debug_report(start + b"PRXTEST PASS\r\n"), report)
        with self.assertRaises(ValueError):
            check_win95.debug_report(start + b"PRXTEST FAIL\r\n")
        with self.assertRaises(ValueError):
            check_win95.verify(report.replace(b"PASS", b"FAIL"), data)
        with self.assertRaises(ValueError):
            check_win95.verify(report.replace(b"PASS", b"FAIL", 1), data)
        with self.assertRaises(ValueError):
            check_win95.verify(report.replace(b"1554 ms", b"0 ms"), data)
        with self.assertRaises(ValueError):
            check_win95.verify(report, data[:-1])
        data[-1] ^= 1
        with self.assertRaises(ValueError):
            check_win95.verify(report, data)

    def test_input(self):
        self.assertEqual(list(inputs.key_events(["win", "r"])),
                         [[0xe0, 0x1f], [0x2d], [0xf0, 0x2d], [0xe0, 0xf0, 0x1f]])
        self.assertEqual(bytes(inputs.keycodes(["ctrl", "alt", "del"])),
                         bytes.fromhex("14 11 e0 71 e0 f0 71 f0 11 f0 14"))
        for chord in inputs.text_keys("".join(chr(c) for c in range(32, 127))):
            self.assertTrue(list(inputs.keycodes(chord)))
        self.assertEqual(list(inputs.mouse_packets(-1, 130, 1)), [[57, 255, 129], [41, 0, 253]])

    def test_console(self):
        dev = Mock()
        # 第一段超过一批, 第二段是读取过程中刚到的字节. 最后一次只报告历史溢出.
        dev.register.side_effect = [(100 << 9) | 0x100, (1 << 9) | 0x164, 1 << 24]
        dev.batch.side_effect = [[bytes([i, 1]) for i in range(1, 97)],
                                 [bytes([i, 1]) for i in range(97, 100)]]
        self.assertEqual(pcctl.read_console(dev), (bytes(range(101)), True))
        self.assertEqual([len(args[0][0]) for args in dev.batch.call_args_list], [96, 3])

    def test_viewer(self):
        dev = Mock()
        dev.register.return_value = 4
        data = []
        dev.registers.side_effect = lambda pairs: data.extend(v for _, v in pairs)
        controls = view.Controls(dev)
        controls.event("down", "rctrl")
        controls.event("down", "a")
        controls.event("mouse", 3, -6, 1)
        controls.event("reset")
        controls.event("up", "a")
        self.assertEqual(data, [0xe0, 0x14, 0x1c, 0x109, 0x103, 0x106,
                                0xf0, 0x1c, 0xe0, 0xf0, 0x14, 0x108, 0x100, 0x100])

    @patch("capture.time.sleep")
    @patch("capture.subprocess.run")
    def test_busy_uvc(self, run, wait):
        busy = Mock(returncode=240, stderr=b"Device or resource busy")
        run.side_effect = [busy, Mock(returncode=0)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"shot.png"
            Image.new("RGB", (4, 3)).save(path)
            self.assertEqual(capture.capture("/dev/video0", path, 15).size, (4, 3))
        wait.assert_called_once_with(.3)
        run.side_effect = [busy]*6
        with self.assertRaisesRegex(IOError, "busy"):
            capture.capture("/dev/video0", path, 15)
        run.side_effect = [Mock(returncode=1, stderr=b"no device")]
        with self.assertRaisesRegex(IOError, "no device"):
            capture.capture("/dev/video0", path, 15)

    @patch("capture.capture")
    def test_hdmi(self, grab):
        dev = Mock()
        new_frame = (1 << 32) | (1 << 96)
        screen = Image.new("RGB", (1280, 720), "black")
        grab.return_value = screen
        dev.register.side_effect = [0, new_frame]
        with self.assertRaises(ValueError):
            capture.capture_pc(dev, None, None)
        screen.paste("white", (300, 40, 330, 80))
        for bad in (1 << 32, 1 << 96, new_frame | 1 << 64, new_frame | 1 << 80, new_frame | 1 << 112):
            dev.register.side_effect = [0, bad]
            with self.assertRaises(IOError):
                capture.capture_pc(dev, None, None)
        dev.register.side_effect = [0, new_frame]
        self.assertIs(capture.capture_pc(dev, None, None), screen)


if __name__ == "__main__":
    unittest.main()
