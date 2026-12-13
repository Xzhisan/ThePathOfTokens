const { chromium } = require('playwright');
const { pathToFileURL } = require('node:url');
const path=require('node:path');
const fs = require('node:fs');
const assert=require('node:assert/strict');
const H=path.resolve(__dirname,'..');
const samples=JSON.parse(fs.readFileSync(path.join(H,'fixtures/demo.json'),'utf8'));
const dest=path.join(H,'proof');
fs.mkdirSync(dest,{recursive:true});
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME?{executablePath:process.env.CHROME}:{}),headless:true,
   args:['--disable-background-networking','--disable-sync','--no-first-run']});
 try{
  const context=await browser.newContext({reducedMotion:'reduce',colorScheme:'dark',offline:true,locale:'zh-CN'});
  const events=[],p=await context.newPage();
  await context.route(/^https?:/,r=>{events.push(r.request().url());return r.abort()});
  p.on('pageerror',e=>events.push(e.message));
  p.on('console',m=>{if(m.type()==='error')events.push(m.text())});
  await p.goto(pathToFileURL(path.join(H,'build/Herdr.html')).href);
  await p.waitForSelector('#rank .row',{timeout:4000});
  async function shot(name){
   await p.evaluate(()=>document.fonts.ready);
   await p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r()))));
   const tall=await p.evaluate(()=>document.documentElement.scrollHeight>innerHeight+1);
   await p.screenshot({path:path.join(dest,name+'.png'),fullPage:tall,animations:'disabled'});
  }
  async function check(name){
   const check=await p.evaluate(()=>{
    let errors=[];
    const diff=document.documentElement.scrollWidth-innerWidth;
    if(diff>1)errors.push('page overflow '+diff);
    for(const el of document.querySelectorAll('button:not(.bar),.panel,.headsum,.fig,.label,.tool-top,.comparison strong,.filters,h1,h2,.exact,.amount,.tick,.sectionhead,.rowtext,.workspace,dialog,.breakdown,.rank')){
     if(!el.clientWidth)continue;
     let x=el.scrollWidth-el.clientWidth;
     if(x>2)errors.push((el.id||el.className||el.nodeName)+' overflows '+x);
    }
    return {errors,realHeight:document.documentElement.scrollHeight}
   });
   if(check.errors.length)events.push([name,check.errors]);
   return check.realHeight;
  }
  const sizes=[[320,640],[375,812],[390,844],[466,678],[486,424],[600,850],[621,850],[640,920],[669,951],[768,1024],[801,640],[834,1040],[951,669],[970,780],[971,780],[1100,850],[1440,900]];
  for(const [width,height] of sizes){
   await p.setViewportSize({width,height});
   const h=await check(width);
   if([320,466,486,621,669,801,951,971,1100].includes(width))await shot('daily-'+width);
   console.log('layout',width,height,'content',h);
  }
  await p.locator('#rank .row').first().click();await shot('seat');await p.keyboard.press('Escape');
  const isVisible=await p.locator('#detail').isVisible();assert.equal(isVisible,false);
  const sum=rows=>rows.reduce((n,r)=>n+r.tokens,0);
  const verify=async(days,space='',tool='')=>{
    const row=days.flatMap(d=>d.linked).filter(r=>(!space||r.space===space)&&(!tool||r.tool===tool));
    const tokens=sum(row);
    const denom=days.reduce((n,d)=>n+d.total,0);
    assert.equal(await p.locator('#exact').textContent(),tokens.toLocaleString('en-US')+' Token');
    assert.equal(await p.locator('#grand').getAttribute('title'),denom.toLocaleString('en-US')+' Token');
    assert.equal(await p.locator('#other').getAttribute('title'),(denom-tokens).toLocaleString('en-US')+' Token');
    assert.equal(await p.locator('.row').count(),new Set(row.map(x=>x.space+'|'+x.pane)).size);
    const rows=await p.locator('.row').evaluateAll(buttons=>buttons.map(x=>Number(x.getAttribute('aria-label').split('，').pop().split(' ')[0].replaceAll(',',''))));
    assert.equal(rows.reduce((a,b)=>a+b,0),tokens);assert.deepEqual(rows,[...rows].sort((a,b)=>b-a));
  };
  let states=0;
  for(const [width,height] of [[320,640],[390,844],[466,678],[621,850],[669,951],[801,640],[951,669],[1100,850]]){
    await p.setViewportSize({width,height});await p.selectOption('#case','daily');
    const data=samples.cases.daily.days;
    await verify(data.slice(-7)); states++;
    if(width===951||width===669){
     assert.ok(await p.locator('#rank .row').last().evaluate(el=>el.getBoundingClientRect().bottom<=innerHeight));
     assert.ok(await p.locator('.tools').evaluate(el=>el.getBoundingClientRect().bottom<=innerHeight));
    }
    await p.click('[data-range="30"]');await verify(data);
    await check(width+'m');states++;
    await p.selectOption('#space','工程工作室');await verify(data,'工程工作室');await check(width+'w');states++;
    await p.click('[data-tool=codex]');await verify(data,'工程工作室','codex');await check(width+'tool');states++;
    await p.click('[data-date="2026-12-10"]');await verify(data.filter(x=>x.day==='2026-12-10'),'工程工作室','codex');
    await check(width+'d');states++;
    await p.click('#reset');await verify(data);states++;
    await p.click('[data-range="1"]');await verify(data.slice(-1));await check(width+'today');states++;
    await p.click('[data-range="7"]');await p.click('.row:has(.seat:text-is("P7"))');await check(width+'seat');states++;
    assert.equal(await p.locator('dialog .legendrow').count(),2);
    if(width===466)await shot('details-466');
    await p.keyboard.press('Escape');assert.equal(await p.locator('#detail').isVisible(),false);
    await p.click('#help');await check(width+'math');states++;
    assert.ok((await p.locator('#body').innerText()).includes('120 秒'));await p.click('#dismiss');
    await p.selectOption('#case','handoff');await verify(samples.cases.handoff.days);await check(width+'handoff');states++;
    assert.equal(await p.locator('#pct').innerText(),'40.0%');
    await p.click('#audit');await check(width+'audit');states++;
    assert.equal(await p.locator('.breakdown').count(),6);
    if(width===669)await shot('handoff-669');
    await p.click('#dismiss');
    await p.selectOption('#case','first');await check(width+'first');states++;
    assert.equal(await p.locator('#pct').innerText(),'—');assert.equal(await p.locator('#grand').innerText(),'45.0 万');
    await p.selectOption('#case','empty');await check(width+'empty');states++;
    assert.equal(await p.locator('#grand').innerText(),'—');assert.equal(await p.locator('#rank .row').count(),0);
    assert.equal(await p.locator('#plot button:enabled').count(),0);
    if(width===466)await shot('empty-466');
  }
  await p.selectOption('#case','daily');await p.setViewportSize({width:951,height:669});
  await p.evaluate(()=>window.scrollTo(0,0));await p.mouse.move(1,1);await shot('wide-check');
  assert.equal(await p.evaluate(()=>Object.keys(localStorage).length+Object.keys(sessionStorage).length),0);
  console.log('PASS',states,'scenario + interaction assertions. No network, no browser storage');
  assert.deepEqual(events,[]);
  console.log('PASS '+sizes.length+' layouts');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
