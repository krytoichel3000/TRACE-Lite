'use strict';
const analyst=(()=>{
 const el=id=>document.getElementById(id);
 const box=el('aiResult'),status=el('aiLive'),confirm=el('aiConsent');
 let config={configured:false},active=null,upload=false,focus='risk',job=null,pending=null,dirty=false;
 let connecting=false;
 const themes=[
  ['legal',/при каких обстоятельствах|законн|легальн|невинов|обычн(ая|ый) (опер|плат)|альтернатив/],
  ['action',/рекоменд|документ|проверить|делать|дальше провер/],
  ['limits',/доказ|точност|уверен|винов|огранич|довер|мошенн/],
  ['scheme',/схем|гипотез|верси|транзит.*(?:или|поставщик)|поставщик.*транзит/],
  ['time',/врем|долго|длитель|когда|прошло|минут|секунд|интервал|часа|срок|во сколько/],
  ['memory',/медиан|необычн|обычн.*сумм|истори|раньше|впервые|новый получател|памят|memory|привычн|встречал/],
  ['network',/контрагент|(?:сколько|число|количество)\s+(?:(?:разных|уникальных|различных)\s+)?(?:отправител|получател)|связ|сосед|граф|network/],
  ['route',/(?:^|\s)кому(?:\s|[?]|$)|кто (?:получил|отправил|перев[её]л|получатель|отправитель)|на какой сч[её]т|куда|остал.*после первого перевода|разниц.*сумм/],
  ['flow',/дол[яю]|процент|сопостав|flow|транзит|ушло дальше|часть сумм|%/],
  ['route',/цепоч|путь|маршрут|посредник/],
  ['amount',/сумм|размер (?:перевода|платежа)|сколько (?:переве|поступи|заплати|денег|тенге|средств)/],
  ['risk',/балл|риск|причин|подозр|почему|объясн|оценк/],
 ];
 function topic(q){
  if(/(?:возраст|сколько лет|телефон|адрес|фамили|паспорт|имя владельца|кто владелец|где жив[её]т|курс валют|остаток на сч[её]те|баланс|комисси)/i.test(q))return 'unknown';
  const cited=q.toUpperCase().match(/\b(?:T\d{5,}|ACC\d+)\b/g)||[];
  const mode=themes.find(([,r])=>r.test(q.toLowerCase()))?.[0]||'unknown';
  const permitted=[active.transaction_id,active.sender_account,active.receiver_account].map(s=>s.toUpperCase());
  // IDs never leave the browser. Questions about other steps only refer to the selected route.
  if(['route','time','amount'].includes(mode)&&active.full){
   for(const i of trail()){
    const r=rows[i];permitted.push(...[r.transaction_id,r.sender_account,r.receiver_account].map(s=>s.toUpperCase()));
   }
  }
  return cited.some(id=>!permitted.includes(id))?'unknown':mode;
 }
 function settings(){
  el('aiStatus').textContent=config.verified?'Есть проверенный ответ Gemini в этой сессии.':config.configured?'Ключ доступен серверу. Подключение пока не подтверждено.':config.canConnect?'Работаем локально. Подключение Gemini необязательно.':'Автономный запуск. Для подключения Gemini используйте start.cmd.';
  el('aiConnect').hidden=!config.canConnect||config.configured||upload;
  el('aiConnect').disabled=connecting||!!job;
  el('aiGemini').hidden=!el('aiConnect').hidden;
  el('aiCheck').disabled=!config.configured||!!job;
  el('aiGemini').disabled=!config.configured||upload||!active?.full||!!job||dirty||focus==='unknown';
  el('aiHint').textContent=upload?'Загруженный файл · только локально':!active?.full?'Недостаточно данных для Gemini':
   !config.configured?'Внешний анализ выключен · ключ не задан':dirty?'Сначала получите локальный ответ на вопрос.':
   focus==='unknown'?'Тема не распознана · только локально':
   config.verified?'Связь с Gemini проверена · запросы только с согласия':'Отправка выключена · согласие на каждый запрос';
 }
 function clear(){
  active=null;job?.abort();job=null;pending=null;focus='risk';dirty=false;
  confirm.close();el('aiConfirm').checked=false;
  box.hidden=true;box.replaceChildren();status.textContent='';
  el('aiQuestion').hidden=true;el('aiAsk').setAttribute('aria-expanded','false');el('aiQuery').value='';
  el('aiPrivacy').hidden=true;el('aiSettings').setAttribute('aria-expanded','false');
  el('aiRef').textContent='';
  document.querySelectorAll('[data-focus]').forEach(b=>b.setAttribute('aria-pressed','false'));
 }
 function select(row,uploaded){
  clear();active=row;upload=uploaded;
  if(row)el('aiRef').textContent=(row.transaction_id||'Строка без ID')+' · решение принимает аналитик';
  settings();
 }
 function node(parent,tag,text='',cls=''){
  const n=document.createElement(tag);n.textContent=text;n.className=cls;parent.append(n);return n;
 }
 function cents(raw){
  const value=String(raw);
  const small=value.match(/^(\d)(?:\.(\d+))?[eE]-(\d+)$/);
  if(small)return '0,'+'0'.repeat(Number(small[3])-1)+small[1]+(small[2]||'');
  const [units,fraction]=value.split('.');
  return units.replace(/\B(?=(\d{3})+(?!\d))/g,'\u202f')+(fraction?','+fraction:'');
 }
 function difference(a,b){
  // Decimal subtraction without rounding the source amounts to whole tenge.
  const parts=[a,b].map(v=>cents(v).replace(/\s/g,'').split(','));
  const digits=Math.max(...parts.map(p=>(p[1]||'').length));
  const [x,y]=parts.map(([i,f=''])=>BigInt(i+f.padEnd(digits,'0')));
  const s=String(x>=y?x-y:y-x).padStart(digits+1,'0');
  return digits?cents(s.slice(0,-digits)+'.'+s.slice(-digits)):cents(s);
 }
 function questionAnswer(data){
  if(el('aiQuestion').hidden)return data.answer;
  const q=el('aiQuery').value.toLowerCase(),steps=data.steps;
  const cited=q.toUpperCase().match(/\bT\d{5,}\b/g)||[];
  if(data.focus==='unknown'){
   if(/комисси/.test(q))return 'В данных нет отдельного поля комиссии. Разница сумм двух переводов не доказывает списание комиссии.';
   if(/возраст|сколько лет/.test(q))return 'Возраст человека в выписке не указан. Срок существования счёта не показывает возраст владельца.';
   if(/баланс|остаток на сч/.test(q))return 'В выписке нет начального баланса. Остаток на счёте определить нельзя.';
   if(cited.some(id=>!rows.some(row=>String(row.transaction_id).toUpperCase()===id)))return 'Указанный ID не найден в этой выписке.';
   return data.answer;
  }
  if(data.focus==='limits'&&/мошенн|винов|доказ/.test(q))return 'По выписке нельзя установить факт мошенничества. '+data.limits;
  if(data.focus==='scheme'&&/транзит/.test(q))return data.hypothesis;
  if(cited.length>2)return 'Укажите один перевод или два шага текущего маршрута.';
  const target=id=>steps.find(s=>s.transaction_id.toUpperCase()===id)||
    (active.transaction_id.toUpperCase()===id?active:null);
  const row=cited.length?target(cited[0]):active;
  if(!row)return 'Выберите указанный перевод в таблице операций.';
  if(data.focus==='amount'&&cited.length===1&&row!==active)return 'Сумма перевода '+row.transaction_id+' — '+cents(row.amount)+'. '+row.sender_account+' → '+row.receiver_account+'.';
  if(data.focus==='route'&&/кому|кто (?:получ|отправ|перев)|на какой сч[её]т|куда|откуда/.test(q)){
   const i=steps.findIndex(s=>s.transaction_id===row.transaction_id);
   const next=i<0?null:steps[i+1];
   return row.transaction_id+' · '+row.sender_account+' → '+row.receiver_account+' · '+cents(row.amount)+'. '+
    (next?'Следующий перевод в возможной цепочке — '+next.transaction_id+' на счёт '+next.receiver_account+'.':'В выбранном маршруте следующего шага нет.');
  }
  if(data.focus==='route'&&/сколько|число|количество/.test(q)&&/перевод|операци|транзакци|шаг/.test(q))
   return steps.length?'Переводов в выбранной цепочке — '+steps.length+'. '+data.summary:data.summary;
  if(data.focus==='flow'&&/сколько денег|какую сумму|сколько средств/.test(q)){
   const i=steps.findIndex(s=>s.transaction_id===row.transaction_id);
   const next=i<0?null:steps[i+1];
   return next?'Следующий перевод '+next.transaction_id+' — '+cents(next.amount)+'. '+data.answer:'Следующий перевод по маршруту не установлен. '+data.answer;
  }
  if((data.focus==='route'&&/остал|разниц/.test(q))||(data.focus==='amount'&&cited.length===2)){
   if(cited.length===1)return 'Для сравнения укажите ID двух переводов из выбранной цепочки.';
   const pair=cited.length===2?cited.map(target):steps.slice(0,2);
   if(!pair[0]||!pair[1]||pair[0]===pair[1])return 'Для сравнения нужны два разных перевода в одной цепочке.';
   const [a,b]=pair;
   return 'Разница сумм '+a.transaction_id+' и '+b.transaction_id+' — '+difference(a.amount,b.amount)+'. Остаток на счёте неизвестен.';
  }
  if(!['route','time'].includes(data.focus))return data.answer;
  if(cited.length===1&&data.focus==='time'){
   const one=data.steps.find(s=>s.transaction_id.toUpperCase()===cited[0]);
   if(one)return 'Время перевода '+one.transaction_id+' — '+one.timestamp+'. '+data.summary;
  }
  if(data.focus==='time'&&cited.length===0&&/перв.*последн/.test(q)&&steps.length>1)
   return 'От '+steps[0].transaction_id+' до '+steps.at(-1).transaction_id+' прошло '+elapsed(steps.reduce((n,s)=>n+(s.seconds||0),0))+'.';
  if(cited.length!==2||data.focus!=='time')return data.answer;
  const positions=cited.map(s=>data.steps.findIndex(step=>step.transaction_id.toUpperCase()===s));
  if(positions.includes(-1)||positions[0]===positions[1])return 'Для сравнения нужны два разных перевода в выбранной цепочке.';
  const start=Math.min(...positions),end=Math.max(...positions);
  let seconds=0;
  for(const step of data.steps.slice(start+1,end+1))seconds+=step.seconds;
  return 'От '+data.steps[start].transaction_id+' до '+data.steps[end].transaction_id+
   ' прошло '+elapsed(seconds)+'. Это интервал между выбранными строками возможного маршрута.';
 }
 function show(data){
  box.replaceChildren();box.hidden=false;
  const gem=data.source==='gemini';
  const source=gem?'Gemini · числа из TRACE':'Локальный анализ';
  const title=node(box,'div','','aiSourceRow');
  node(title,'strong',source,gem?'aiSource gem':'aiSource');
  if(data.lead&&data.focus!=='unknown')node(title,'span','В фокусе · '+data.lead);
  const hide=node(title,'button','Свернуть','aiHide');hide.id='aiHide';
  hide.onclick=()=>{box.hidden=true;status.textContent='';el('aiAsk').focus({preventScroll:true})};
  if(data.notice&&!data.insufficient)node(box,'p',data.notice,'aiNote');
  if(data.insufficient){node(box,'p',data.answer);node(box,'p',data.decision,'aiNote');return}
  const names={legal:'Законное объяснение',scheme:'Гипотеза',action:'Рекомендуемая проверка',limits:'Ограничения',route:'Возможный маршрут',time:'Время переводов',risk:'Оценка TRACE',report:'Заключение',amount:'Сравнение сумм',memory:'История отправителя',network:'Связи счетов',flow:'Движение средств',unknown:'Уточните вопрос'};
  const section=(parent,label,text,style='')=>{node(parent,'h3',label);node(parent,'p',text,style)};
  section(box,names[data.focus]||'Факты по выписке',questionAnswer(data),'aiAnswer');
  if(data.focus==='unknown'){
   node(box,'p','По другому переводу откройте его карточку. Для сравнения времени укажите два ID из текущей цепочки.','aiNote');
   return;
  }
  const report=data.focus==='report',risk=data.focus==='risk',route=['route','time'].includes(data.focus);
  const lines=['TRACE AI Analyst · '+data.id,source,data.notice,data.score,
    'Основания оценки',...data.reasons.map(x=>'• '+x),'Показатели TRACE',...data.facts,
    'Возможный маршрут',data.summary,...data.steps.map(s=>[s.transaction_id,s.timestamp,s.sender_account+' → '+s.receiver_account,cents(s.amount)].join('  ·  ')),
    'Гипотеза',data.hypothesis,'Законное объяснение',data.alternative,'Рекомендуемая проверка',data.check,
    'Ограничения',data.limits,data.decision].filter(Boolean);
  function reasons(parent){
   node(parent,'h3','Основания оценки');
   const list=node(parent,'ul','','aiReasons');
   for(const reason of data.reasons)node(list,'li',reason);
  }
  function steps(parent){
   if(!route)section(parent,'Возможный маршрут',data.summary);
   if(!data.steps.length)return;
   const list=node(parent,'ol','','aiSteps');
   for(const step of data.steps){
    const n=node(list,'li','',step.transaction_id===data.id?'current':'');
    node(n,'b',step.transaction_id);node(n,'time',step.timestamp);
    node(n,'span',step.sender_account+' → '+step.receiver_account);node(n,'strong',cents(step.amount));
   }
  }
  if(risk||report)reasons(box);
  if(route)steps(box);
  if(risk||report||data.focus==='scheme'||data.focus==='legal'){
   const pair=node(box,'div','','aiPair');
   if(data.focus!=='scheme')section(node(pair,'div'),'Гипотеза',data.hypothesis);
   if(data.focus!=='legal')section(node(pair,'div'),'Законное объяснение',data.alternative);
  }
  if(data.focus!=='action')section(box,'Рекомендуемая проверка',data.check);
  const details=node(box,'details','','aiMore');
  details.open=report;
  node(details,'summary',report?'Показатели и маршрут':'Показать основания и детали');
  if(!risk&&!report){
   node(details,'p',data.score);
   reasons(details);
  }
  node(details,'h3','Проверенные показатели');
  data.facts.filter(s=>s!==data.answer).forEach(s=>node(details,'p',s,'aiFact'));
  if(!route)steps(details);
  if(!risk&&!report&&!['scheme','legal'].includes(data.focus)){
   section(details,'Гипотеза',data.hypothesis);
   section(details,'Законное объяснение',data.alternative);
  }
  if(data.focus!=='limits')section(details,'Ограничения',data.limits);
  node(box,'p',data.decision,'aiNote');
  const dl=node(box,'button','Скачать заключение · TXT','primary');
  dl.id='aiDownload';
  dl.onclick=()=>{
   const url=URL.createObjectURL(new Blob(['\uFEFF'+lines.join('\r\n\r\n')],{type:'text/plain;charset=utf-8'}));
   const link=document.createElement('a');link.href=url;link.download='TRACE-report.txt';link.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
  };
 }
 async function run(kind,external=false){
  if(!active)return;
  job?.abort();
  const task=new AbortController();job=task;const current=selection,identity=active,check=kind==='check';
  if(!check){
   focus=kind;dirty=false;box.hidden=true;box.replaceChildren();
   document.querySelectorAll('[data-focus]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.focus===kind)));
  }
  settings();
  status.textContent=check?'Проверяем Gemini на искусственном примере…':external?'Ожидаем проверяемый ответ Gemini…':'Сверяем данные локально…';
  const headers={'X-Trace-Action':'analyst'};
  if(external)headers['X-Trace-Consent']='one-free-tier-request';
  if(!check)Object.assign(headers,{'X-Trace-Mode':external?'external':'local','X-Trace-Input':upload?'upload':'demo',
    'X-Trace-Focus':kind,'X-Index':String(current),'X-Path':el('chains').value||'-1','X-Incomplete':dataset.errors?'1':'0'});
  const timer=setTimeout(()=>task.abort(),external?22000:90000);
  try{
   const res=await fetch(check?'/ai/check':'/ai/analyst',{method:'POST',headers,body:!check&&upload?statement:null,signal:task.signal});
   const data=await res.json();
   if(job!==task||identity!==active)return;
   if(!res.ok){status.textContent=data.error||'Проверка не завершена.';return}
   if(check){
    config.verified=data.ok===true;status.textContent=config.verified?'Gemini ответил. Проверка пройдена на искусственном примере.':'Ответ не подтверждён.';return;
   }
   if(!data.insufficient&&(data.id!==active.transaction_id||data.risk!==active.risk_score)){
    status.textContent='Данные не совпали с карточкой. Обновите выписку.';return;
   }
   if(data.source==='gemini')config.verified=true;
   status.textContent='';show(data);
  }catch{
   if(job===task){
    if(external&&!check){
     await run(kind,false);
     if(identity===active&&!job)status.textContent='Подключение не подтверждено. Повторной отправки в Google не было.';
    }else status.textContent='Ответ сервера не получен. Проверьте локальное приложение.';
   }
  }finally{
   clearTimeout(timer);if(job===task){job=null;settings()}
  }
 }
 function askConsent(kind){
  if(job||!config.configured||(!active?.full&&kind!=='check')||(upload&&kind!=='check'))return;
  if(dirty&&kind!=='check')return;
  pending=kind;el('aiConfirm').checked=false;el('aiSend').disabled=true;
  const labels={risk:'причины оценки',route:'цепочка',report:'заключение',memory:'история',network:'связи',flow:'путь средств',legal:'альтернатива',action:'проверка',scheme:'гипотеза',limits:'ограничения',amount:'сумма',time:'время'};
  el('aiScope').textContent=kind==='check'?'Будут отправлены категории одного искусственного примера. Выписка не используется.':
    'Тема — '+labels[kind]+'. Отправим категорию темы, диапазоны баллов и доли, тип маршрута, разнообразие отправителей и наличие истории. Без ID, дат, точных сумм и текста вопроса.';
  confirm.showModal();
 }
 el('aiSettings').onclick=()=>{const p=el('aiPrivacy');p.hidden=!p.hidden;el('aiSettings').setAttribute('aria-expanded',String(!p.hidden))};
 el('aiConfirm').onchange=()=>{el('aiSend').disabled=!el('aiConfirm').checked};
 el('aiCancel').onclick=()=>{pending=null;confirm.close()};
 confirm.oncancel=()=>{pending=null};
 el('aiSend').onclick=()=>{
  if(!el('aiConfirm').checked||!pending)return;
  const mode=pending;pending=null;confirm.close();el('aiConfirm').checked=false;run(mode,true);
 };
 el('aiConnect').onclick=async()=>{
  if(connecting||upload||!config.canConnect||config.configured)return;
  connecting=true;settings();
  status.textContent='В отдельном окне TRACE подтвердите проверку или выберите «Только локально».';
  try{
   const res=await fetch('/ai/connect',{method:'POST',headers:{'X-Trace-Action':'analyst'}});
   const data=await res.json();
   if(!res.ok){status.textContent=data.error||'Доступен локальный режим.';return}
   Object.assign(config,data);
   status.textContent=data.verified?'Gemini подключён. Каждая отправка требует подтверждения.':
    data.configured?'Ключ доступен. Проверьте подключение.':'Продолжаем локально.';
  }catch{
   status.textContent='Не удалось подключить Gemini. Локальный анализ доступен.';
  }finally{connecting=false;settings()}
 };
 el('aiGemini').onclick=()=>askConsent(focus);
 el('aiCheck').onclick=()=>askConsent('check');
 el('aiAsk').onclick=()=>{
  const form=el('aiQuestion');form.hidden=!form.hidden;
  el('aiAsk').setAttribute('aria-expanded',String(!form.hidden));if(!form.hidden)el('aiQuery').focus();
 };
 el('aiQuery').oninput=()=>{
  if(job){job.abort();job=null;status.textContent=''}
  dirty=!!el('aiQuery').value.trim();
  if(dirty){box.hidden=true;box.replaceChildren()}
  settings();
 };
 el('aiExamples').onclick=e=>{
  const option=e.target.closest('[data-question]');if(!option||job)return;
  el('aiQuery').value=option.dataset.question;el('aiQuestion').requestSubmit();
 };
 el('aiQuestion').onsubmit=e=>{
  e.preventDefault();const q=el('aiQuery').value.trim();
  if(!q){status.textContent='Введите вопрос о выбранном переводе.';return}
  run(topic(q));
 };
 document.querySelectorAll('[data-focus]').forEach(b=>b.onclick=()=>{
  el('aiQuestion').hidden=true;el('aiAsk').setAttribute('aria-expanded','false');
  el('aiQuery').value='';run(b.dataset.focus);
 });
 fetch('/ai/status',{cache:'no-store'}).then(r=>r.json()).then(s=>{config=s;settings()}).catch(()=>settings());
 return {select,clear};
})();
