'use strict';
const $ = id=>document.getElementById(id);
const screenEl=$('screen'), ctx=screenEl.getContext('2d',{alpha:false});
const text=(id,v)=>{if($(id).textContent!==String(v)) $(id).textContent=v;};
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const modeName=cpu=>cpu==='pl'?'PL · ao486':'PS · TCG';
const warn=error=>text('warn',error.message||error);
const fmt=n=>Number(n||0).toLocaleString('en-US');
const clock=t=>[Math.floor(t/3600),Math.floor(t/60)%60,t%60].map(v=>String(v).padStart(2,'0')).join(':');
let profiles=[],cpu='pl',state={},after=0,frameID=0,menuBusy=false,tab='serial',first=true;
let queue=[],sending=false,buttons=0,last=null,touch=null;
text('host',location.host);
async function api(path,data) {
  const options=data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{};
  const response=await fetch('/api/'+path,options);
  if(!response.ok)throw Error((await response.text()).trim()||'连接失败');
  if(response.status!==204)return response.json();
}
function select(cpuID,mode) {
  cpu=cpuID;
  for(const b of document.querySelectorAll('[data-cpu]'))b.setAttribute('aria-pressed',b.dataset.cpu===cpu);
  const options=profiles.filter(p=>p.cpu===cpu);
  $('profile').replaceChildren(...options.map(p=>{
    const item=new Option(p.label+(p.missing?' · 缺文件':''),p.id);
    item.disabled=!!p.missing;
    return item;
  }));
  const item=options.find(p=>!p.missing&&p.mode===mode)||options.find(p=>!p.missing);
  if(item)$('profile').value=item.id;
  setButtons();
}
function picked(){return profiles.find(p=>p.id===$('profile').value);}
let timings,guideRequested=false,guideMode='';
async function loadGuide(){
  // 只读本次发布报告最前面的表. 较早的报告没有这张表, 仍能手动切换.
  guideRequested=true;
  try{
    const r=await fetch('/results.html',{headers:{Range:'bytes=0-8191'}});
    if(r.status!==206)return;
    const match=(await r.text()).match(/<script id="guide" type="application\/json">([^<]+)<\/script>/);
    if(!match)return;
    const data=JSON.parse(match[1]);
    if(data.hz>0&&data.cache>0&&data.modes){
      timings=data;
      showGuide(picked());
    }
  }catch{
    // 网络中断后再试, 不影响正在显示的客机.
    setTimeout(()=>{guideRequested=false;},10000);
  }
}
function showGuide(p){
  const rows=timings?.modes[p?.mode],metric=$('metric');
  $('guide').hidden=!state.report||!Array.isArray(rows)||!rows.length;
  if($('guide').hidden)return;
  if(guideMode!==p.mode){
    guideMode=p.mode;
    metric.replaceChildren(...rows.map(([label],i)=>new Option(label,i)));
    text('measured','报告配置 · PL '+(timings.hz/1e6).toFixed(2)+' MHz, TCG 缓存 '+timings.cache+' MiB. 条越短越快.');
  }
  const [,unit,a,b]=rows[Math.max(metric.selectedIndex,0)];
  for(const [id,v] of [['plTime',a],['psTime',b]]){
    text(id,v.toFixed(unit==='s'?3:2)+' '+unit);
    $(id).parentNode.style.setProperty('--length',(v/Math.max(a,b)*100)+'%');
  }
  const best=a<=b?'pl':'tcg',same=p.cpu===best;
  const ready=profiles.some(x=>x.mode===p.mode&&x.cpu===best&&!x.missing);
  $('choose').disabled=menuBusy||same||!ready||a===b;
  text('choose',a===b?'两边用时相同':!ready?'缺少 '+modeName(best)+' 的文件':(same?'已选 ':'选用 ')+modeName(best));
  // 只改选择. 现有会话由用户按启动键后再切换.
  $('choose').onclick=()=>select(best,p.mode);
}
$('metric').onchange=()=>showGuide(picked());
function setButtons(){
  const p=picked();
  showGuide(p);
  $('stop').disabled=menuBusy||!state.run;
  scores(state);lab(state);
  $('boot').disabled=menuBusy||!p||!!p.missing;
  $('save').hidden=!(state.run&&state.profile?.canSave);
  $('save').disabled=menuBusy;
  const note=state.run&&state.profile?.canSave?'桌面就绪后可保存现场, 下次选恢复桌面. 直接停止会丢弃改动.':
    (state.profile?.mode==='resume'||!state.run&&p?.mode==='resume')?'每次恢复都从已保存的桌面开始. 本次改动不会更新快照.':'停止或切换时, 本次磁盘改动会丢弃.';
  text('note',note);
  text('boot',menuBusy?'请稍候':!state.run?'启动':state.profile?.id===p?.id?'重新启动':'切换并启动');
  text('source',p?(p.missing?'缺少 '+p.missing:p.memory+' MiB  /  '+p.disk):'未找到启动文件');
  for(const b of document.querySelectorAll('[data-key],#mouse,#typeText'))b.disabled=!state.run;
}
function showLog(){
  const serial=state.serial||'', debug=[state.debug,state.e9,state.error,state.videoError].filter(Boolean).join('\n');
  const log=$('log'),end=log.scrollTop+log.clientHeight>=log.scrollHeight-10;
  text('log',(tab==='serial'?serial:debug).trimEnd()||(tab==='serial'?'等待 COM1 输出':'暂无调试输出'));
  if(end)log.scrollTop=log.scrollHeight;
  for(const id of ['serial','debug'])$(id).setAttribute('aria-pressed',id===tab);
}
function stats(s){
  if(!s.board)return;
  for(let i=0;i<2;i++){
    const val=Math.min(100,Math.max(0,s.board.load[i]));
    $('load'+i).style.setProperty('--fill',val+'%');
    text('cpu'+i,val+'%');
  }
  let lines=[['处理器',s.board.arch==='arm'?'Cortex-A9 × 2':s.board.arch],['管理台','Go / '+s.board.arch]];
  if(s.board.totalKiB)lines.push(['PS 可用 / 总量',Math.floor(s.board.availableKiB/1024)+' / '+Math.floor(s.board.totalKiB/1024)+' MiB']);
  const p=s.pl;
  if(s.profile){
    lines.push(['客机内存',s.profile.memory+' MiB']);
    if(p){
      lines.push(['PL 时钟',(p.hz/1e6).toFixed(2)+' MHz'],['内存通道',p.hp?'HP0':'GP0']);
      if(p.hp&&p.ihit+p.ifill>0)lines.push(['取指命中',(p.ihit*100/(p.ihit+p.ifill)).toFixed(1)+'%']);
      lines.push(['IDE 读 / 写',fmt(p.ide_read)+' / '+fmt(p.ide_write)]);
      if(p.ide_fills)lines.push(['片上 IDE 读取',(p.ide_bytes/1048576).toFixed(2)+' MiB']);
      if(p.vbe)lines.push(['显存访问',p.vbe_hp?(p.vbe_watch?'HP0 · 按需刷新':'HP0 · 定时刷新'):'ARM']);
      if(p.vbe&&p.vbe_partial)lines.push(['局部取帧',fmt(p.vbe_partial)+' / '+fmt(p.vbe_frames)]);
      if(p.nic)lines.push(['网卡收 / 发',fmt(p.rx)+' / '+fmt(p.tx)]);
      if(s.pair)lines.push(['双机转发',fmt(s.relays)]);
      if(p.exchanges)lines.push(['PL ↔ PS',fmt(p.exchanges)]);
    }else if(s.cache){
      lines.push(['翻译缓存',s.cache+' MiB'],['指令集','i486']);
      const hw=s.bridge;
      if(hw){
        lines.push(['PL 端口',(hw.hz/1e6).toFixed(2)+' MHz'],['网卡收 / 发',fmt(hw.rx)+' / '+fmt(hw.tx)],['PS ↔ PL',fmt(hw.exchanges)]);
        if(s.pair)lines.push(['双机转发',fmt(s.relays)]);
      }
    }
  }
  $('stats').replaceChildren(...lines.flatMap(([a,b])=>{
    const dt=document.createElement('dt'),dd=document.createElement('dd');
    dt.textContent=a;dd.textContent=b;return [dt,dd];
  }));
}
let viewID=0;
function explore(s){
  const show=s.run&&s.profile?.mode==='coop'&&s.scores?.[s.profile.cpu]?.id===s.id;
  $('explore').hidden=!show;
  if(!show)return;
  const help='保持渲染窗口在前台. 左键点击图中位置或按 Enter 放大.';
  if(viewID!==s.id){
    viewID=s.id;
    text('viewStatus',help);
  }
  const tail=s.profile.cpu==='tcg'?s.e9:s.debug;
  const line=[...(tail||'').matchAll(/^VIEW (A9|PL) -?\d+ -?\d+ (\d+) (\d+) (\d+) (OK|FAIL)\r?$/gm)].at(-1);
  if(line){
    const [,unit,step,iterations,ms,ok]=line;
    text('viewStatus',ok==='OK'?'上次重绘由 '+unit+' 协助, '+fmt(Number(iterations))+' 次迭代, '+(ms/1000).toFixed(2)+' 秒, 放大 '+(22/step).toFixed(1)+' 倍. '+help:'重绘未完成, 可按全图重试.');
  }
}
let scoreKey='';
function scores(s){
  explore(s);
  const group=s.scores;
  $('scores').hidden=!group;
  if(!group){scoreKey='';return;}
  const cpu=s.profile.cpu,mode=s.profile.mode,win=mode==='test',coop=mode==='coop',drawing=mode==='mandel'||coop;
  const row=drawing?[...(s.e9||s.debug||'').matchAll(/^RACE ROW(\d+) /gm)].at(-1)?.[1]:null;
  const other=cpu==='pl'?'tcg':'pl';
  const peer=profiles.find(p=>p.id===other+'-'+mode);
  const available=!!peer&&!peer.missing;
  const needs=!peer&&coop?'另一核心需要同时支持协同端口的位流和 QEMU.':'另一核心缺少启动文件.';
  $('other').disabled=menuBusy||!available;
  const next=cpu+(coop?'-mandel':'-coop');
  $('drawOption').hidden=!drawing;
  $('alternate').disabled=menuBusy||!profiles.some(p=>p.id===next&&!p.missing);
  const key=[s.id,s.run,group.pl?.id,group.tcg?.id,s.benchError,row].join('/');
  if(key===scoreKey)return;
  scoreKey=key;
  text('other','切换到 '+modeName(other)+' 测试');
  if(drawing){
    text('alternate',coop?'同核心跑纯 CPU':'同核心跑协同渲染');
    const gains=['pl','tcg'].filter(k=>s.drawGain?.[k]).map(k=>(k==='pl'?'PL 借助 A9':'TCG 借助 PL')+' '+s.drawGain[k].toFixed(2)+' 倍');
    text('gain',gains.length?'绘图速度  '+gains.join('  ·  '):'同一核心跑完两项可对照绘图速度.');
  }
  text('timing',coop?'Win95 协同':drawing?'Win95 分形':win?'Windows 95':'486 基准测试');
  const done=group[cpu]?.id===s.id;
  const waiting=row?(row==='384'?'正在核对整幅图…':'已完成 '+row+' / 384 行, 请保持窗口露出.'):'正在等客机完成测试…';
  text('progress',s.benchError||(!done?(s.run?waiting:'测试已中止'):
    group[other]?'已取得两种核心的结果, 绿色标出耗时较短的一项.':available?'当前核心已通过, 可以换另一种核心继续对测.':'当前核心已通过, '+needs));
  $('progress').className=s.benchError?'bad':'';
  const names=drawing?['进入测试程序','画完 96 行','画完 192 行','画完 288 行','画完 384 行','开机到完成']:win?['进入测试程序','整数运算','内存校验','文件读写','RGB 绘制','开机到完成']:
    ['进入测试程序','整数运算','2 KiB 写入校验','2 KiB 读取','256 KiB 写入校验','256 KiB 读取','开机到完成'];
  function fields(row){
    return row?[row.boot_ms,...row.items_ms,row.total_ms]:[];
  }
  const a=fields(group.pl),b=fields(group.tcg);
  $('results').replaceChildren(...names.map((name,i)=>{
    const tr=document.createElement('tr'),label=document.createElement('th');
    label.scope='row';label.textContent=name;tr.append(label);
    const wall=drawing||i===0||i===names.length-1;
    const display=x=>wall?(x/1000).toFixed(2):x.toFixed(win?0:2);
    for(const [x,y] of [[a[i],b[i]],[b[i],a[i]]]){
      const td=document.createElement('td');
      td.textContent=x==null?'—':display(x)+(wall?' s':' ms');
      if(x!=null&&y!=null&&Number(display(x))<Number(display(y)))td.className='less';
      tr.append(td);
    }
    return tr;
  }));
  text('method',(coop?'PL 上的 486 请 A9 做迭代, TCG 通过 GP0 请 FPGA 做迭代. 两边都由客机着色并贴图, 包含数据往返. 管理台核对 245760 个像素.':drawing?'中间四项从开始绘图累计. 两边都用 486 定点运算, 完成后管理台核对 245760 个像素.':win?'分项取自 Win95 程序, 128 MiB, 1024 × 768 × 32 位.':'分项取五轮 PIT 计时的中位数, 32 MiB, 运行时重复读写指定范围.')+
    ' 首行和末行用 A9 时钟估算, 从客机启动算起. 每列保留该核心最近一次通过的成绩, 重启管理台后清空.');
}
const editor=$('labCode');
const byCore={};
let demo='',labSending=false,labLoaded=false;
const byteCount=()=>new TextEncoder().encode(editor.value).length;
function lab(s){
  const on=!!(s.run&&s.lab&&s.profile.mode==='lab');
  $('lab').hidden=$('toLab').hidden=!on;
  if(!on)return;
  if(!labLoaded){
    labLoaded=true;
    fetch('/examples/queens.c').then(r=>{
      if(!r.ok)throw Error('没有找到示例');
      return r.text();
    }).then(code=>{
      demo=code;
      if(!editor.value)editor.value=code;
      lab(state);
    }).catch(warn);
  }
  const l=s.lab,other=s.profile.cpu==='pl'?'tcg':'pl',n=byteCount();
  text('labBytes',fmt(n)+' / 8,192 B');
  $('labDemo').disabled=!demo||editor.value===demo;
  $('labRun').disabled=menuBusy||labSending||!l.ready||l.busy||!!l.error||!editor.value.trim()||n>8192;
  $('labSave').disabled=!n;
  $('labSwap').disabled=menuBusy||labSending||l.busy||!profiles.some(p=>p.id===other+'-lab'&&!p.missing);
  text('labSwap','切换到 '+modeName(other));
  const busy=labSending||l.busy;
  const result=l.build?'编译失败':l.exit?'程序退出码 '+l.exit:'运行完成';
  text('labStep',l.error||(!l.ready?'等待客机':busy?'编译运行中…':l.seq?'第 '+l.seq+' 次 · '+result:'已就绪'));
  text('labOut',busy?'请稍候…':l.output||(l.seq?'程序没有输出':'按 Ctrl + Enter 或点编译运行.'));
  text('labTimes',l.seq&&!busy?'编译链接 '+fmt(l.build_ms)+' ms'+(l.size?' · 运行 '+fmt(l.run_ms)+' ms · ELF '+fmt(l.size)+' B':''):'');
  if(l.seq&&!busy&&!l.build&&!l.exit&&l.size)byCore[s.profile.cpu]=l;
  const a=byCore.pl,b=byCore.tcg;
  text('labCompare',a&&b&&a.hash===b.hash&&a.bytes===b.bytes&&a.output===b.output?
    '相同源码和输出, 最近一次编译加运行. PL '+fmt(a.build_ms+a.run_ms)+' ms · PS '+fmt(b.build_ms+b.run_ms)+' ms.':'两种核心运行同一份代码后可比较最近一次用时.');
}
editor.oninput=()=>lab(state);
editor.onkeydown=e=>{
  if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){e.preventDefault();$('labRun').click();}
};
$('labDemo').onclick=()=>{
  if(editor.value.trim()&&!confirm('用示例替换编辑框中的源码?'))return;
  editor.value=demo;
  lab(state);
};
$('labSave').onclick=()=>{
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([editor.value],{type:'text/plain;charset=utf-8'}));
  a.download='main.c';a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),5000);
};
$('labSwap').onclick=()=>change(state.profile.cpu==='pl'?'tcg-lab':'pl-lab');
$('labRun').onclick=async()=>{
  const id=state.id;
  labSending=true;lab(state);warn('');
  try{
    const result=await api('source',{id,code:editor.value});
    if(state.id===id)state.lab=result;
  }catch(e){warn(e);}
  finally{labSending=false;lab(state);}
};
function update(s){
  if(state.id!==s.id){
    buttons=0;queue=[];after=0;frameID=0;last=null;
    tab=['bench','dos','linux','net','lab'].includes(s.profile?.mode)?'serial':'debug';
    $('log').textContent='';
    ctx.clearRect(0,0,screenEl.width,screenEl.height);
    $('cover').hidden=false;
    $('cover').querySelector('strong').textContent='等待第一帧';
    $('cover').querySelector('span').textContent='客机正在启动';
  }
  state=s;
  if(first&&profiles.length){
    select(s.profile?.cpu||'pl',s.profile?.mode||'dos');
    first=false;
  }
  text('title',s.profile?.label||'客机画面');
  text('active',s.profile?modeName(s.profile.cpu):'尚未启动');
  text('tag',s.pl?'PL + PS':s.bridge?'PS + PL':'PS');
  text('size',s.width?s.width+' × '+s.height+(s.pl?.vbe?' · '+s.pl.bpp+' bpp':''):'');
  text('state',s.run?'运行中':s.id?'已停止':'就绪');
  text('clock',clock(s.uptime||0));
  $('led').className=s.run?'on':'idle';
  const windows=['windows','test','mandel','coop','www','resume'].includes(s.profile?.mode);
  $('startMenu').hidden=!windows;
  $('chord').hidden=windows;
  $('guest').hidden=!(s.run&&s.profile?.web&&(s.pl?.http||s.bridge?.http));
  $('pair').hidden=$('guest').hidden||!s.pair;
  $('report').hidden=!s.report;
  if(s.report&&!guideRequested)loadGuide();
  if(!s.run){
    $('cover').hidden=false;
    $('cover').querySelector('strong').textContent=s.error?'启动失败':s.id?'本次会话已结束':'控制台已连接';
    $('cover').querySelector('span').textContent=s.error?'请查看调试输出':'在运行设置里选择系统';
    if(document.pointerLockElement)document.exitPointerLock();
  }
  stats(s);setButtons();showLog();
}
async function refresh(){
  for(;;){
    try{
      if(!profiles.length)profiles=await api('profiles');
      if(!menuBusy)update(await api('status'));
    }catch{ $('led').className='';text('state','重新连接'); }
    await delay(document.hidden?4000:850);
  }
}

// 帧号跟随会话. 分辨率切换或页面挂起后, 服务端会把漏掉的块一并发来.
function draw(buf,id){
  if(id!==state.id||!state.run)return;
  const view=new DataView(buf),u16=i=>view.getUint16(i,true);
  const w=u16(4),h=u16(6);
  if(!w||!h||w>2048||h>1536)throw Error('画面尺寸异常');
  if(screenEl.width!==w||screenEl.height!==h){screenEl.width=w;screenEl.height=h;}
  for(let p=8;p<buf.byteLength;){
    const x=u16(p),y=u16(p+2),a=u16(p+4),b=u16(p+6);p+=8;
    if(!a||!b||x+a>w||y+b>h)throw Error('增量画面越界');
    const pixels=new Uint8ClampedArray(buf,p,a*b*4);p+=pixels.length;
    for(let i=0;i<pixels.length;i+=4){
      const blue=pixels[i];pixels[i]=pixels[i+2];pixels[i+2]=blue;pixels[i+3]=255;
    }
    ctx.putImageData(new ImageData(pixels,a,b),x,y);
  }
  after=view.getUint32(0,true);frameID=id;
  $('cover').hidden=true;
}
async function pictures(){
  for(;;){
    if(!state.run||document.hidden){await delay(250);continue;}
    try{
      const r=await fetch('/api/frame?wait=1&id='+frameID+'&after='+after);
      if(r.status===200)draw(await r.arrayBuffer(),Number(r.headers.get('X-Session')));
      await delay(r.ok?4:200);
    }catch{after=0;await delay(400);}
  }
}
async function change(profile){
  if(menuBusy)return;
  const id=state.id,saving=profile==='save';
  if(state.run){
    const box=$('confirm');
    box.querySelector('h2').textContent=saving?'保存当前桌面并停止?':'结束当前会话?';
    box.querySelector('p').textContent=saving?'请先关闭正在传输数据的程序. 保存后会覆盖这个系统盘的旧快照.':'客机磁盘上的临时改动会丢弃. 请先保存需要保留的结果.';
    box.returnValue='no';box.showModal();
    await new Promise(ok=>box.addEventListener('close',ok,{once:true}));
    if(box.returnValue!=='yes')return;
  }
  menuBusy=true;warn('');setButtons();
  try{
    if(saving){
      text('save','正在写入快照…');
      update(await api('snapshot',{id}));
      profiles=await api('profiles');
      select('tcg','resume');
      text('note','快照已保存. 选择启动即可恢复桌面.');
    }else update(await api('boot',{id,profile}));
  }
  catch(e){warn(e);}
  finally{menuBusy=false;text('save','保存桌面快照并停止');setButtons();}
}
for(const el of document.querySelectorAll('[data-cpu]'))el.onclick=()=>select(el.dataset.cpu,picked()?.mode);
$('profile').onchange=setButtons;
$('boot').onclick=()=>change($('profile').value);
$('stop').onclick=()=>change('stop');
$('save').onclick=()=>change('save');
$('alternate').onclick=async()=>{
  const cpu=state.profile.cpu,mode=state.profile.mode==='coop'?'mandel':'coop';
  await change(cpu+'-'+mode);
  if(state.profile?.id===cpu+'-'+mode) select(cpu,mode);
};
$('other').onclick=async()=>{
  const next=state.profile.cpu==='pl'?'tcg':'pl',mode=state.profile.mode;
  await change(next+'-'+mode);
  if(state.profile?.id===next+'-'+mode)select(next,mode);
};
for(const id of ['serial','debug'])$(id).onclick=()=>{tab=id;showLog();$('log').scrollTop=$('log').scrollHeight;};

// 保持按下, 移动和释放的先后次序. 大幅度移动拆成 8042 能表示的相对距离.
async function send(...events){
  if(!state.run)return;
  queue.push(...events);
  if(sending)return;
  sending=true;
  try{
    while(queue.length){
      const combo=queue.findIndex(e=>e.kind==='combo');
      const batch=queue.splice(0,combo===0?1:combo>0?Math.min(combo,48):48);
      await api('input',{id:state.id,events:batch});
    }
  }catch(e){queue=[];warn(e);}
  finally{sending=false;}
}
// 发给打开弹窗时的客机. 发送过程中如果有人换了启动项, 后面的文字不会落到新系统里.
const typing=$('typing'),typed=$('typed'),enter=$('addEnter');
let typingID=0,writing=false;
function typeStatus(msg,error=false){
  $('typeResult').dataset.error=String(error);
  text('typeResult',msg);
}
function validate(){
  const bad=/[^\x20-\x7e\n\t]/.test(typed.value);
  typeStatus(bad?'只能输入英文键盘的字符, 换行和 Tab.':typed.value.length+' / 512',bad);
  $('typeSend').disabled=bad||!typed.value||writing;
  return !$('typeSend').disabled;
}
$('typeText').onclick=()=>{
  if(!state.run)return;
  typingID=state.id;
  enter.checked=false;
  validate();typing.showModal();typed.focus();
};
typing.oncancel=e=>{if(writing)e.preventDefault();};
typed.oninput=validate;
$('typeSend').onclick=async()=>{
  if(!validate())return;
  const id=typingID,value=typed.value+(enter.checked?'\n':'');
  writing=true;
  for(const el of [typed,enter,$('typeCancel'),$('typeSend')])el.disabled=true;
  let sent=0;
  try{
    await api('input',{id,events:[{kind:'reset'}]});
    while(sent<value.length){
      typeStatus('正在输入 '+sent+' / '+value.length);
      const code=value.slice(sent,sent+8);
      await api('input',{id,events:[{kind:'text',code}]});
      sent+=code.length;
    }
    typed.value='';typing.close();screenEl.focus({preventScroll:true});
  }catch(e){
    typeStatus('已发送 '+sent+' 个字符. '+e.message,true);
    typed.value=typed.value.slice(sent);
  }finally{
    writing=false;
    for(const el of [typed,enter,$('typeCancel'),$('typeSend')])el.disabled=false;
  }
};
function reset(){buttons=0;last=null;touch=null;send({kind:'reset'});}
for(const el of document.querySelectorAll('[data-key]')){
  el.onclick=()=>{
    screenEl.focus({preventScroll:true});
    send({kind:'combo',code:el.dataset.key});
  };
}
for(const [name,kind] of [['keydown','down'],['keyup','up']]){
  screenEl.addEventListener(name,e=>{
    if(!e.code||e.isComposing||e.code==='Unidentified')return;
    e.preventDefault();
    send({kind,code:e.code});
  });
}
screenEl.onblur=reset;
window.addEventListener('blur',reset);
screenEl.oncontextmenu=e=>e.preventDefault();
function move(dx,dy,b){
  dx=Math.round(dx);dy=Math.round(dy);
  if(!(dx||dy||b!==buttons))return;
  buttons=b;
  do{
    const x=Math.max(-127,Math.min(127,dx)),y=Math.max(-127,Math.min(127,dy));
    const prev=queue.at(-1);
    if(prev?.kind==='mouse'&&prev.buttons===b&&Math.abs(prev.x+x)<=127&&Math.abs(prev.y+y)<=127){
      prev.x+=x;prev.y+=y;
    }else send({kind:'mouse',x,y,buttons:b});
    dx-=x;dy-=y;
  }while(dx||dy);
}
screenEl.onpointerdown=e=>{
  screenEl.focus({preventScroll:true});
  if(!document.pointerLockElement)screenEl.setPointerCapture(e.pointerId);
  last=e;
  if(e.pointerType==='touch')touch=e;
  else move(0,0,e.buttons&7);
};
screenEl.onpointermove=e=>{
  if(e.pointerType==='touch'&&!touch)return;
  if(document.pointerLockElement===screenEl)move(e.movementX,e.movementY,e.buttons&7);
  else if(last){
    const scale=screenEl.width/screenEl.getBoundingClientRect().width;
    move((e.clientX-last.clientX)*scale,(e.clientY-last.clientY)*scale,touch?0:e.buttons&7);
  }
  last=e;
};
screenEl.onpointerup=e=>{
  if(touch&&Math.hypot(e.clientX-touch.clientX,e.clientY-touch.clientY)<8){
    move(0,0,e.timeStamp-touch.timeStamp>480?2:1);move(0,0,0);
  }else move(0,0,e.buttons&7);
  touch=null;last=e;
};
screenEl.onpointerleave=()=>{last=null;};
screenEl.onpointercancel=reset;
$('mouse').onclick=async()=>{
  try{screenEl.focus({preventScroll:true});await screenEl.requestPointerLock();}
  catch{warn('浏览器无法锁住指针, 仍可直接移动鼠标.');}
};
document.addEventListener('pointerlockchange',()=>{
  screenEl.classList.toggle('locked',!!document.pointerLockElement);reset();
});
$('fs').onclick=async()=>{
  try{await $('monitor').requestFullscreen();screenEl.focus({preventScroll:true});}
  catch{warn('这个浏览器不支持全屏.');}
};
if(navigator.maxTouchPoints)text('hint','在画面上滑动来移动鼠标, 轻点左键, 长按右键.');
refresh();pictures();
