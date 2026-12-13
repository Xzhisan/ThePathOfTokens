'use strict';
const $=id=>document.getElementById(id);
const data=JSON.parse($('example').textContent), anchor=data.anchor;
const providers={codex:'Codex',anti:'Antigravity',claude:'Claude Code'};
const tools=Object.keys(providers), keyName={codex:'Codex',anti:'Antigravity',claude:'Claude'};
const state={scenario:'daily',range:7,space:'',tool:'',day:''};
const fmt=n=>n.toLocaleString('en-US');
const unit=n=>n>=1e8?[(n/1e8).toFixed(2),'亿']:n>=1e4?[(n/1e4).toFixed(1),'万']:[fmt(n),''];
const short=n=>unit(n).join(' ').trim();
const pct=(n,t)=>!t?'—':n===t?'100%':n===0?'0%':n*100/t<0.1?'&lt;0.1%':n*100/t>99.95?'&gt;99.9%':(n*100/t).toFixed(1)+'%';
const add=(arr,field='tokens')=>arr.reduce((s,x)=>s+x[field],0);
const esc=s=>String(s).replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
const iso=(d,delta=0)=>new Date(Date.parse(d+'T00:00:00Z')+delta*86400000).toISOString().slice(0,10);
const date=(d,year=false)=>d.slice(year?0:5).replaceAll('-','.');
const seatsKey=r=>r.space+'|'+r.pane;
const dayMap=()=>new Map(data.cases[state.scenario].days.map(x=>[x.day,x]));
const selected=r=>(!state.space||state.space===r.space)&&(!state.tool||state.tool===r.tool);
const hasSpace=r=>!state.space||state.space===r.space;
const overlap=(from,to)=>data.cases[state.scenario].days.filter(d=>d.day>=from&&d.day<=to);
let current;
function setup(){
 let mark='';
 for(let r=0;r<3;r++)for(let c=0;c<5;c++){
   const shade=['#654937','#ff9850','#ffd089','#ac6138'][(c*3+r*2+Math.floor(c/2))%4];
   mark+=`<circle cx="${3+c*7}" cy="${3+r*6}" r="2.35" fill="${shade}"/>`;
 }
 [6,10,7,13,10].forEach((h,c)=>{mark+=`<rect x="${.8+c*7}" width="4.6" height="${h}" y="${32-h}" rx="1.2" fill="${c===4?'#ffd089':'#ff9850'}"/>`});
 $('brand').innerHTML=mark;
 $('case').addEventListener('change',e=>{
  Object.assign(state,{scenario:e.target.value,tool:'',space:'',day:'',range:e.target.value==='daily'?7:1});
  spaces();render();
 });
 $('space').addEventListener('change',e=>{state.space=e.target.value;state.tool='';render()});
 $('periods').addEventListener('click',e=>{
  const b=e.target.closest('button');if(!b)return;
  state.range=Number(b.dataset.range);state.day='';render();
 });
 $('tools').addEventListener('click',e=>{
  const b=e.target.closest('button[data-tool]');if(!b)return;
  const id=b.dataset.tool;state.tool=state.tool===id?'':id;render();
  $('tools').querySelector(`[data-tool="${id}"]`)?.focus({preventScroll:true});
 });
 $('rank').addEventListener('click',e=>{
  const b=e.target.closest('[data-seat]');if(b)seatDetail(current.ranking[Number(b.dataset.seat)]);
 });
 $('plot').addEventListener('click',e=>{
  const b=e.target.closest('[data-date]');if(!b || b.disabled)return;
  const picked=b.dataset.date;
  state.day=state.day===picked?'':picked;
  render();$('plot').querySelector(`[data-date="${picked}"]`)?.focus({preventScroll:true});
 });
 $('plot').addEventListener('pointerleave',()=>readout());
 $('plot').addEventListener('focusout',()=>readout());
 $('dismiss').onclick=()=>$('detail').close();
 $('detail').addEventListener('click',e=>{
  if(e.target===$('detail')){
   const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)$('detail').close();
  }
 });
 $('explain').onclick=$('help').onclick=help;
 spaces();render();
}
function spaces(){
 const keys=[...new Set(data.cases[state.scenario].days.flatMap(d=>d.linked.map(x=>x.space)))].sort((a,b)=>a.localeCompare(b,'zh-CN'));
 $('space').innerHTML='<option value="">全部工作室</option>'+keys.map(x=>`<option value="${esc(x)}">${esc(x)}</option>`).join('');
 $('space').disabled=keys.length===0;$('space').value=state.space;
}
function summarize(){
 const from=state.day||iso(anchor,1-state.range),to=state.day||anchor;
 const days=overlap(from,to),every=days.flatMap(d=>d.linked);
 const summarized=every.filter(selected), linked=add(summarized), total=add(days,'total');
 const toolData=tools.map(tool=>({tool,tokens:add(every.filter(r=>hasSpace(r)&&r.tool===tool))}));
 const perSeat=new Map();
 for(const r of summarized){
  const key=seatsKey(r);
  if(!perSeat.has(key))perSeat.set(key,{space:r.space,pane:r.pane,byTool:{},tokens:0});
  const p=perSeat.get(key);p.tokens+=r.tokens;p.byTool[r.tool]=(p.byTool[r.tool]||0)+r.tokens;
 }
 const ranking=Array.from(perSeat.values()).sort((a,b)=>b.tokens-a.tokens || a.space.localeCompare(b.space,'zh-CN') || parseInt(a.pane.slice(1))-parseInt(b.pane.slice(1)));
 return {from,to,days,toolData,ranking,linked,total,allLinked:add(every)};
}
function render(){
 current=summarize();
 const {from,to,linked,ranking,total,days}=current;
 const filtered=!!(state.space||state.tool);
 const show=days.length>0;
 const noEvidence=state.scenario==='first'||!show;
 const unitParts=unit(linked);
 $('dates').textContent=(from===to?date(to,true):date(from,true)+' – '+date(to))+'  ·  UTC+8';
 document.querySelectorAll('[data-range]').forEach(b=>b.setAttribute('aria-pressed',String(+b.dataset.range===state.range&&!state.day)));
 $('active').hidden=!(filtered||state.day);
 if(!$('active').hidden){
  $('active').innerHTML='<span>'+[state.day?date(state.day,true):'',esc(state.space),providers[state.tool]].filter(Boolean).join('  ·  ')+'</span><button id="reset">清除筛选 ×</button>';
  $('reset').onclick=()=>{state.tool=state.space=state.day='';$('space').value='';render()};
 }
 const notes={
  handoff:'同一会话从 P1 交给 P2。重叠和断线期间的消耗留在总量里。',first:'只有一次会话记录。等同一工位再次出现后，再关联这段时间里的新增用量。',
  empty:'当前没有本机计量记录，暂时无法计算工位占比。'};
 $('alert').hidden=state.scenario==='daily';
 if(!$('alert').hidden){
  $('alert').innerHTML=`<span>${notes[state.scenario]}</span>${state.scenario==='handoff'?'<button id="audit">核对明细 ›</button>':''}`;
  if($('audit'))$('audit').onclick=audit;
 }
 $('sumtitle').textContent=filtered?'所选关联用量':'Herdr 关联用量';
 $('amount').innerHTML=noEvidence?'—':unitParts[0]+(unitParts[1]?`<span>${unitParts[1]}</span>`:'');
 $('exact').textContent=!show?'暂无计量记录':noEvidence?'等待连续记录':fmt(linked)+' Token';
 $('grand').textContent=show?short(total):'—';
 $('other').textContent=noEvidence?'—':short(total-linked);
 $('otherLabel').textContent=filtered?'其余及未选':'其余用量';
 $('seats').textContent=noEvidence?'—':String(ranking.length);
 $('grand').title=show?fmt(total)+' Token':'';$('other').title=noEvidence?'':fmt(total-linked)+' Token';
 $('pct').innerHTML=noEvidence?'—':pct(linked,total);
 $('progress').setAttribute('stroke-dasharray',`${total&&!noEvidence?(linked/total*100):0} 100`);
 $('donut').setAttribute('aria-label',noEvidence?'尚不能计算占比':'占当期 TPT 总量 '+$('pct').textContent);
 trend();toolList();ranks();
}
function trend(){
 const n=state.range===30?30:7, map=dayMap();
 const history=Array.from({length:n},(_,i)=>{const d=iso(anchor,i+1-n);
  const v=map.get(d);return {day:d,total:v?.total||0,tokens:v?add(v.linked.filter(selected)):0,present:!!v};});
 const max=Math.max(...history.map(d=>d.total),1);
 const granularity=Math.ceil(max/4/10**Math.max(0,Math.floor(Math.log10(max))-1))*10**Math.max(0,Math.floor(Math.log10(max))-1)*4;
 $('trendtitle').textContent='近 '+n+' 天用量';
 $('plot').className=n===30?'dense':'';
 $('plot').innerHTML=history.map((d,i)=>{
  const tick=n===7||[0,7,14,21,29].includes(i)?date(d.day):'';
  const text=date(d.day)+' '+(d.present?(state.scenario==='first'?'待关联':'关联 '+fmt(d.tokens))+'，总量 '+fmt(d.total):'暂无记录');
  return `<button class="bar" data-date="${d.day}" aria-label="${text}" aria-pressed="${state.day===d.day||(!state.day&&state.range===1&&d.day===anchor)}" ${d.present?'':'disabled'}>
   <span class="column"><span class="stack" style="height:${d.total/granularity*100}%"><span class="fill" style="height:${d.total?d.tokens/d.total*100:0}%"></span></span></span>
   <span class="tick">${tick}</span></button>`;
 }).join('');
 $('plot').querySelectorAll('.bar').forEach((b,i)=>{b.onpointerenter=b.onfocus=()=>readout(history[i])});
 readout();
}
function readout(value){
 if(value){
  $('readout').innerHTML='<strong>'+date(value.day)+'</strong><span>'+(value.present?((state.scenario==='first'?'待关联':'关联 '+short(value.tokens))+' · 总量 '+short(value.total)):'暂无记录')+'</span>';
 }else{
  const text=state.scenario==='empty'?'暂无可选日期':state.day?'再点选中日期返回原时段':'点选柱形查看单日';
  $('readout').innerHTML='<span>'+text+'</span><span>单位 · Token</span>';
 }
}
function toolList(){
 const total=add(current.toolData),has=total>0;
 $('toolaction').innerHTML=state.tool?'<button id="resetTool">全部工具</button>':has?'点选工具筛选':'';
 if($('resetTool'))$('resetTool').onclick=()=>{state.tool='';render()};
 $('tools').innerHTML=current.toolData.map(({tool,tokens})=>`<button class="tool" data-tool="${tool}" aria-label="${providers[tool]} ${fmt(tokens)} Token" aria-pressed="${state.tool===tool}" style="--color:var(--${tool})"
  ${!tokens&&state.tool!==tool?'disabled':''}><span class="tool-top"><i></i>${providers[tool]}</span>
  <strong>${has?short(tokens):'—'}</strong>
  <span class="track"><span style="width:${total?tokens/total*100:0}%"></span></span></button>`).join('');
}
function stack(byTool,base){
 return '<span class="track">'+tools.filter(t=>byTool[t]).map(t=>`<span style="--color:var(--${t});width:${byTool[t]/base*100}%"></span>`).join('')+'</span>';
}
function ranks(){
 const {ranking,linked}=current;
 $('rankcaption').textContent=ranking.length?ranking.length+' 个工位 · 占关联用量':'';
 if(!ranking.length){
  const empty=state.scenario==='first'?['等待下一次观察','之前的用量继续留在 TPT 总量中。']:state.scenario==='empty'?['还没有工位记录','有会话关联和用量记录后，这里会显示工位排行。']:['没有匹配的记录','请切换工作室、工具或日期。'];
  $('rank').innerHTML=`<div class="empty"><h3>${empty[0]}</h3><p>${empty[1]}</p></div>`;return;
 }
 $('rank').innerHTML=ranking.map((r,i)=>{
  const names=Object.keys(r.byTool),toolLabel=names.length===1?keyName[names[0]]:names.length+' 种工具';
  return `<button class="row" data-seat="${i}" aria-label="查看 ${esc(r.space)} ${r.pane}，${fmt(r.tokens)} Token">
  <span class="seat">${r.pane}</span>
  <span class="rowtext"><span class="label"><b>${esc(r.space)}</b><small>${toolLabel}</small></span>${stack(r.byTool,ranking[0].tokens)}</span>
  <span class="fig"><strong>${short(r.tokens)}</strong><span>${pct(r.tokens,linked)}</span></span>
  <svg class="icon go"><use href="#arrow"/></svg></button>`;
 }).join('');
}
function dialog(heading,html){
 $('dialog-title').textContent=heading;$('body').innerHTML=html;$('detail').showModal();$('detail').scrollTop=0;
}
function seatDetail(item){
 const matched=current.days.map(d=>({day:d.day,tokens:add(d.linked.filter(r=>selected(r)&&seatsKey(r)===seatsKey(item)))})).filter(d=>d.tokens);
 const adays=matched.length, top=matched.slice().sort((a,b)=>b.tokens-a.tokens)[0];
 const sect=tools.filter(t=>item.byTool[t]).sort((a,b)=>item.byTool[b]-item.byTool[a]).map(t=>
  `<div class="legendrow"><span style="--color:var(--${t})"><i></i>${providers[t]}</span><strong>${fmt(item.byTool[t])} · ${pct(item.byTool[t],item.tokens)}</strong></div>`).join('');
 dialog(item.pane+' · '+item.space,`<h3>${$('dates').textContent}</h3>
 <div class="bignum">${fmt(item.tokens)} <small>Token</small></div>
 <p>占所选关联用量 ${pct(item.tokens,current.linked)}，占全部用量 ${pct(item.tokens,current.total)}。</p>
 ${stack(item.byTool,item.tokens)}${sect}
 <h3>工位活跃情况</h3>
 <p>共 ${adays} 个活跃日。${date(top.day,true)} 用量最高，达到 ${fmt(top.tokens)} Token。</p>
 <h3>计入方式</h3><p>只统计这个工作室中 ${item.pane} 连续关联的用量。工位切换工具时，各工具分开列出。</p>`);
}
function audit(){
 const rows=[['12:59:30','接入前的历史','10,000',false],['13:00:30','P1 正常计量','20,000',true],
 ['13:01:30','P1、P2 同时打开','30,000',false],['13:02:40','P3 独立计量','60,000',true],
 ['13:03:30','交接后归到 P2','40,000',true],['13:04:30','观察中断','50,000',false]];
 dialog('交接明细 · 模拟数据',
 `<p class="summaryline">以下为当天全部工位的模拟用量。绿色表示已关联，灰色保留在其余用量中。</p>
 <h3>12 月 14 日 · UTC+8</h3>`+
 rows.map(([time,note,n,ok])=>`<div class="breakdown"><time>${time}</time><span>${note}</span>${ok?'<b>'+n+'</b>':'<span style="flex:none;color:var(--muted)">'+n+'</span>'}</div>`).join('')+
 '<h3>核对结果</h3><p>关联 12 万，未关联 9 万，另有其他工具使用 9 万，TPT 总量为 30 万。P1 的 2 万重复上报过一次，仅保留一笔。</p>');
}
function help(){
 const {total,linked,allLinked}=current;
 dialog('统计口径',`<h3>按工位查看已有用量</h3><p>Herdr 负责管理工位。消耗来自原工具的 Token 计量，关联后不再向 TPT 总量叠加。</p>
 <h3>什么情况下会关联</h3>
 <p>两次观察间隔不超过 120 秒，工作室、工位、终端、工具和会话标识均一致，才把这段时间内的新增用量归到该工位。120 秒为原型的试验值。</p>
 <h3>哪些用量保留在其余部分</h3>
 <p>接入前、断线、同会话多工位、换位期间及缺少标识的用量都不强行分配。同一会话若在 Herdr 外也被操作，暂时无法区分实际发起端。</p>
 <h3>当前时段</h3>
 ${state.scenario==='empty'?'<p>暂无记录。</p>':state.scenario==='first'?'<p>只有单次关联，无法确认工位用量。TPT 已计量 '+fmt(total)+' Token。</p>':
 `<div class="legendrow"><span>所选工位与工具</span><strong>${fmt(linked)}</strong></div>
 <div class="legendrow"><span>未选的关联用量</span><strong>${fmt(allLinked-linked)}</strong></div>
 <div class="legendrow"><span>未关联到 Herdr</span><strong>${fmt(total-allLinked)}</strong></div>
 <div class="legendrow"><span>TPT 总量</span><strong>${fmt(total)}</strong></div>`}
 <h3>隔离原型</h3><p>全部为虚构样本。原型中的「今日」固定为 2026 年 12 月 14 日，按 UTC+8 划分日期。页面不连接本机 Herdr、正式版或 iCloud。</p>`);
}
setup();
