"""不接板也能检查控制台, 磁盘和网络验收工具."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import socket
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
import zlib

import check_net
import compare_net
import check_win95
from ctl import CODES, Console, event, chord
from run import Board


def block(seed):
    return b''.join(struct.pack('<I', (i * 2654435769 ^ (i//2) ^ seed) & 0xffffffff)
                    for i in range(16384))


class Reports(unittest.TestCase):
    def test_guide(self):
        import json
        from results import document
        def timing(n):
            return dict(cold=[10+n,40+n],draw=[0,30+n])
        rows=[['编译</script>','ms',240,220]]
        data=dict(hz=58000000,cache=128,groups=[dict(mode='lab',rows=rows)],
                  progress=dict(pl=timing(1),tcg=timing(2),coop=dict(pl=timing(3),tcg=timing(4))))
        html=document(data)
        self.assertEqual(html.count('id="guide"'),1)
        start=html.encode()[:8192].split(b'<script id="guide" type="application/json">')[1]
        part,tag,_=start.partition(b'</script>')
        self.assertTrue(tag)
        g=json.loads(part)
        self.assertEqual(g['hz'],data['hz'])
        self.assertEqual(g['modes']['lab'],rows)
        self.assertEqual(g['modes']['mandel'][0][2:],[41,42])
        self.assertEqual(g['modes']['coop'][1][2:],[33,34])
        rows[0][0]='例'*3000
        with self.assertRaises(ValueError):
            document(data)

    def test_lab(self):
        from check_lab import check_board,fnv,samples
        text=''.join('.'*x+'Q'+'.'*(7-x)+'\n' for x in (0,4,7,5,2,6,1,3))
        text+='N=8   answers=92   nodes=2057\n'
        check_board(text,8)
        for wrong in (text.replace('2057','2058'),text.replace('....Q...\n','Q.......\n',1),
                      text.replace('Q.......\n','.Q......\n',1),text.replace('Q','.',1)):
            with self.assertRaises(ValueError):
                check_board(wrong,8)
        self.assertEqual(fnv(samples()[0][0]),'da586b22')
        self.assertEqual(fnv(samples()[-1][0]),'1b86a3f6')

    def test_view_receipt(self):
        from check_views import receipt,views
        r=views()[0]
        s=dict(run=True,id=9,profile={'id':'tcg-coop'},scores={'tcg':{'id':9}},benchError='')
        line='VIEW PL -3366 348 1 134089321 1003 OK'
        self.assertEqual(receipt(dict(s,e9='RACE PASS\r\n'+line+'\r\n'),s,'tcg',r),line)
        for field in ('PL','-3366','348','134089321','1003'):
            self.assertIsNone(receipt(dict(s,e9=line.replace(field,'0')),s,'tcg',r))
        with self.assertRaises(ValueError):
            receipt(dict(s,id=10,e9=line),s,'tcg',r)
        with self.assertRaises(ValueError):
            receipt(dict(s,e9=line.replace(' OK',' FAIL')),s,'tcg',r)

    def test_jit(self):
        from compare_win95 import jit_stats
        sample='gen code size    4194304/33554432\nTB count   834\nTB flush count  1\nTB invalidate count  45\n'
        self.assertEqual(jit_stats(sample)['blocks'],834)
        with self.assertRaises(ValueError):
            jit_stats(sample.replace('4194304','42000000'))
        with self.assertRaises(ValueError):
            jit_stats(sample.replace('TB count','old count'))

    def test_mandel(self):
        from check_mandel import STEPS,progress,check_pixels
        report='RACE DATA GenuineIntel 1111 4 130572 1024 768 192 199'
        lines=['RACE START','RACE DRAW']
        lines.extend(f'RACE ROW{i*16} {n} {i*1000}' for i,n in enumerate(STEPS,1))
        lines.extend([report,'RACE PASS'])
        x,y,ticks=progress(lines,'GenuineIntel',report)
        self.assertEqual((x,y,ticks[-1]),(192,199,24000))
        for old,new in [('ROW32','ROW16'),('41523655','41523654'),('24000','22'),('RACE PASS','RACE FAIL')]:
            with self.assertRaises(ValueError):
                progress([line.replace(old,new) for line in lines],'GenuineIntel',report)
        with self.assertRaises(ValueError):
            progress(lines,'GeniuneAO486',report)
        with self.assertRaises(ValueError):
            check_pixels(bytes(1024*768*3),x,y)

    def test_unit(self):
        from check_mandel import verify_unit
        from compare_win95 import options
        from race_board import command
        run=dict(disk='coop.img',a9=True,tb=128,vbe_hp=True,coop=True)
        for cpu,unit in [('pl','A9'),('tcg','PL')]:
            line=f'COOP {unit} 384 245760\r\n'
            verify_unit(line,cpu,True)
            verify_unit('',cpu,False)
            for bad in ('',line+line,line.replace(unit,'GPU'),line.replace('245760','245759')):
                with self.assertRaises(ValueError):
                    verify_unit(bad,cpu,True)
            with self.assertRaises(ValueError):
                verify_unit(line,cpu,False)
            self.assertEqual('z7-io,rows=on' in ' '.join(command(options(cpu,run))),cpu=='tcg')
        run['coop']=False
        self.assertNotIn('z7-io',' '.join(command(options('tcg',run))))

    def test_console_files(self):
        names=compare_net.files(['dos','test','bench','linux','mandel','coop'])
        self.assertEqual(len(set(names)),len(names))
        self.assertTrue({'scratch.img','dos.img','race.img','compare.img','mandel.img','coop.img',
                         'vgabios-vbe.bin','bzImage','initramfs.cpio.gz','linux-128.az7'}<=set(names))

    def test_desktop_files(self):
        names=compare_net.files([],'.demo.img')
        self.assertIn('.demo.img',names)
        self.assertIn('vgabios-vbe.bin',names)
        for name in ('', '..', 'foo/bar', 'a b', 'a|b'):
            with self.assertRaises(ValueError):
                compare_net.files([],name)
        files={k:'5'*64 for k in names}
        run=dict(before=files,after=dict(files))
        compare_net.check_files(run,[],'.demo.img')
        with self.assertRaises(ValueError):
            compare_net.check_files(run,[],'another.img')
        run['after']['.demo.img']='4'*64
        with self.assertRaises(ValueError):
            compare_net.check_files(run,[],'.demo.img')

    def test_raw_frame(self):
        from check_race import raw_rgb, rgb_rows
        pixels=bytes(v for y in range(128) for x in range(512) for v in (x>>1,2*y,(x^(y*3))&255))
        vbe=bytearray(4*512*128)
        for i in range(3):
            vbe[2-i::4]=pixels[i::3]
        for cpu,raw in (('pl',struct.pack('<4sIII',b'VBE1',512,128,32)+vbe),
                        ('tcg',b'P6\n512 128\n255\n'+pixels)):
            data=raw_rgb(cpu,raw,512,128)
            self.assertEqual(data,pixels)
            self.assertEqual(rgb_rows(data,512),[0,0,512,128])
            for bad in (raw[:-1],b'?'+raw[1:],raw+b'0'):
                with self.assertRaises(ValueError):
                    raw_rgb(cpu,bad,512,128)
            with self.assertRaises(ValueError):
                rgb_rows(data[:-1]+b'\0',512)

    def test_desktop_rects(self):
        from compare_desktop import update
        # 首帧必须覆盖整屏. 增量在旧图上改两块, 颜色按 BGRX 读.
        def r(x,w,data):
            return struct.pack('<4H',x,0,w,1)+data
        head=struct.pack('<IHH',1,3,1)
        row=r(0,3,b'\x00\x20\x00\x00'*3)
        img,n=update(None,0,head+row)
        red=r(0,1,b'\x00\x00\xff\x00')
        blue=r(2,1,b'\xff\x00\x00\x00')
        for bad in (b'',head,head+red,head+row[:-1]):
            with self.assertRaises(ValueError):
                update(None,0,bad)
        with self.assertRaises(ValueError):
            update(img,n,head+row)
        head=struct.pack('<IHH',2,3,1)
        for bad in (head+red[:-1],head+red+b'x',head+r(3,1,bytes(4))):
            with self.assertRaises(ValueError):
                update(img.copy(),n,bad)
        screen,n=update(img,n,head+blue+red)
        self.assertEqual(n,2)
        self.assertEqual(list(screen.getdata()),[(255,0,0),(0,32,0),(0,0,255)])

    def test_vbe(self):
        from frame import render
        rgb = [(255,0,0), (0,255,0), (0,0,255)]
        for bits in (8, 15, 16, 24, 32):
            buf = struct.pack("<4sIII", b"VBE1", 3, 1, bits)
            if bits == 8:
                buf += b''.join(bytes(p) for p in rgb)+bytes(759)+bytes(range(3))
            elif bits < 24:
                buf += struct.pack("<HHH", *( (0x7c00,0x3e0,31) if bits == 15 else (0xf800,0x7e0,31) ))
            else:
                buf += b''.join(bytes(p[::-1])+bytes(bits//8-3) for p in rgb)
            image = render(buf).convert('RGB')
            self.assertEqual([image.getpixel((i,0)) for i in range(3)], rgb)
            for broken in (buf[:-1], buf+b'\0', buf[:4], buf[:12]+bytes(4)+buf[16:]):
                with self.assertRaises(ValueError):
                    render(broken)
        for seq,top,n in [(1,0,1),(0,0,1),(1,0,0),(1,1,1)]:
            local=b'VBR1'+buf[4:16]+struct.pack('<QII',seq,top,n)+buf[16:]
            if (seq,top,n)==(1,0,1):
                self.assertEqual(render(local).tobytes(),image.tobytes())
            else:
                with self.assertRaises(ValueError):
                    render(local)
        # 文本显存碰巧以 VBE1 开头时仍要按老快照处理.
        self.assertEqual(render(b'VBE1'+bytes(262997)).size, (640, 400))

    def test_win95(self):
        report = b'''Windows 4.00   build 1111
CPUID   GeniuneAO486     RAM   32272 KiB
1 MiB memory pattern    PASS   (3049 ms)
64 KiB file round trip     PASS
ARM clock   3047 ms    1024 PL-PS I/O tests   PASS
Result   PASS'''
        data = block(0x7a37b1a5)
        check_win95.verify(report,data)
        status = dict(ram=32, run=1, exchanges=1024, ide_write=313)
        check_win95.check_status(report,status)
        raw = b'Z7TEST BEGIN\r\n'+report+b'\r\nZ7TEST PASS\r\n'
        for i in range(len(raw)):
            self.assertIsNone(check_win95.debug_report(raw[:i]))
        self.assertEqual(check_win95.debug_report(raw),report+b'\r\n')
        trace = (b't=85.13 rate=2233035/s fd=0+0 hd=2030+456 ticks=98234001 '
                 b'cs:ip=0137:00401008 mode=0240 eax=00000000 esp=0073fd9c status=18240\n')
        for i in (1, 12, 25, len(raw)-3):
            self.assertEqual(check_win95.debug_report(raw[:i]+trace+raw[i:]),report+b'\r\n')
        with self.assertRaises(ValueError):
            check_win95.debug_report(raw.replace(b'Z7TEST PASS',b'Z7TEST FAIL'))
        for field, bad in (('ram',128),('run',0),('exchanges',1025),('ide_write',0)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_win95.check_status(report, dict(status, **{field:bad}))
        for old, new in ((b'4.00',b'4.10'), (b'32272',b'0'), (b'3047',b'47'),
                         (b'1024',b'10240'), (b'PASS',b'PASSFAIL')):
            with self.subTest(old=old), self.assertRaises(ValueError):
                check_win95.verify(report.replace(old,new),data)
        with self.assertRaises(ValueError):
            check_win95.verify(report.replace(b'ARM clock   3047',b'ARM clock   0'),data)
        with self.assertRaises(ValueError):
            check_win95.verify(report,data[:-4]+bytes(4))

    def test_network(self):
        before = dict(pid=1,run=1,nic=1,exchanges=50,rx=200,tx=180,drops=0)
        after = dict(before,exchanges=2098,rx=313,tx=288)
        zero = dict(machine='i486',vendor='GeniuneAO486',system='Linux',ok=True,
                    count=1024,request=11,ms=2,seed='00000000',answer='a67718b9')
        ones = dict(zero,request=12,seed='ffffffff',answer='155512b9')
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

        # 换成 PS 执行时, 读两次硬件. 故意改坏任一侧都得能查出来.
        state = [dict(s,gp0=True,hz=55555555,http=1,full=0) for s in (before,after)]
        hardware = [dict(hp=1,run=0,ports=1,http=1,hz=s['hz'],exchanges=s['exchanges']) for s in state]
        obj.update(before=state[0],after=state[1],hardware=hardware,rtt_ms=[21.5,18.3])
        with self.assertRaises(ValueError):
            check_net.verify(obj,data)
        obj['probes'] = [dict(r,vendor='GenuineIntel') for r in obj['probes']]
        with redirect_stdout(io.StringIO()):
            check_net.verify(obj,data)
        for bad in (dict(after=dict(state[1],full=1)),dict(hardware=hardware[:1]),
                    dict(hardware=[hardware[0],dict(hardware[1],exchanges=2097)]),
                    dict(hardware=[dict(hardware[0],run=1),hardware[1]]),
                    dict(rtt_ms=[-.5,18]), dict(rtt_ms=[21.5]), dict(rtt_ms=[12,0])):
            with self.subTest(bad=bad), self.assertRaises(ValueError), redirect_stdout(io.StringIO()):
                check_net.verify(dict(obj,**bad),data)

    def test_services(self):
        run=dict(count=3,modes=['net'],repeat=2,sessions=[11,12,13,14])
        self.assertEqual([c for _,_,c,_ in compare_net.schedule(run)],['pl','tcg','tcg','pl'])
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'run.json').write_text(json.dumps(run))
            for session,(_,_,cpu,name) in zip(run['sessions'],compare_net.schedule(run)):
                path=root/name
                path.mkdir()
                tv=cpu=='tcg'
                before=dict(pid=session,run=True,http=1,nic=1,hz=55555555,ram=128,hp=1,rx=1,
                            tx=7,exchanges=9,drops=0,full=0,gp0=tv)
                after=dict(before,rx=90,tx=49,exchanges=3081)
                probes=[dict(machine='i486',vendor='GenuineIntel' if tv else 'GeniuneAO486',
                             system='Linux',ok=True,count=1024,request=j,ms=3,seed=seed,answer=ans)
                        for j,(seed,ans) in enumerate([('00000000','a67718b9'),
                            ('ffffffff','155512b9'),('00000000','a67718b9')])]
                obj=dict(before=before,after=after,probes=probes,rtt_ms=[35,15,20],block_seconds=.4)
                if tv:
                    obj['hardware']=[dict(hp=1,run=0,ports=1,http=1,hz=s['hz'],exchanges=s['exchanges'])
                                     for s in (before,after)]
                status=dict(run=True,pid=session,id=session,cache=64,board=dict(arch='arm'),
                            profile=dict(id=cpu+'-net'),uptime=36)
                (path/'session.json').write_text(json.dumps(dict(status=status,seconds=17)))
                (path/'network.json').write_text(json.dumps(obj))
                (path/'block.bin').write_bytes(block(0))
            result=compare_net.verify(root)
            self.assertEqual(result['tcg-net']['p99_ms'],35)
            self.assertEqual(result['pl-net']['http_ms'],20)
            self.assertEqual(result['tcg-net']['n'],6)
            run['before']={k:'2'*64 for k in compare_net.files(run['modes'])}
            run['after']=dict(run['before'])
            (root/'run.json').write_text(json.dumps(run))
            self.assertEqual(compare_net.verify(root),result)
            run['after']['pc.bin.swap']='3'*64
            (root/'run.json').write_text(json.dumps(run))
            with self.assertRaisesRegex(ValueError,'启动介质'):
                compare_net.verify(root)
            run['after']=dict(run['before'])
            run['sessions']=[11,12,12,14]
            (root/'run.json').write_text(json.dumps(run))
            with self.assertRaises(ValueError):
                compare_net.verify(root)
            # 单独改最后一组, 运算结果和数据块仍然自洽, 也要发现两边拿到的输入不同.
            run['sessions']=[11,12,13,14]
            (root/'run.json').write_text(json.dumps(run))
            obj['probes'][2].update(seed='ffffffff',answer='155512b9')
            (path/'network.json').write_text(json.dumps(obj))
            (path/'block.bin').write_bytes(block(0xffffffff))
            with self.assertRaisesRegex(ValueError,'测试输入不同'):
                compare_net.verify(root)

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
            (Path(root)/'log').write_bytes(b'first\nE9\n')
            self.assertEqual(c.debug_since(cursor),b'E9\n')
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
        for mode,args in [('disk',{}),('disk',{'port':65536}),('dos',{'ram':129}),
                          ('dos',{'vbe_hp':True,'cache':False})]:
            with self.subTest(mode=mode,args=args), self.assertRaises(SystemExit):
                b.start(mode,**args)
        b.stop.assert_not_called()


if __name__=='__main__':
    unittest.main(verbosity=2)
