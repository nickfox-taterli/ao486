#!/usr/bin/env python3
"""把双机包里的实测记录做成离线页面, 保留两边各轮的时间和原始截图."""
import argparse
import base64
import json
import re
from pathlib import Path
import statistics
import sys

ROOT=Path(__file__).resolve().parents[3]
CORES=('pl','tcg')


def read(path):
    return json.loads(path.read_bytes())


def photo(path,caption):
    return [caption,base64.b64encode(path.read_bytes()).decode('ascii')]


def prx_summary(tests,hz):
    import check_runs
    def number(log,key):
        m=re.search(key,log)
        if not m:
            raise ValueError(f'PRX100 缺少记录 {key}')
        return m[1]
    rows=[]
    for name,label in (('plain','基础版'),('wire','联网版'),('packed','压缩盘')):
        d=tests/name
        dos=(d/'dos.log').read_text()
        linux=(d/'linux.log').read_text()
        win=(d/'diag95/before-stop.log').read_text()
        app=(d/'diag95/PRXHOST.TXT').read_text()
        ram=32 if name=='packed' else 224
        dropped=[]
        for log,mb in ((dos,32),(linux,224),(win,ram)):
            if (int(number(log,r'内存 (\d+) MiB'))!=mb or int(number(log,r'CPU (\d+) Hz'))!=hz):
                raise ValueError(f'{name} 实板配置不符')
            dropped.append(int(number(log,r'VGA [^\n]*丢帧 (\d+)  溢出 0  HDMI 帧 \d+  缺行 0\b')))
        ddr=check_runs.prx_ddr_time((d/'DDR-256.log').read_text())
        login=float(number(linux,r'到用户态报告用时 ([\d.]+) s'))
        file=float(number(linux,r'含键盘输入用时 ([\d.]+) s'))
        size=int(number(app,r'RAM\s+(\d+) KiB'))
        if not 0<ram*1024-size<2048 or 'Result   PASS' not in app:
            raise ValueError(f'{name} 的 Win95 内存或回执不符')
        rows.append([label,ddr,login,file,ram,size,dropped])
    return dict(rows=rows,hz=hz,pictures=[
        photo(tests/'packed/dos/dos.png','FreeDOS 写回 IDE 盘'),
        photo(tests/'packed/linux/linux.png','Linux 操作与文件校验')])


def hardware(root):
    # 和验收工具读同一批时序报告及现场记录. 只把页面用得到的字段带进来.
    sys.path.insert(0,str(ROOT/'syn/prx100/tools'))
    import check_reports
    import check_soak
    boards=[]
    for name,title in (('plain','PRX100 基础版'),('wire','PRX100 联网版'),('packed','PRX100 压缩盘'),
                       ('hp','Z7-Lite HP0'),('pc','Z7-Lite GP0')):
        r=check_reports.check(root/'reports'/name)
        boards.append([title,1000/r['period_ns'],r['lut'],r['slices'],r['bram'],
                       r['setup_ns'],r['hold_ns'],r['drc_warnings']])
    d=root/'tests/packed/soak'
    soak=check_soak.check(d,int(boards[2][1]*1e6))
    pictures=[photo(d/(name+'.png'),caption) for name,caption in (
        ('after-120min','静置两小时后的桌面'),('product','计算器 / 486 × 7010'),
        ('paste','粘贴结果到记事本'),('reopened','重启后打开 CALC486.TXT'))]
    rep=[]
    for key,title in (('burst','ISA IDE / 4096 个扇区'),('move','内存 / 16 轮清零和复制')):
        runs=read(root/'tests/compare'/(key+'.json'))['runs']
        rep.append([title,*[statistics.median(r['elapsed_ns'] for r in runs if r['single']==v)/1e9
                            for v in (True,False)]])
    if not boards[0][1]==boards[1][1]==boards[2][1]:
        raise ValueError('PRX100 三版时钟不同')
    return dict(boards=boards,soak=soak,pictures=pictures,rep=rep,
                prx=prx_summary(root/'tests',int(boards[0][1]*1e6)))


def explore(folder):
    import check_views
    names=('主瓣','向右平移','退一级','小岛','细枝','恢复全图','中心放大')
    rows=[]
    for ref,title in zip(check_views.views(),names,strict=True):
        times=[]
        for c in CORES:
            d=folder/f'{c}-coop-1'
            status=read(d/'session.json')['status']
            entry=read(d/'views'/(ref['key']+'.json'))
            line=check_views.receipt(entry,status,c,ref)
            if not line:
                raise ValueError(f"{c} 缺少 {ref['key']} 的重绘回执")
            times.append(int(line.split()[-2])/1000)
        # 两边的 RGB 都已核对过. 网页放一份 PL 桌面原图, 压缩包里保留双方的截图.
        shot=folder/'pl-coop-1/views'/(ref['key']+'.png')
        rows.append(dict(title=title,picture=photo(shot,'PL + A9 / '+title),
                         step=ref['step'],steps=ref['steps'],times=times))
    return rows


def lab_group(d,row):
    lab=read(d/'lab/summary.json')
    plan=read(d/'lab/plan.json')
    n=plan['repeat']
    desc=(f"每边启动 {n} 次 Linux, 首次提交共 {n} 次, 连续提交共 {3*n} 次. 分项分别取中位数. "
          f"在 486 里用 TinyCC 编译并静态链接 11 皇后, ELF 长度 {plan['elf']:,} 字节. "
          "遍历 166,926 个节点, 核对首解和 2,680 个解的总数. 端到端还包括提交源码和收取串口回执.")
    rows=[row('开机到工作台就绪','s',lambda c:lab[c]['boot_s'])]
    for phase,name in (('first','首次'),('warm','后续')):
        for label,key,unit in (('编译链接','build_ms','ms'),('运行','run_ms','ms'),
                               ('编译加运行','total_ms','ms'),('端到端','elapsed_s','s')):
            rows.append(row(name+label,unit,lambda c:lab[c][phase][key]))
    return dict(mode='lab',name='编译 C',desc=desc,rows=rows,
                pictures=[photo(d/f'lab/{c}-1/queens11.png',title)
                          for c,title in zip(CORES,('PL 运行 11 皇后','PS 运行 11 皇后'))])


def collect(root):
    tests=root/'tests'
    d=tests/'compare'
    bench=read(d/'bench/summary.json')
    win=read(d/'win95/summary.json')
    desktop=read(d/'desktop/summary.json')
    resume=read(d/'resume/resume.json')
    net=read(d/'net/summary.json')
    plan=read(d/'desktop/plan.json')
    raw=read(d/'bench/runs.json')['runs']
    boot={c:[read(p)['times'] for p in sorted((d/'win95').glob(f'{c}-*/race.json'))] for c in CORES}
    linux={c:[read(p) for p in sorted((d/'linux').glob(f'{c}-linux-*/session.json'))] for c in CORES}
    if not all(linux.values()) or not all(boot.values()):
        raise ValueError('缺少 Linux 或 Windows 两侧的记录')
    # 每个点都是同一进度下的实测中位数. 纯绘图先在各轮内减掉启动时间, 再取中位数.
    def render(mode,labels):
        root=d/mode
        summary=read(root/'summary.json')
        result=dict(n=summary['pl']['n'],pictures=[])
        for cpu,label in zip(CORES,labels,strict=True):
            series=[]
            for i in range(1,summary[cpu]['n']+1):
                t=read(root/f'{cpu}-{i}/race.json')['times']
                series.append([0]+[t[f'ROW{row}']-t['DRAW'] for row in range(16,385,16)])
            result[cpu]=dict(cold=summary[cpu]['rows_s'],boot=summary[cpu]['boot_s'],
                             draw=[statistics.median(col) for col in zip(*series,strict=True)])
            result['pictures'].append(photo(root/f'{cpu}-1/frame.png',label))
        return result
    progress=render('mandel',('PL 独立计算','PS 独立计算'))
    progress['dense']=render('dense',('PL 逐步计算','PS 逐步计算'))
    progress['coop']=render('coop',('PL 的 486 着色, A9 迭代','PS 的 486 着色, FPGA 迭代'))
    progress['views']=explore(d/'render')
    progress['steps']=read(Path(__file__).resolve().parents[1]/'desk/mandel.json')['steps']
    pairs=[]
    for path in sorted((tests/'pairs').glob('*/pair.json')):
        obj=read(path)
        boards=obj['before']
        prx,z=boards['prx'],boards['ps']
        q=obj['probes'][0]
        other='PS / TCG' if z.get('gp0') else 'PL / HP0' if z['hp'] else 'PL / GP0'
        pairs.append([q['system'],prx['ram'],'板内压缩盘' if 'packed' in prx else 'JTAG',
                      q['peer']['system'],z['ram'],other,len(obj['inputs'])])
    def row(label,unit,fn):
        return [label,unit,*(fn(c) for c in CORES)]
    # 同一行的两条线共用尺度. 短测试按毫秒, 一整次启动按秒.
    groups=[]
    def group(mode,name,desc,rows,pictures):
        groups.append(dict(mode=mode,name=name,desc=desc,rows=rows,pictures=pictures))
    group('test','Windows 95',f"每种核心冷启动 {win['pl']['n']} 次. 同一张硬盘, 128 MiB, 1024 × 768 × 32 位. 计时从启动进程到 A9 收到客机标记. 桌面显示的是单次客机计时.",
          [row('进入测试程序','s',lambda c:win[c]['boot_s']),
           row('开机到测试结束','s',lambda c:win[c]['ready_s'])]+
          [row(label,'ms',lambda c:win[c]['ms'][k]) for k,label in (
              ('ALU','整数运算 2097152 轮'),('MEMORY','1 MiB 写入与逆序校验'),
              ('DISK','512 KiB 落盘与读回'),('RGB','绘制并核对 RGB'))],
          [photo(d/f'win95/{c}-1/frame.png',title) for c,title in zip(CORES,('PL 上的 ao486','PS 上的 TCG'))])
    group('windows','远程桌面',f"每边启动 {plan['repeat']} 次, 每次做 {plan['samples']} 组键鼠操作. 在网线另一端计时, 从发出输入到增量画面显示结果. 首次展开单列, 其他行取后续操作.",
          [row(label,unit,lambda c:desktop[c][k]) for k,label,unit in (
              ('boot_s','冷启动到任务栏','s'),('first_open_ms','首次打开开始菜单','ms'),
              ('open_ms','再次打开','ms'),('close_ms','收起菜单','ms'),('move_ms','移动鼠标','ms'))],
          [photo(d/f'desktop/1-{c}/1-open.png',title) for c,title in zip(CORES,('PL 画面经 HP0 和 Go 传回','PS 画面经 RFB 和 Go 传回'))])
    group('linux','Linux',f"每边 {len(linux['pl'])} 次开机. 同版 i486 内核和初始文件系统. 文件写入 tmpfs 并核对 cksum. 用 awk 统计同一份 576 行访问日志. 两项都从按下回车计到串口回报.",
          [row(label,'s',lambda c:statistics.median(r[k] for r in linux[c])) for k,label in (
              ('report_s','开机到串口报到'),('elapsed_s','8 MiB 写入与校验'),('logs_s','awk 处理访问日志'))],
          [photo(d/f'linux/{c}-linux-1/result.png',title) for c,title in zip(CORES,('PL 客机','PS 客机'))])
    groups.append(lab_group(d,row))
    group('bench','裸机基准',f"每边 {len(raw)//2} 次, 每次跑 5 轮. 从同一张引导盘启动, 32 MiB. 总时间由 A9 测量, 分项由 i8254 计时.",
          [row('进入测试程序','s',lambda c:bench[c]['boot_s']),
           row('五轮测试','s',lambda c:bench[c]['wall_s'])]+
          [row(label,'ms',lambda c:bench[c]['median_ms'][k]) for k,label in (
              ('alu','整数运算 524288 轮'),('verify_2k','2 KiB 写入校验'),('read_2k','2 KiB 读取'),
              ('verify_256k','256 KiB 写入校验'),('read_256k','256 KiB 读取'))],
          [photo(d/f'console/{c}-bench-1/result.png',title) for c,title in zip(CORES,('PL 单次结果','PS 单次结果'))])
    for mode,title in (('net','Linux 网页'),('www','Win95 网页')):
        group(mode,title,f"每边 {net['pl-'+mode]['n']} 次请求. 走客机网络栈, 每次在 PL 和 PS 之间往返 1024 次. 另测 64 KiB 数据传输.",
              [row(label,unit,lambda c:net[c+'-'+mode][k]) for k,label,unit in (
                  ('boot_s','开机到服务就绪','s'),('http_ms','请求中位数','ms'),
                  ('p99_ms','请求 P99','ms'),('block_ms','64 KiB 数据块','ms'))],
              [photo(d/f'net/{c}-{mode}-1/guest.png',caption) for c,caption in zip(CORES,('ao486 访问 A9 端口','TCG 访问 FPGA 端口'))])
    photos=[photo(tests/'packed/diag95/settled.png','PRX100 板内盘 / HDMI 采集'),
            photo(tests/'hp/diag95/settled.png','Z7-Lite / 网口读回画面')]
    return dict(hardware=hardware(root),hz=net['hz'],cache=net['cache_mib'],groups=groups,pairs=pairs,photos=photos,
                trial={c:[[x['START'],x['PASS']] for x in boot[c]] for c in CORES},
                snapshot={k:statistics.median(x[k] for x in resume['runs']) for k in ('frame_s','menu_s')},
                snap_n=len(resume['runs']),desktop=desktop,progress=progress,disk=read(d/'win95/run.json')['before']['hashes']['disk'],
                commit=(root/'reports/source.txt').read_text().splitlines()[0])


def document(data):
    # 管理台只取文件开头的时间表. 选核心时不需要把所有截图和逐轮记录都搬过网线.
    modes={g['mode']:g['rows'] for g in data['groups']}
    for key in ('coop','mandel'):
        p=data['progress'] if key=='mandel' else data['progress']['coop']
        modes[key]=[[name,'s',*(p[c][phase][-1] for c in CORES)]
                    for name,phase in (('开机到画完','cold'),('仅绘图','draw'))]
    guide=dict(hz=data['hz'],cache=data['cache'],modes=modes)
    def encode(v):
        return json.dumps(v,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    html=Path(__file__).with_name('results.html').read_text().replace('/*GUIDE*/null',encode(guide))
    start,tag,_=html.partition('</script>')
    if not tag or len((start+tag).encode())>8192:
        raise ValueError('管理台的对照表放不进开头 8 KiB')
    return html.replace('/*RESULTS*/null',encode(data))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    a.out.write_text(document(collect(a.root)))
    print(a.out,a.out.stat().st_size,'字节')
