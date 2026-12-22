#!/usr/bin/env python3
"""把双机包里的实测记录做成离线页面, 保留两边各轮的时间和原始截图."""
import argparse
import base64
import json
from pathlib import Path
import statistics

ROOT=Path(__file__).resolve().parents[3]
CORES=('pl','tcg')


def read(path):
    return json.loads(path.read_bytes())


def photo(path,caption):
    return [caption,base64.b64encode(path.read_bytes()).decode('ascii')]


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
    progress['coop']=render('coop',('PL 的 486 着色, A9 迭代','PS 的 486 着色, FPGA 迭代'))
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
    def group(name,desc,rows,pictures):
        groups.append(dict(name=name,desc=desc,rows=rows,pictures=pictures))
    group('Windows 95',f"每种核心冷启动 {win['pl']['n']} 次. 同一张硬盘, 128 MiB, 1024 × 768 × 32 位. 计时从启动进程到 A9 收到客机标记. 桌面显示的是单次客机计时.",
          [row('进入测试程序','s',lambda c:win[c]['boot_s']),
           row('开机到测试结束','s',lambda c:win[c]['ready_s'])]+
          [row(label,'ms',lambda c:win[c]['ms'][k]) for k,label in (
              ('ALU','整数运算 2097152 轮'),('MEMORY','1 MiB 写入与逆序校验'),
              ('DISK','512 KiB 落盘与读回'),('RGB','绘制并核对 RGB'))],
          [photo(d/f'win95/{c}-1/frame.png',title) for c,title in zip(CORES,('PL 上的 ao486','PS 上的 TCG'))])
    group('远程桌面',f"每边启动 {plan['repeat']} 次, 每次做 {plan['samples']} 组键鼠操作. 在网线另一端计时, 从发出输入到增量画面显示结果. 首次展开单列, 其他行取后续操作.",
          [row(label,unit,lambda c:desktop[c][k]) for k,label,unit in (
              ('boot_s','冷启动到任务栏','s'),('first_open_ms','首次打开开始菜单','ms'),
              ('open_ms','再次打开','ms'),('close_ms','收起菜单','ms'),('move_ms','移动鼠标','ms'))],
          [photo(d/f'desktop/1-{c}/1-open.png',title) for c,title in zip(CORES,('PL 画面经 HP0 和 Go 传回','PS 画面经 RFB 和 Go 传回'))])
    group('Linux',f"每边 {len(linux['pl'])} 次开机. 同版 i486 内核和初始文件系统. 文件写入 tmpfs 并核对 cksum. 用 awk 统计同一份 576 行访问日志. 两项都从按下回车计到串口回报.",
          [row(label,'s',lambda c:statistics.median(r[k] for r in linux[c])) for k,label in (
              ('report_s','开机到串口报到'),('elapsed_s','8 MiB 写入与校验'),('logs_s','awk 处理访问日志'))],
          [photo(d/f'linux/{c}-linux-1/result.png',title) for c,title in zip(CORES,('PL 客机','PS 客机'))])
    group('裸机基准',f"每边 {len(raw)//2} 次, 每次跑 5 轮. 从同一张引导盘启动, 32 MiB. 总时间由 A9 测量, 分项由 i8254 计时.",
          [row('进入测试程序','s',lambda c:bench[c]['boot_s']),
           row('五轮测试','s',lambda c:bench[c]['wall_s'])]+
          [row(label,'ms',lambda c:bench[c]['median_ms'][k]) for k,label in (
              ('alu','整数运算 524288 轮'),('verify_2k','2 KiB 写入校验'),('read_2k','2 KiB 读取'),
              ('verify_256k','256 KiB 写入校验'),('read_256k','256 KiB 读取'))],
          [photo(d/f'console/{c}-bench-1/result.png',title) for c,title in zip(CORES,('PL 单次结果','PS 单次结果'))])
    for mode,title in (('net','Linux 网页'),('www','Win95 网页')):
        group(title,f"每边 {net['pl-'+mode]['n']} 次请求. 走客机网络栈, 每次在 PL 和 PS 之间往返 1024 次. 另测 64 KiB 数据传输.",
              [row(label,unit,lambda c:net[c+'-'+mode][k]) for k,label,unit in (
                  ('boot_s','开机到服务就绪','s'),('http_ms','请求中位数','ms'),
                  ('p99_ms','请求 P99','ms'),('block_ms','64 KiB 数据块','ms'))],
              [photo(d/f'net/{c}-{mode}-1/guest.png',caption) for c,caption in zip(CORES,('ao486 访问 A9 端口','TCG 访问 FPGA 端口'))])
    photos=[photo(tests/'packed/diag95/settled.png','PRX100 板内盘 / HDMI 采集'),
            photo(tests/'hp/diag95/settled.png','Z7-Lite / 网口读回画面')]
    return dict(hz=net['hz'],cache=net['cache_mib'],groups=groups,pairs=pairs,photos=photos,
                trial={c:[[x['START'],x['PASS']] for x in boot[c]] for c in CORES},
                snapshot={k:statistics.median(x[k] for x in resume['runs']) for k in ('frame_s','menu_s')},
                snap_n=len(resume['runs']),desktop=desktop,progress=progress,disk=read(d/'win95/run.json')['before']['hashes']['disk'],
                commit=(root/'reports/source.txt').read_text().splitlines()[0])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    payload=json.dumps(collect(a.root),ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    html=Path(__file__).with_name('results.html').read_text()
    a.out.write_text(html.replace('/*RESULTS*/null',payload))
    print(a.out,a.out.stat().st_size,'字节')
