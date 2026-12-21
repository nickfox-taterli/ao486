"""喂给离线检查器一组已知值, 再故意改坏不同的字段."""
from copy import deepcopy
from contextlib import redirect_stdout
from io import StringIO
import struct
import unittest

import check_pair
from pair_trace import Direction


class PairTest(unittest.TestCase):
    def setUp(self):
        prx = dict(present=1, enabled=1, link=1, calibrated=1, phy="001cc915", mac="02:48:60:01:00:01",
                   rx=65531, tx=65533, irq_count=65535, bad=0, overrun=0, missed=0)
        ps = dict(pid=17, run=1, nic=1, rx=0, tx=0, drops=0, exchanges=0)
        self.data = dict(before=dict(prx=prx, ps=ps),
                         after=dict(prx=dict(prx, rx=128, tx=124, irq_count=180),
                                    ps=dict(ps, rx=97, tx=105, exchanges=3072)),
                         inputs=[0, 0xffffffff, 0x12345678], probes=[], block_seconds=1.25)
        for index, seed in enumerate(self.data["inputs"]):
            v = seed
            for i in range(1024):
                x = v ^ i*1777
                v = (x*128 + (x//33554432) + 0x01048610) % 2**32
            row = dict(system="Linux", machine="i486", vendor="GeniuneAO486", ram_kib=32272,
                       answer=f"{v:08x}", seed=f"{seed:08x}", request=index+2, errors=0)
            row["peer"] = dict(row, system="Windows 95", request=index+10, count=1024, ok=True)
            self.data["probes"].append(row)
        self.payload = bytearray()
        for i in range(16384):
            x = (i*0x9e3779b9 % 2**32) ^ (i>>1) ^ 0x12345678
            y = (x*2048 + x//2097152) ^ (i*0x04860100 + 0x7010)
            self.payload += struct.pack("<I", y % 2**32)

    def test_record(self):
        with redirect_stdout(StringIO()):
            check_pair.verify(self.data, self.payload, "Windows 95")
        for key, field in (("ps","exchanges"), ("ps","pid"), ("ps","drops"),
                           ("prx","missed"), ("prx","bad"), ("prx","overrun")):
            record = deepcopy(self.data)
            record["after"][key][field] += 1
            with self.assertRaises(ValueError):
                check_pair.verify(record, self.payload)
        for target in (self.data["probes"][1], self.data["probes"][2]["peer"]):
            old = target["answer"]
            target["answer"] = "00000000"
            with self.assertRaises(ValueError):
                check_pair.verify(self.data, self.payload)
            target["answer"] = old
        with self.assertRaises(ValueError):
            check_pair.verify(self.data, self.payload, "Linux")
        with self.assertRaises(ValueError):
            check_pair.verify(self.data, self.payload, "Windows 95", "Windows 95")
        self.payload[-1] ^= 1
        with self.assertRaisesRegex(ValueError, "16383"):
            check_pair.verify(self.data, self.payload)

    def test_stream(self):
        # 让序号在中间绕回零, 第二段先到. 重传必须和已收到的字节一致.
        d = Direction()
        d.add(0xfffffffc, True, b"")
        d.add(1, False, b"efg")
        with self.assertRaises(ValueError):
            d.read()
        d.add(0xfffffffd, False, b"abcd")
        d.add(0xffffffff, False, b"cdef")
        self.assertEqual(d.read(), b"abcdefg")
        d.add(1, False, b"EFG")
        with self.assertRaises(ValueError):
            d.read()


if __name__=="__main__":
    unittest.main()
