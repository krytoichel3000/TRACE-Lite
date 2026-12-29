// Optional headless checks. Run only against a separate, local test server WITHOUT a key.
const {chromium}=require('playwright-core'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const [folder,url,dest,file]=process.argv.slice(2);
if(!/^http:\/\/127\.0\.0\.1:\d+$/.test(url))throw Error('Use a local test server.');
const keyless=async()=>{const status=await (await fetch(url+'/ai/status')).json();assert.equal(status.configured,false);assert.equal(status.verified,false)};
(async()=>{
 await keyless();
 fs.mkdirSync(dest,{recursive:true});
 const b=await chromium.launch({executablePath:process.env.TRACE_TEST_BROWSER||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true,args:['--disable-background-networking','--disable-component-update','--no-first-run']});
 const checks=[],external=[],calls=[],errors=[];
 try{
  const ctx=await b.newContext({acceptDownloads:true,locale:'ru-RU',viewport:{width:1440,height:980}});
  const p=await ctx.newPage();
  const el=s=>p.locator(s),txt=s=>el(s).innerText(),click=s=>el(s).click();
  const shot=async(name,selector='#analyst')=>el(selector).screenshot({path:path.join(dest,name+'.png')});
  const readout=()=>p.evaluate(()=>JSON.stringify([dataset.csv,dataset.accounts,dataset.paths,dataset.rows.map(r=>[r.transaction_id,r.risk_score,r.lab_pick])]));
  const action=async sel=>{const r=p.waitForResponse(r=>r.url().endsWith('/ai/analyst'));await click(sel);const response=await r;assert.equal(response.status(),200);await el('#aiResult').waitFor();return response.json()};
  const choose=async id=>{await p.fill('#search',id);await click('tbody .idlink');await el('#title').filter({hasText:id}).waitFor()};
  const form=async text=>{if(await el('#aiQuestion').isHidden())await click('#aiAsk');await p.fill('#aiQuery',text);return action('#aiQuestion .primary')};
  const upload=async obj=>{
   const r=p.waitForResponse(r=>r.url().endsWith('/review'));await p.setInputFiles('#file',obj);
   assert.equal((await r).status(),200);await el('#workspace').waitFor();
  };
  const desktop=async name=>{await el('#analyst').evaluate(n=>n.scrollIntoView({block:'center'}));await p.screenshot({path:path.join(dest,name+'.png')})};
  const view=async(w,h)=>{await p.setViewportSize({width:w,height:h});assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'viewport overflow '+w)};
  p.setDefaultTimeout(65000);p.on('pageerror',e=>errors.push(e.message));
  p.on('console',m=>{if(m.type()==='error'&&m.text().includes('Content Security Policy'))errors.push(m.text())});
  let allowFakeSettings=false;
  await p.route('**/*',async route=>{
   const r=route.request(),u=r.url();
   if(u.startsWith('blob:'))return route.continue();
   if(!u.startsWith(url+'/')){external.push(new URL(u).origin);return route.abort()}
   if(u.endsWith('/ai/status')&&allowFakeSettings)return route.fulfill({json:{configured:true,verified:false,model:'gemini-3.5-flash-lite'}});
   if(u.includes('/ai/')&&r.method()==='POST'){
    const h=r.headers(),text=JSON.stringify([u,h,r.postData()||'']);
    if(text.includes('QUESTION_MARKER'))errors.push('Arbitrary question text was sent');
    calls.push([u.slice(url.length),h['x-trace-mode'],h['x-trace-consent'],h['x-trace-focus'],r.postDataBuffer()?.length||0]);
   }
   return route.continue();
  });
  await p.goto(url);await el('#workspace').waitFor();await choose('T000552');
  assert.equal(calls.length,0);assert.ok(await el('#aiGemini').isDisabled());
  await click('#aiSettings');assert.ok(await el('#aiCheck').isDisabled());await click('#aiSettings');
  checks.push('No automatic API call and no key in settings');
  const original=await readout();
  await desktop('ai-overview');
  let d=await action('[data-focus="risk"]');
  assert.equal(d.id,'T000552');assert.equal(d.risk,98);assert.equal(d.source,'local');
  assert.match(await txt('#aiResult'),/Локальный анализ/);assert.match(await txt('#aiResult'),/98\/100/);
  await shot('ai-short');await click('.aiMore summary');
  for(const fact of ['Flow','Network','Memory','Гипотеза','Законное объяснение','проверка','аналитик'])assert.ok((await txt('#aiResult')).includes(fact),fact);
  await shot('ai-risk');checks.push('Risk, Flow, Network, Memory, hypothesis, alternative, human decision');
  d=await action('[data-focus="route"]');
  assert.equal(d.steps.length,5);assert.equal(d.steps[1].seconds,965);assert.match(d.summary,/94,58%/);assert.match(d.summary,/1 ч 23 мин 08 с/);
  for(const id of ['T000552','T000554','T000555','T000556','T000558'])assert.match(await txt('#aiResult'),new RegExp(id));
  await shot('ai-route');checks.push('Five-step path, times and first ratio');
  d=await action('[data-focus="report"]');
  const wait=p.waitForEvent('download');await click('#aiDownload');const dl=await wait;
  assert.equal(dl.suggestedFilename(),'TRACE-report.txt');
  const report=fs.readFileSync(await dl.path(),'utf8');
  assert.ok(report.includes(d.hypothesis)&&report.includes(d.alternative)&&report.includes(d.check)&&report.includes('T000552')&&report.includes('98/100'));
  await dl.saveAs(path.join(dest,'sample-report.txt'));checks.push('Full UTF-8 report downloaded');
  for(const [q,expected] of [['Какая доля ушла дальше?','flow'],['Сколько времени прошло?','time'],['Какие документы проверить?','action'],['Есть ли законное объяснение?','legal'],['Получатель встречался раньше?','memory'],['Что видно по связям?','network'],['Какая возможная схема?','scheme'],['Какой прогноз погоды?','unknown'],['Сколько лет получателю?','unknown'],['Когда произошёл перевод?','time'],['Почему T000001?','unknown'],['Сколько составляет сумма?','amount']]){
   const ans=await form(q+' QUESTION_MARKER');assert.equal(ans.focus,expected,q);assert.equal(ans.source,'local');
   if(expected==='unknown')assert.match(ans.answer,/недостаточно/);
  }
  await form('Во сколько был перевод T000554?');
  assert.match(await txt('.aiAnswer'),/19:30:33/);
  await form('Сколько времени прошло от T000554 до T000556?');
  assert.match(await txt('.aiAnswer'),/38 мин 48 с/);
  for(const [q,expected] of [
   ['Кому ушли деньги?',/ACC0054 → ACC0141/],
   ['Сумма перевода T000554?',/T000554.*646\s000/],
   ['Сколько денег ушло дальше?',/646\s000.*94,58%/],
   ['Сколько было переводов в цепочке?',/цепочке — 5/],
   ['Сколько разных отправителей у получателя?',/ACC0141 разных отправителей — 1\./],
   ['Сколько времени прошло между первым и последним переводом?',/T000552.*T000558.*1 ч 23 мин 08 с/],
   ['Это точно мошенничество?',/нельзя установить факт/],
   ['Какая сумма осталась после первого перевода?',/37\s000.*Остаток на счёте неизвестен/],
   ['Сравни суммы T000555 и T000554',/17\s400/],
   ['Какой размер комиссии?',/нет отдельного поля комиссии/],
   ['Сколько лет получателю?',/Возраст человека.*не указан/],
   ['Была ли транзакция T999999?',/ID не найден/]
  ]){
   await form(q+' QUESTION_MARKER');assert.match(await txt('.aiAnswer'),expected,q);
  }
  await form('Это транзит или оплата поставщику?');
  assert.match(await txt('#aiResult'),/поставщиками/);
  await p.selectOption('#chains','9');
  const outside=await form('Сумма перевода T000558?');
  assert.equal(outside.focus,'unknown');
  await choose('T000552');
  if(await el('#aiQuestion').isHidden())await click('#aiAsk');
  checks.push('Route-specific amounts, counterparties and justified refusals');
  await action('#aiExamples [data-question*="раньше"]');await shot('ai-question');
  assert.match(await txt('.aiAnswer'),/Истории мало/);
  assert.match(await txt('#aiResult'),/длинной историей/);
  for(const [width,height] of [[1024,768],[390,844],[320,740]]){
   await view(width,height);await shot('ai-'+width);
   await action('[data-focus="route"]');await shot('ai-route-'+width);await form('Получатель встречался раньше?');
   assert.ok(await el('#analyst').evaluate(n=>n.scrollWidth<=n.clientWidth),'analyst overflow '+width);
  }
  await view(1440,980);checks.push('Questions categorized locally and three smaller viewports checked');
  // Delayed local answer must never appear in another card.
  let unlock;
  const gate=new Promise(resolve=>{unlock=resolve});
  let announce;
  const received=new Promise(resolve=>{announce=resolve});
  const delayed=async route=>{announce();await gate;await route.abort().catch(()=>{})};
  await p.route('**/ai/analyst',delayed);
  await click('[data-focus="risk"]');await received;
  await choose('T000001');unlock();await p.unroute('**/ai/analyst',delayed);assert.ok(await el('#aiResult').isHidden());assert.equal(await el('#aiQuery').inputValue(),'');
  assert.equal(await readout(),original);assert.ok(calls.every(c=>c[1]==='local'&&!c[2]&&!c[4]));
  checks.push('Changing operation clears report, outputs preserved');
  // Force only the status chip into "configured" on a keyless test server.
  // It is impossible for this test to obtain a live provider response.
  allowFakeSettings=true;await p.reload();await el('#workspace').waitFor();await choose('T000552');
  await action('[data-focus="risk"]');assert.ok(await el('#aiGemini').isEnabled());
  await click('#aiAsk');await p.fill('#aiQuery','Новый вопрос с личной записью QUESTION_MARKER');
  assert.equal(await el('#aiGemini').isDisabled(),true);await p.fill('#aiQuery','');await click('#aiAsk');
  const requests=calls.length;
  await click('#aiGemini');assert.ok(await el('#aiSend').isDisabled());await shot('ai-consent','#aiConsent');
  await click('#aiConfirm');await click('#aiCancel');assert.equal(calls.length,requests);
  await click('#aiGemini');assert.equal(await el('#aiConfirm').isChecked(),false);await click('#aiConfirm');
  const failed=await action('#aiSend');assert.equal(failed.source,'local');assert.match(failed.notice,/Ключ не задан/);
  assert.equal(calls.length,requests+1);assert.equal(calls.at(-1)[2],'one-free-tier-request');assert.equal(calls.at(-1)[4],0);
  await click('#aiGemini');assert.equal(await el('#aiConfirm').isChecked(),false);await p.keyboard.press('Escape');
  await click('#aiSettings');await click('#aiCheck');await click('#aiConfirm');
  const waitCheck=p.waitForResponse(r=>r.url().endsWith('/ai/check'));await click('#aiSend');
  assert.equal((await waitCheck).status(),400);await el('#aiLive').filter({hasText:'Ключ'}).waitFor();
  checks.push('Mocked status only. Explicit consent, cancel, reset, keyless fallback, connection check');
  await upload(file);await choose('T000552');assert.ok(await el('#aiGemini').isDisabled());
  const statement=await action('[data-focus="report"]');assert.equal(statement.risk,98);assert.equal(statement.source,'local');
  assert.equal(calls.at(-1)[1],'local');assert.equal(calls.at(-1)[2],undefined);
  assert.equal(await readout(),original);
  await p.check('#incomplete');await upload({name:'partial.csv',mimeType:'text/csv',buffer:Buffer.from('transaction_id,timestamp,sender_account,receiver_account,amount\nX,2026-01-01 12:00,A,,30\n')});
  const partial=await action('[data-focus="risk"]');
  assert.ok(partial.insufficient);assert.ok(await el('#aiGemini').isDisabled());
  assert.equal(await el('#aiDownload').count(),0);
  checks.push('Uploaded file remains local; no fabrication on incomplete records');
  assert.deepEqual(errors,[]);assert.deepEqual(external,[]);await keyless();
  const info={browser:b.version(),checks,calls,external,errors,realGeminiTests:0};
  fs.writeFileSync(path.join(dest,'analyst-ui.json'),JSON.stringify(info,null,2));
  console.log('OK',checks.length,'groups, no external traffic');
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
