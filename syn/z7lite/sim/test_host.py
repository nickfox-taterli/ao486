"""不接板也能检查控制台, 磁盘和网络验收工具."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import socket
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
import zlib

import check_net
import check_win95
from ctl import CODES, Console, event, chord
from run import Board


def block(seed):
    return b''.join(struct.pack('<I', (i * 2654435769 ^ (i//2) ^ seed) & 0xffffffff)
                    for i in range(16384))


class Reports(unittest.TestCase):
    def test_win95(self):
        report = b'''Windows 4.00   build 1111
CPUID   GeniuneAO486     RAM   32272 KiB
1 MiB memory pattern    PASS   (3049 ms)
64 KiB file round trip     PASS
ARM clock   3047 ms    1024 PL-PS I/O tests   PASS
Result   PASS'''
        data = block(0x7a37b1a5)
        check_win95.verify(report,data)
        with self.assertRaises(ValueError):
            check_win95.verify(report.replace(b'ARM clock   3047',b'ARM clock   0'),data)
        with self.assertRaises(ValueError):
            check_win95.verify(report,data[:-4]+bytes(4))

    def test_network(self):
        before = dict(pid=1,run=1,nic=1,exchanges=50,rx=200,tx=180,drops=0)
        after = dict(before,exchanges=2098,rx=313,tx=288)
        zero = dict(machine='i486',vendor='GeniuneAO486',system='Linux',ok=True,
                    count=1024,seed='00000000',answer='a67718b9')
        ones = dict(zero,seed='ffffffff',answer='155512b9')
        data = block(0xffffffff)
        obj = dict(before=before,after=after,probes=[zero,ones],block_seconds=.3)
        with redirect_stdout(io.StringIO()):
            check_net.verify(obj,data,'Linux')
        # 即使报告写着通过, 也要揪出掉包, 中途重启, 错一个字节或少算一次的情况.
        for bad in (dict(after,drops=1),dict(after,pid=2),dict(after,exchanges=2097),dict(after,tx=180)):
            with self.subTest(after=bad), self.assertRaises(ValueError):
                check_net.verify(dict(obj,after=bad),data)
        with self.assertRaises(ValueError):
            check_net.verify(obj,data,'Windows 95')
        with self.assertRaises(ValueError):
            check_net.verify(obj,data[:-1]+bytes([data[-1]^1]))
        with self.assertRaises(ValueError):
            check_net.verify(dict(obj,probes=[zero,dict(ones,answer='155512b8')]),data)

    def test_partition(self):
        with TemporaryDirectory() as root:
            disk = Path(root)/'disk'
            mbr = bytearray(512)
            mbr[510:] = b'\x55\xaa'
            mbr[450] = 12
            mbr[454] = 63
            disk.write_bytes(mbr+bytes(63*512))
            self.assertEqual(check_win95.partition(disk),63)
            with self.assertRaises(ValueError):
                check_win95.partition(disk,64)
            mbr[450] = 0
            disk.write_bytes(mbr+bytes(63*512))
            with self.assertRaises(ValueError):
                check_win95.partition(disk)


class Control(unittest.TestCase):
    def test_local(self):
        # 本机用同一份管道脚本, 套接字另一边直接收到发给 ARM 的原始字节.
        with TemporaryDirectory() as root, socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as sock:
            sock.bind(str(Path(root)/'input'))
            sock.settimeout(3)
            (Path(root)/'vga').write_bytes(b'memory')
            c = Console('local',root)
            self.addCleanup(c.close)
            self.assertEqual(zlib.decompress(c.ask(b'changed')),b'memory')
            self.assertEqual(c.ask(b'changed'),b'')
            with self.assertRaises(OSError):
                c.status()
            (Path(root)/'status').write_bytes(b'{"run":1}')
            self.assertEqual(c.status(),{'run':1})
            com = Path(root)/'com1'
            com.write_bytes(b'first\n')
            cursor = int(c.ask(b'cursor'))
            with com.open('ab') as out:
                out.write(b'second\n')
            self.assertEqual(c.serial_since(cursor),b'second\n')
            c.write('A\n')
            self.assertEqual(sock.recv(256),b'K'+chord(['shift','a'])+chord(['\n']))
            c.mouse(-200,140,1)
            self.assertEqual(sock.recv(256),bytes((77,129,127,1)))
            self.assertEqual(sock.recv(256),bytes((77,183,13,1)))
            with self.assertRaises(ValueError):
                c.mouse(0,0,8)

    def test_codes(self):
        self.assertEqual(event('up',True),bytes((72,117,3)))
        for key in CODES:
            self.assertEqual(len(event(key)),3)

    def test_preflight(self):
        b = Board('unused')
        b.run = Mock(return_value='{"hp":1}')
        b.stop = Mock()
        for mode,args in [('disk',{}),('disk',{'port':65536}),('dos',{'ram':129})]:
            with self.subTest(mode=mode,args=args), self.assertRaises(SystemExit):
                b.start(mode,**args)
        b.stop.assert_not_called()


if __name__=='__main__':
    unittest.main(verbosity=2)
