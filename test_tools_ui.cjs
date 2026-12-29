const {chromium}=require('playwright-core'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const [folder,url,dest,file,stage]=process.argv.slice(2);
(async()=>{
 const b=await chromium.launch({executablePath:process.env.TRACE_TEST_BROWSER||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true,args:['--disable-background-networking','--disable-component-update','--no-first-run']});
 try{
 const ctx=await b.newContext({acceptDownloads:true,locale:'ru-RU',viewport:{width:1440,height:980}}),p=await ctx.newPage(),errors=[];
 p.setDefaultTimeout(65000);p.on('pageerror',e=>errors.push(e.message));
 await p.route('**/*',route=>{const u=route.request().url();if(u.startsWith(url+'/')||u.startsWith('blob:'))return route.continue();errors.push(u);return route.abort()});
 const shot=async (name,sel)=>p.locator(sel).screenshot({path:path.join(dest,name+'.png')});
 const load=async f=>{const res=p.waitForResponse(r=>r.url().endsWith('/review'));await p.setInputFiles('#file',f);assert.equal((await res).status(),200);await p.locator('#workspace').waitFor()};
 const select=async id=>{await p.fill('#search',id);await p.locator('tbody .idlink').first().click()};
 const account=async key=>p.locator('#parties [data-account="'+key+'"]').click();
 const save=async selector=>{const done=p.waitForEvent('download');await p.click(selector);const d=await done;await d.saveAs(path.join(dest,d.suggestedFilename()));return fs.readFileSync(await d.path(),'utf8')};
 await p.goto(url);await p.locator('#workspace').waitFor();await load(file);await select('T000552');
 const original=await p.evaluate(()=>JSON.stringify(dataset));
 const source=fs.readFileSync(file,'utf8').trim().split(/\r?\n/).slice(1).map(line=>line.split(','));
 for(const key of ['ACC0054','ACC0141']){
  await account(key);const csv=await save('#report');assert.equal(csv.charCodeAt(0),65279);
  const body=csv.trim().split('\r\n').slice(1).map(s=>s.slice(1,-1).split('","').map(v=>v.replace(/""/g,'"')));
  const expected=source.filter(r=>[r[2],r[3]].includes(key));
  const scores=await p.evaluate(()=>Object.fromEntries(rows.map(r=>[r.transaction_id,[String(r.risk_score),r.reasons.join(' | ')]])));
  assert.deepEqual(body,expected.map(([id,t,s,r,v])=>[key,id,t,s===key?'исходящий':'входящий',v,...scores[id],s===key?r:s]));
  console.log(key,body.length,'rows match original CSV, scores and reasons');
  if(key==='ACC0054')await shot('10-report','#modal');
  await p.click('#close');
 }

 await account('ACC0054');await p.click('#community');
 const info=await p.evaluate(()=>{const c=partition.byId.get('ACC0054');return {members:c.members,total:c.total,ids:c.ids,parts:partition.parts.length}});
 const own=source.map((r,i)=>info.members.includes(r[2])&&info.members.includes(r[3])?i:-1).filter(i=>i>=0);
 assert.deepEqual(info.ids.slice().sort((a,b)=>a-b),own);
 assert.equal(+info.total,own.reduce((acc,i)=>acc+Number(source[i][4]),0));
 assert.equal(await p.locator('.members button').count(),info.members.length);
 assert.ok((await p.locator('.transfer').first().innerText()).includes('→'));
 console.log('ACC0054 group',info.members.length,'members',own.length,'internal',info.total,info.parts,'groups including isolates');
 await shot('11-community','#modal');
 if(own.length>5){await p.click('#nextGroup');await p.click('#prevGroup')}
 await p.click('#backAccount');assert.equal(await p.locator('#accountTitle').innerText(),'ACC0054');await p.click('#close');


 await p.fill('#search','');
 const route=await p.locator('#chains option').filter({hasText:'T000552'}).first().getAttribute('value');
 await p.selectOption('#chains',route);
 const pathIDs=['T000552','T000554','T000555','T000556','T000558'];
 assert.deepEqual(await p.locator('.step b').allTextContents(),pathIDs);
 assert.match(await p.locator('.timeHead').innerText(),/1 ч 23 мин 08 с/);
 assert.match(await p.locator('.timeHead').innerText(),/94,58%/);
 assert.match(await p.locator('.step').nth(1).innerText(),/16 мин 05 с/);
 for(const [j,id] of pathIDs.entries()){
   await p.locator('.step').nth(j).click();
   assert.ok((await p.locator('#title').innerText()).startsWith(id));
   assert.equal(await p.locator('#graph [aria-current="step"]').getAttribute('data-jump'),String(source.findIndex(r=>r[0]===id)));
   assert.equal(await p.locator('#chains').inputValue(),route);
   if(j===1)await shot('12-timeline','.visual');
 }
 await p.selectOption('#chains',route==='0'?'1':'0');
 const other=await p.locator('.step b').allTextContents();
 assert.ok(other.length>=2);assert.notDeepEqual(other,pathIDs);
 const interval=await p.evaluate(()=>chronology(rows,tracked).total);
 const clock=id=>Date.parse(source.find(r=>r[0]===id)[1].replace(' ','T')+'Z');
 assert.equal(interval,(clock(other.at(-1))-clock(other[0]))/1000);
 console.log('Timeline, all selected arrows, second route',other,interval);
 await p.selectOption('#chains',route);


 const state=()=>p.evaluate(()=>JSON.stringify([dataset.rows.filter(r=>r.lab_pick).map(r=>r.transaction_id),selection,tracked,indices,document.getElementById('title').textContent,document.getElementById('risk').textContent,document.getElementById('why').textContent]));
 const frozen=await state();
 const compare=async amount=>{
   const direct=fs.readFileSync(file,'utf8').replace(/(T000552,[^,\r\n]+,[^,]+,[^,]+,)683000,/,(_,prefix)=>prefix+amount+',');
   const expected=(await (await ctx.request.post(url+'/review',{data:Buffer.from(direct)})).json()).rows.find(r=>r.transaction_id==='T000552');
   await p.fill('#simAmount',amount);
   const wait=p.waitForResponse(r=>r.url().endsWith('/simulate'));
   await p.click('#runSim');const response=await wait;
   const actual=await response.json();assert.equal(response.status(),200);
   for(const k of Object.keys(actual))assert.deepEqual(actual[k],expected[k]);
   await p.locator('#revised li').first().waitFor();
   assert.deepEqual(await p.locator('#revised li').allTextContents(),expected.reasons);
   assert.match(await p.locator('#simDelta').innerText(),new RegExp('98 → '+actual.risk_score));
   console.log('Full simulation verified',actual);
 };
 await p.click('#whatIf');
 for(const s of ['','-1','0','12345678901234567','1e6','1.000000000']){
   await p.fill('#simAmount',s);await p.click('#runSim');
   assert.match(await p.locator('#simStatus').innerText(),/положительная/);
   assert.equal(await p.locator('#revised').innerText(),'');
 }
 await compare('20000');await shot('13-simulation','#scenario');await p.click('#cancelSim');
 assert.equal(await state(),frozen);
 await p.click('#whatIf');await p.fill('#simAmount','762.5');
 const hold=async route=>{await new Promise(r=>setTimeout(r,500));await route.abort().catch(()=>{})};
 await p.route('**/simulate',hold);
 await p.click('#runSim');await p.click('#cancelSim');await p.unroute('**/simulate',hold);
 await p.click('#whatIf');assert.equal(await p.locator('#revised').innerText(),'');await p.keyboard.press('Escape');
 assert.equal(await state(),frozen);

 assert.equal(await p.evaluate(()=>JSON.stringify(dataset))===original,true);
 assert.equal(await save('#download'),fs.readFileSync(path.join(folder,'results.csv'),'utf8'));

 const synth=async lines=>load({name:'sample.csv',mimeType:'text/csv',buffer:Buffer.from('transaction_id,timestamp,sender_account,receiver_account,amount\n'+lines.map(([a,b],i)=>'X'+i+',2026-01-01 00:0'+i+':00,'+a+','+b+',23').join('\n'))});
 await synth(['AB']);
 await p.click('#whatIf');await p.fill('#simAmount','123,40');
 const fresh=p.waitForResponse(r=>r.url().endsWith('/simulate'));await p.click('#runSim');
 const answer=await (await fresh).json();assert.equal(answer.transaction_id,'X0');assert.equal(Number(answer.amount),123.4);
 await p.locator('#revised li').first().waitFor();await p.click('#cancelSim');
 assert.equal(await p.evaluate(()=>rows[0].amount),'23');
 await p.setViewportSize({width:390,height:844});
 await p.click('#whatIf');
 assert.ok(await p.locator('#scenario').evaluate(el=>el.scrollWidth<=el.clientWidth));await p.click('#cancelSim');
 await p.setViewportSize({width:1440,height:980});assert.match(await p.locator('#timeline').innerText(),/Один перевод/);
 await synth(['AB','BC','CA','DE','EF','FD','CD','GG']);
 await select('X0');await account('A');await p.click('#community');
 assert.deepEqual(await p.locator('.members [data-account]').evaluateAll(ns=>ns.map(e=>e.dataset.account)),['A','B','C']);
 assert.equal(await p.locator('#groupSum').innerText(),'69');await p.click('#close');
 await select('X7');await p.locator('#parties [data-account="G"]').first().click();await p.click('#community');
 assert.match(await p.locator('#profile').innerText(),/не найдено сообщества/);await p.click('#close');

 await p.click('#example');await p.locator('#source').filter({hasText:'Демо'}).waitFor();
 await select('T000552');await p.click('#whatIf');await compare('685000');await p.click('#cancelSim');
 assert.equal(await save('#download'),fs.readFileSync(path.join(folder,'results.csv'),'utf8'));
 assert.deepEqual(errors,[]);console.log(stage,'OK, no external requests or page errors');
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});