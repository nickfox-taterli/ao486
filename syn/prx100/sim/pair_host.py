"""喂给离线检查器一组已知值, 再故意改坏不同的字段."""
from copy import deepcopy
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import asyncio
import struct
import unittest
from unittest.mock import patch

import check_pair
import relay
from pair_trace import Direction, batches, connections


class RelayTest(unittest.IsolatedAsyncioTestCase):
    async def test_delayed_first_packet(self):
        # 让 486 的替身数接入次数. 转发端收到实际数据之前, 后面的客机应当完全空闲.
        calls = []
        arrived = asyncio.Event()

        async def echo(reader, writer):
            calls.append(True)
            arrived.set()
            try:
                while chunk := await reader.read(1024):
                    writer.write(chunk)
                    await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        async with await asyncio.start_server(echo, "127.0.0.1", 0) as back, \
                await asyncio.start_server(relay.relay, "127.0.0.1", 0) as front:
            with patch.object(relay, "PEER", "127.0.0.1"), \
                    patch.object(relay, "PORT", back.sockets[0].getsockname()[1]):
                addr = front.sockets[0].getsockname()
                before, empty = await asyncio.open_connection(*addr)
                empty.write_eof()
                self.assertEqual(await asyncio.wait_for(before.read(), 1), b"")
                empty.close()
                await empty.wait_closed()
                reader, req = await asyncio.open_connection(*addr)
                with self.assertRaises(asyncio.TimeoutError):
                    await asyncio.wait_for(arrived.wait(), .05)
                req.write(b"G")
                self.assertEqual(await asyncio.wait_for(reader.readexactly(1), 1), b"G")
                data = bytes(range(256))*256
                req.write(data)
                req.write_eof()
                self.assertEqual(await asyncio.wait_for(reader.read(), 2), data)
                req.close()
                await req.wait_closed()
                self.assertEqual(len(calls), 1)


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

    def test_memory(self):
        start = dict(ram=128, hz=40000000)
        rows = [dict(ram_kib=130572)]*3
        with redirect_stdout(StringIO()):
            check_pair.verify_memory("Z7", start, start, "Windows 95", rows)
            check_pair.verify_memory("Z7", start, start, "Linux", [dict(ram_kib=125172)])
        for end, values in ((dict(start, ram=32), rows), (dict(start, hz=37037037), rows),
                            (start, rows+[dict(ram_kib=130575)]),
                            (start, [dict(ram_kib=125172)]), (start, [dict(ram_kib=131073)])):
            with self.assertRaises(ValueError):
                check_pair.verify_memory("Z7", start, end, "Windows 95", values)

    def test_bridge(self):
        for stage in ("before", "after"):
            ps = self.data[stage]["ps"]
            ps.update(gp0=True, hz=55555556, http=1, full=0,
                      probe=dict(hp=True, run=0, ports=1, hz=55555556, http=1, exchanges=ps["exchanges"]))
        with self.assertRaises(ValueError):
            check_pair.verify(self.data, self.payload)
        for row in self.data["probes"]:
            row["peer"]["vendor"] = "GenuineIntel"
        with redirect_stdout(StringIO()):
            check_pair.verify(self.data, self.payload)
        for key, value in (("run", 1), ("ports", 0), ("exchanges", 0), ("hz", 50000000),
                           ("http", 0), ("hp", False)):
            data = deepcopy(self.data)
            data["after"]["ps"]["probe"][key] = value
            with self.assertRaises(ValueError):
                check_pair.verify(data, self.payload)
        for key, value in (("full", 1), ("gp0", False), ("http", 0)):
            data = deepcopy(self.data)
            data["after"]["ps"][key] = value
            with self.assertRaises(ValueError):
                check_pair.verify(data, self.payload)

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

    def test_packed(self):
        for key in ("before", "after"):
            self.data[key]["prx"].update(control=0x2033, packed=dict(fault=0, free=4000, inflates=10, reads=123))
        with redirect_stdout(StringIO()):
            check_pair.verify(self.data, self.payload)
        for name, value in (("fault", 4), ("inflates", 0), ("free", -1)):
            data = deepcopy(self.data)
            data["after"]["prx"]["packed"][name] = value
            with self.assertRaisesRegex(ValueError, "压缩盘"):
                check_pair.verify(data, self.payload)
        for key in ("before", "after"):
            self.data[key]["prx"]["control"] |= 4
        with self.assertRaisesRegex(ValueError, "压缩盘"):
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

    def test_wire(self):
        # 造一条从 ARM 到 PRX100 的小请求. 把地址或长度改坏, 不能再当作验收数据.
        prx, ps = "02:48:60:01:00:01", "02:70:10:00:00:01"
        head = struct.pack("<IHHIIII",0xa1b2c3d4,2,4,0,0,65535,1)
        link = bytes.fromhex((prx+ps).replace(":","")+"0800")
        ip = bytes.fromhex("4500002b0000400040060000c0000246c0000256")
        tcp = struct.pack("!HHIIHHHH",57901,80,12345,0,0x5002,512,0,0)
        frame = link + ip + tcp + b"GET"
        tag = struct.pack("<IIII",0,0,len(frame),len(frame))
        data = head + tag + frame
        self.assertEqual(list(batches(BytesIO(data),prx,ps)),[((80,57901),True,12345,True,0,b"GET")])
        for off in (0,6,13,14,17,20,23,26,33,37,46):
            broken = bytearray(data)
            broken[len(head)+len(tag)+off] ^= 0x20 if off==20 else 0x40
            with self.assertRaises(ValueError, msg=f"改坏第 {off} 个字节"):
                list(batches(BytesIO(broken),prx,ps))
        for broken in (head+tag[:15],data[:-1]):
            with self.assertRaises(ValueError):
                list(batches(BytesIO(broken)))

    def test_reuse(self):
        pair=(8086,34908)
        syn=(pair,True,0xffffffff,True,0,b"")
        reply=(pair,False,12,True,0,b"")
        data=(pair,False,13,False,0,b"first")
        new=(pair,True,127,True,0,b"")
        again=(pair,False,216,True,128,b"")
        end=(pair,False,217,False,128,b"second")
        sessions=connections([syn,syn,reply,data,data,new,again,end])
        self.assertEqual([r.read() for r,_ in sessions.values()],[b"first",b"second"])
        for bad in ([reply],[new,reply],[syn,reply,new,syn],[syn,reply,new,again,reply]):
            with self.assertRaises(ValueError):
                connections(bad)


if __name__=="__main__":
    unittest.main()
