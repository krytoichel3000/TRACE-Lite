'use strict';
const $=id=>document.getElementById(id);
const fmt=v=>v==null||v===''?'—':Number(v).toLocaleString('ru-RU',{maximumFractionDigits:8});
const risk=v=>v>=70?'high':v>=40?'med':'low';
const color=v=>({high:'#bc334f',med:'#b46a08',low:'#087861'}[risk(v)]);
const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const pill=(v,label='')=>v==null?'<span class="pill none">н/д</span>':'<span class="pill '+risk(v)+'">'+v+esc(label)+'</span>';
const acct=id=>!id?'нет ID':'<button class="idlink" data-account="'+esc(id)+'">'+esc(id)+'</button>';
const duration=s=>s<60?fmt(Math.round(s))+' с':s<3600?fmt(Math.round(s/60))+' мин':fmt(Math.round(s/360)/10)+' ч';
let statement=null,calculation=null,partition=null,queueOnly=false,dataset,rows=[],accounts,selection,indices=[],descending=true,page=0,view='route',tab='flow',tracked,seq=0;
const per=12;
function save(name,text){
 const url=URL.createObjectURL(new Blob([text],{type:'text/csv;charset=utf-8'}));
 const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
}
async function openData(file){
 const id=++seq;
 analyst.clear();
 stopSimulation();statement=null;
 if($('modal').open)$('modal').close();
 $('status').textContent='Проверяем переводы и восстанавливаем связи…';$('download').disabled=true;$('workspace').hidden=true;
 try{
  const body=file&&file.size<=12*1024*1024?new Blob([await file.arrayBuffer()]):file;
  if(id!==seq)return;
  const res=await fetch(file?'/review':'/demo',file?{method:'POST',headers:{'X-Incomplete':$('incomplete').checked?'1':'0'},body}:{}),d=await res.json();
  if(id!==seq)return;
  if(!res.ok)throw Error(d.error||'Не удалось прочитать CSV.');
  statement=body;dataset=d;rows=d.rows;partition=null;queueOnly=false;$('queue').setAttribute('aria-pressed','false');$('insight').open=false;statusLine();accounts=new Map(d.accounts.map(a=>[a.id,a]));
  $('source').textContent=file?file.name:'Демо · transactions.csv';
  $('counts').innerHTML=[['Операций',rows.length],['Счетов',accounts.size],[d.cash===rows.length?'Общая сумма':'Сумма · '+d.cash+' строк',d.total],['Высокий риск',d.alerts],['Цепочек',d.paths.length]].map(([k,v],i)=>'<div class="stat '+(i===3?'alert':'')+'">'+k+'<b>'+(i===2?exact(v)+' '+esc(d.unit):fmt(v))+'</b></div>').join('');
  $('chains').innerHTML='<option value="">Выбрать цепочку</option>'+d.paths.map((p,i)=>'<option value="'+i+'">№ '+(i+1)+' · '+esc(rows[p[0]].transaction_id)+' → '+esc(rows[p.at(-1)].transaction_id)+'</option>').join('');
  $('search').value=$('filter').value='';tab='flow';view='route';descending=true;page=0;tracked=null;
  indices=rows.map((_,i)=>i).sort((a,b)=>rows[b].internal-rows[a].internal);
  selection=indices[0];update();
  $('workspace').hidden=false;$('download').disabled=!d.csv;
  $('status').textContent=Array.from(new Set(d.warnings||[])).join(' · ');
 }catch(e){if(id===seq)$('status').textContent=e.message;}
}
function update(){
 const s=$('search').value.toLowerCase().trim(),f=$('filter').value;
 indices=rows.map((_,i)=>i).filter(i=>{
  const r=rows[i];return (!queueOnly||r.lab_pick)&&(!f||r.level===f)&&[r.transaction_id,r.sender_account,r.receiver_account].some(k=>k.toLowerCase().includes(s));
 }).sort((a,b)=>(descending?-1:1)*(rows[a].internal-rows[b].internal));
 page=0;selection=indices[0];tracked=null;$('chains').value='';list();card();
}
function list(){
 $('found').textContent=fmt(indices.length);$('sort').textContent=descending?'Риск ↓':'Риск ↑';
 $('rows').innerHTML=indices.slice(page*per,page*per+per).map(i=>{
  const r=rows[i];
  return '<tr data-row="'+i+'" class="'+(i===selection?'selected':'')+'"><td><button data-row="'+i+'" class="idlink">'+esc(r.transaction_id||("Строка "+r.line))+'</button><small>'+esc(r.sender_account||'нет ID')+' → '+esc(r.receiver_account||'нет ID')+'</small>'+(queueOnly?'<small>Ранг v12 · '+fmt(r.rank_lab)+'</small>':'')+'</td><td>'+exact(r.amount)+'</td><td>'+pill(r.risk_score)+'</td></tr>';
 }).join('')||'<tr><td colspan="3">Совпадений нет</td></tr>';
 $('page').textContent=(indices.length?page+1:0)+' / '+Math.ceil(indices.length/per);
 $('prev').disabled=!page;$('next').disabled=(page+1)*per>=indices.length;
}
function choose(i,path=null){
 if(!indices.includes(i)){queueOnly=false;statusLine();$('search').value=$('filter').value='';update();}
 selection=i;tracked=path;page=Math.floor(indices.indexOf(i)/per);
 if(!path)$('chains').value='';
 if($('modal').open)$('modal').close();list();card();
}
function card(){
 analyst.select(rows[selection],!!statement);
 const r=rows[selection];document.querySelector('.case').hidden=!r;if(!r)return;
 $('title').innerHTML=esc(r.transaction_id||("Строка "+r.line))+' <small>· '+esc(r.timestamp)+'</small>';
 $('whatIf').disabled=!dataset.csv||r.risk_score==null;
 $('whatIf').textContent=$('whatIf').disabled?'Симуляция доступна для полной выписки без ошибок':'Что изменится, если изменить сумму?';
 $('risk').innerHTML=pill(r.risk_score,' · '+r.level);
 $('parties').innerHTML=acct(r.sender_account)+' → '+acct(r.receiver_account)+'<strong>'+exact(r.amount)+'</strong>';
 $('why').innerHTML=r.reasons.map(s=>'<li>'+esc(s)+'</li>').join('');
 $('other').textContent='Возможное объяснение. '+r.alternative;
 $('verify').textContent=r.check;
 $('method').textContent=!r.full?r.method:'До уточнения '+r.legacy+' из 100 · Совместный сигнал '+fmt(r.joint)+' · Внутренний рейтинг '+r.internal.toFixed(5)+'. Границы уровня сохраняются.';
 insights(r);analysis();graph();
}
function analysis(){
 const r=rows[selection];if(!r)return;
 for(const btn of $('tabs').children){
  let k=btn.dataset.tab;btn.classList.toggle('active',k===tab);btn.querySelector('b').textContent=r[k]==null?'—':fmt(Math.round(r[k]));
 }
 if(!r.full){$('analysis').innerHTML='<div class="meta">'+esc(r.choice)+' '+esc(r.faults.join('. '))+'</div>';return;}
 const receiver=accounts.get(r.receiver_account);
 const role=receiver.sent===0?'получатель':receiver.sent>receiver.received?'преимущественно отправитель':'есть входящие и исходящие платежи';
 const blocks={
  flow:[[['Из прошлых входящих',fmt(r.before)+'%'],['Переведено дальше',fmt(r.after)+'%'],['Удержание',r.after?duration(r.wait):'нет связи']],
    (r.link_count?'Уверенность в связях '+fmt(r.confidence)+'%. Получателей дальше '+r.split+'. Источников суммы '+r.mix+'. ':'Нет подтверждений транзита за сутки. ')+(r.rejoin?'Есть повторное объединение. ':'')+'Источник средств требует проверки.'],
  network:[[['Отправителей',r.senders],['В одной серии',r.sync],['Сходство окружения',fmt(r.similarity)+'%']],
    'Получатель — '+role+'. В сообществе по общим отправителям ещё '+r.neighbors+' счетов. Баланс входа и выхода '+fmt(r.bridge)+'%. Соседство само по себе не подтверждает нарушение.'],
  memory:[[['Ранее у отправителя',r.history],['Медиана',r.history?fmt(r.median):'нет истории'],['За прошлые сутки',r.recent]],
    (r.history?(r.new?'Новый получатель. ':'Контрагент уже встречался. '):'Истории отправителя недостаточно. ')+(r.location?'Новый город. ':'')+'Изменение доли входящих '+fmt(Math.round(r.role*100))+' п. п. Учитывается до 32 прошлых операций за 30 дней.']};
 const [metrics,desc]=blocks[tab];
 $('analysis').innerHTML='<div class="metrics">'+metrics.map(([k,v])=>'<div><span>'+k+'</span><b>'+v+'</b></div>').join('')+'</div><div class="meta">'+esc(desc)+'</div>';
}
function trail(){
 if(tracked)return tracked;
 const path=[selection];
 for(let depth=0;depth<6;depth++){
  const up=rows[path[0]].links.find(l=>l.direction==='in'),down=rows[path.at(-1)].links.find(l=>l.direction==='out');
  if(!up&&!down)break;
  if(up&&(!down||up.amount>=down.amount))path.unshift(up.index);else path.push(down.index);
 }
 return path;
}
function graph(){
 const r=rows[selection];if(!r)return;
 for(const k of ['one','two','route'])$(k).classList.toggle('active',view===k);
 $('timeline').replaceChildren();
 if(!r.paired){$('graph').innerHTML='';$('caption').textContent='Для стрелки нужны два известных счёта. Отсутствующий ID не заменяется узлом.';$('links').innerHTML='';return;}
 let ids=[],pos=new Map(),w=700,h=178,total=0;
 if(view==='route'){
  ids=drawTimeline(trail());const names=[rows[ids[0]].sender_account,...ids.map(i=>rows[i].receiver_account)];
  w=Math.max(650,148*(names.length-1)+120);
  names.forEach((a,k)=>pos.set(k,[60+(w-120)*k/(names.length-1),83,a]));
 }else{
  const nodes=new Set([r.sender_account,r.receiver_account]);ids=[selection];
  for(let depth=0;depth<(view==='one'?1:2);depth++){
   const more=rows.map((_,i)=>i).filter(i=>rows[i].paired&&!ids.includes(i)&&(nodes.has(rows[i].sender_account)||nodes.has(rows[i].receiver_account)))
        .sort((a,b)=>rows[b].internal-rows[a].internal);
   total+=more.length;
   const spare=view==='two'&&!depth?3:9-ids.length;
   for(const i of more.slice(0,spare)){ids.push(i);nodes.add(rows[i].sender_account);nodes.add(rows[i].receiver_account);}
  }
  h=370;const a=[...nodes];a.forEach((name,j)=>{const t=2*Math.PI*j/a.length;pos.set(name,[350+267*Math.cos(t),174+132*Math.sin(t),name]);});
 }
 let svg='<svg class="map" role="img" aria-label="Направления и суммы переводов" viewBox="0 0 '+w+' '+h+'"><defs><marker id="end" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto"><path d="M0 0 L6 3 L0 6Z" fill="#577789"/></marker></defs>';
 const pairs=new Map(),reserved=[];
 for(const [x,y] of pos.values()){reserved.push([x,y,54,29],[x,y+34,78,14]);}
 ids.forEach((i,k)=>{
  let tx=rows[i],A=pos.get(view==='route'?k:tx.sender_account),B=pos.get(view==='route'?k+1:tx.receiver_account);
  let [x,y]=A,[u,v]=B,dist=Math.hypot(u-x,v-y)||1,dx=(u-x)/dist,dy=(v-y)/dist;
  const key=JSON.stringify([A[2],B[2]]),count=pairs.get(key)||0;pairs.set(key,count+1);
  const bend=view==='route'?0:22+count*30;
  let cx=(x+u)/2-dy*bend,cy=(y+v)/2+dx*bend;
  const path=A===B?'M '+x+' '+(y-18)+' c -57 -60 57 -60 8 0':'M '+(x+dx*19)+' '+(y+dy*19)+' Q '+cx+' '+cy+' '+(u-dx*22)+' '+(v-dy*22);
  let lx=cx,ly=cy-9;
  if(view!=='route'){
   find:for(const offset of [-11,12,-28,28,-42,42]){
    for(const t of [.5,.42,.58,.33,.67,.25,.75]){
     let mx=x*(1-t)**2+2*(1-t)*t*cx+u*t*t,my=y*(1-t)**2+2*(1-t)*t*cy+v*t*t+offset;
     if(mx>32&&mx<w-32&&my>14&&my<h-7&&!reserved.some(([xx,yy,ww,hh])=>Math.abs(mx-xx)<ww&&Math.abs(my-yy)<hh)){
      lx=mx;ly=my;break find;
     }
    }
   }
   reserved.push([lx,ly,66,17]);
  }
  svg+='<g data-jump="'+i+'" aria-current="'+(i===selection?'step':'false')+'"><title>'+esc(tx.transaction_id)+' · '+exact(tx.amount)+'</title><path d="'+path+'" fill="none" stroke="'+(i===selection?'#078b82':'#7994a3')+'" stroke-width="'+(i===selection?3:1.8)+'" marker-end="url(#end)"/><text x="'+lx+'" y="'+ly+'">'+exact(tx.amount)+'</text></g>';
 });
 for(const [x,y,key] of pos.values()){
  let a=accounts.get(key);
  svg+='<g class="node" tabindex="0" role="button" data-account="'+esc(key)+'"><title>'+esc(key)+'</title><circle cx="'+x+'" cy="'+y+'" r="18" fill="'+(a.score==null?'#728493':color(a.score))+'"/><text x="'+x+'" y="'+(y+4)+'" fill="white" class="value">'+(a.score??'—')+'</text><text x="'+x+'" y="'+(y+38)+'">'+esc(key.length>13?key.slice(0,10)+'…':key)+'</text></g>';
 }
 $('graph').innerHTML=svg+'</svg>';
 if(view==='route'){
   const edge=$('graph').querySelector('[aria-current="step"]');
   if(edge&&$('graph').scrollWidth>$('graph').clientWidth){
     const rect=edge.getBoundingClientRect(),frame=$('graph').getBoundingClientRect();
     $('graph').scrollLeft+=(rect.left+rect.width/2)-(frame.left+frame.width/2);
   }
 }
 const wide=$('graph').scrollWidth>$('graph').clientWidth;
 if(wide)$('graph').setAttribute('aria-label','Прокрутите граф по горизонтали');
 $('caption').textContent=view==='route'?(tracked?'Фрагмент цепочки посредников. ':ids.length>1?'Возможный путь по сопоставлению сумм. ':'Дальнейший маршрут не установлен. ')+(r.amount?'Стрелки показывают полные суммы переводов. Нажмите на счёт.':'Нет суммы. Доступно только направление.'):'Показано до 9 переводов с приоритетом по риску. Нажмите на узел для поиска всех связанных операций.';
 if(wide)$('caption').textContent+=' Граф можно прокручивать по горизонтали.';
 $('links').innerHTML=ids.map(i=>'<button data-jump="'+i+'">'+esc(rows[i].transaction_id)+'</button>').join('')+r.links.slice(0,4).map(l=>'<button data-jump="'+l.index+'">'+(l.direction==='out'?'Далее → ':'Ранее ← ')+esc(rows[l.index].transaction_id)+' · '+fmt(Math.round(l.amount*100)/100)+' · '+duration(l.seconds)+'</button>').join('');
}
function showAccount(key){
 $('modal').classList.remove('expanded');
 const a=accounts.get(key),list=rows.map((_,i)=>i).filter(i=>[rows[i].sender_account,rows[i].receiver_account].includes(key)).sort((i,j)=>rows[j].internal-rows[i].internal);
 $('accountTitle').textContent=key;
 $('profile').innerHTML=pill(a.score,' · '+a.level)+a.reasons.map(t=>'<p>'+esc(t)+'</p>').join('')+'<p>'+esc(a.alternative)+'</p><h3>Связанные переводы · '+list.length+'</h3>'+list.map(i=>'<button class="account" data-jump="'+i+'">'+esc(rows[i].transaction_id)+' · '+exact(rows[i].amount)+pill(rows[i].risk_score)+'</button>').join('');
 $('profile').insertAdjacentHTML('afterbegin','<div id="actions"><button id="report">Отчёт по счёту ↓</button><button id="community">Сообщество →</button></div>');
 $('community').onclick=()=>showCommunity(key);
 $('report').onclick=()=>save('account_'+key.replace(/[^a-zA-Z0-9_-]/g,'_').slice(0,50)+'.csv',accountReport(rows,key));
 if(!$('modal').open)$('modal').showModal();
 $('modal').scrollTop=0;
}
document.addEventListener('click',e=>{
 const el=e.target.closest('[data-row],[data-tab],[data-account],[data-jump]');if(!el)return;
 const d=el.dataset;if(d.tab){tab=d.tab;analysis();}else if(d.account)showAccount(d.account);else if(d.row!==undefined||d.jump!==undefined)choose(Number(d.row??d.jump));
});
$('graph').onkeydown=e=>{if(e.key==='Enter'&&e.target.dataset.account)showAccount(e.target.dataset.account);};
$('close').onclick=()=>$('modal').close();
$('sort').onclick=()=>{descending=!descending;update();};
$('search').oninput=$('filter').onchange=update;
$('prev').onclick=()=>{page--;list();};$('next').onclick=()=>{page++;list();};
$('chains').onchange=()=>{let s=$('chains').value;if(!s){tracked=null;graph();analyst.select(rows[selection],!!statement);return;}view='route';const p=dataset.paths[+s];choose(p[0],p);$('chains').value=s;};
for(const k of ['one','two','route'])$(k).onclick=()=>{view=k;graph();};
$('file').onchange=e=>{const f=e.target.files[0];if(f)openData(f);e.target.value='';};
$('example').onclick=()=>openData();
$('download').onclick=()=>save('results.csv',dataset.csv);

$('details').onclick=()=>save('trace_details.csv','\ufeff'+dataset.details);
$('quality').onclick=()=>save('quality.csv','\ufeff'+dataset.quality);
function exact(v){
 if(v==null||v==='')return '—';
 const [integer,decimal]=String(v).split('.');
 return esc(integer.replace(/\B(?=(\d{3})+(?!\d))/g,'\u202f')+(decimal?','+decimal:''));
}
function statusLine(){
 const d=dataset;
 $('health').textContent=queueOnly?'Лаборатория · приоритет по 5% пригодных строк. Заменено '+d.swaps+'. Конкурсные баллы не меняются.':
 'Оценено '+fmt(d.covered)+' из '+fmt(rows.length)+'  ·  Полных переводов '+fmt(d.complete)+(d.errors?'  ·  Проверьте строки CSV — '+d.errors:'');
 $('queue').textContent=queueOnly?'Все операции':'Очередь v12 · '+fmt(d.lab_k);
 $('queue').setAttribute('aria-pressed',String(queueOnly));$('queue').disabled=!d.lab_k;
}
$('queue').onclick=()=>{queueOnly=!queueOnly;statusLine();$('filter').value=$('search').value='';update()};
function insights(r){
 const pc=v=>v==null?'н/д':fmt(v)+'%';
 const item=(a,v)=>'<div class="weight"><span>'+esc(a)+'</span><b>'+esc(v)+'</b></div>';
 const scores=[['Behavior',r.behavior],['Identity',r.identity],['Context',r.context],['Adaptive',r.adaptive]];
 $('support').textContent=r.risk_score==null?'Без оценки':'Опора на данные '+pc(r.support);
 const c=Object.entries(r.contribution).map(([k,v])=>item(k,(v>0?'+':'')+fmt(+v.toFixed(4)))).join('');
 $('insightbody').innerHTML='<h3>'+esc(r.method)+'</h3><p>'+esc(r.choice)+'</p>'+
 '<div class="cols"><div><h4>Вклад в балл</h4>'+(c?c+item('Итого до округления',fmt(+r.internal.toFixed(4))):'Нет финансовой оценки')+
 '</div><div><h4>Дополнительные оценки</h4>'+scores.map(([a,v])=>item(a,v==null?'н/д':fmt(v))).join('')+
 item('Поддержка профиля',pc(r.personal))+item('Заполненность',pc(r.data_score))+'</div></div>'+
 '<p class="meta">'+(r.full?'Вклад групп рассчитан внутри уровня. Новые специалисты показаны для сравнения и не меняют конкурсный балл. ':'Учитываются только доступные личные признаки. ')+
 'Поддержка отражает объём истории, качество данных и согласие моделей. Это не вероятность нарушения.</p>'+
 '<h4>Поведение и обстоятельства</h4><p>'+esc('Личная медиана '+fmt(r.baseline)+' · Отношение к ней '+fmt(r.multiple)+' · Пауза '+(r.gap==null?'—':duration(r.gap)))+'</p>'+
 '<div class="clock">'+['1 ч','6 ч','24 ч','3 д','7 д','14 д','30 д','60 д','90 д'].map((v,j)=>'<span>'+v+'<b>'+r.windows[j]+'</b></span>').join('')+'</div>'+
 '<p>'+esc([r.channel,r.city,r.category,r.kind].filter(Boolean).join(' · ')||'Контекст ограничен')+' · Доля баланса '+pc(r.ratio)+'</p>'+
 '<p>'+esc(r.changes.length?'Впервые за доступные 90 дней — '+r.changes.join(', '):'Новых атрибутов в доступной истории не выявлено.')+'</p>'+
 '<h4>Исследовательская очередь</h4><p>'+esc(r.rank_lab==null?'Различимых оценок недостаточно.':('Ранг '+fmt(r.rank_lab)+' из 100. Вклад суммы '+fmt(r.rank_parts[0])+', общей модели '+fmt(r.rank_parts[1])+'. '+
 (r.lab_pick?'В очереди. ':'За пределами очереди. ')+(r.guarded?'Место защищено. ':'')+
 (dataset.retail?(r.fast?'Есть быстрая серия.':'Резерв доступен, нет быстрого сочетания.'):'Резерв отключён по структуре связей или точности времени.')))+'</p>'+
 '<p class="meta">'+esc('Adaptive · '+r.adaptive_route+' · Расхождение '+pc(r.disagreement)+' · Вне границ обучения '+pc(r.ood))+'</p>'+
 '<h4>Ограничения</h4><p>'+esc([r.missing.length?'Недоступны '+r.missing.join(', '):'Основные поля доступны',...r.faults].join('. '))+'</p><p>По одной выписке нельзя подтвердить намерения владельца.</p>';
}
openData();

function showCommunity(key,page=0) {
 const modal=$('modal'),box=$('profile');
 partition??=communities(rows,accounts.keys());
 const c=partition.byId.get(key);
 modal.classList.add('expanded');
 $('accountTitle').textContent='Сообщество · '+key;
 box.innerHTML='<div id="actions"><button id="backAccount">← К счёту '+esc(key)+'</button></div>';
 $('backAccount').onclick=()=>showAccount(key);
 modal.scrollTop=0;
 if(!c||c.members.length<2){
   box.insertAdjacentHTML('beforeend','<p>Для этого счёта не найдено сообщества. Для группы нужны переводы между разными известными счетами.</p>');return;
 }
 const badge=k=>'<button class="member" data-account="'+esc(k)+'">'+esc(k)+' '+pill(accounts.get(k).score)+'</button>';
 const start=page*5;
 box.insertAdjacentHTML('beforeend','<p class="groupInfo">Группа '+c.number+' · <b>'+c.members.length+' счетов</b> · Внутренних переводов <b>'+c.ids.length+'</b> · Сумма <b id="groupSum">'+(c.missing<c.ids.length?exact(c.total)+' '+esc(dataset.unit):'н/д')+'</b>'+(c.missing?' · без суммы '+c.missing:'')+'</p>'+
 '<p>Группа выделена по частоте переводов во всей выписке. Внутренних переводов с баллом от 70 — '+c.high+'. Между этой группой и остальными — '+c.border+'. Сверьте назначения платежей и общих получателей. Членство не влияет на балл.</p>'+
 '<div class="members">'+c.members.map(badge).join('')+'</div>'+
 '<h3>Внутренние переводы · '+(start+1)+'–'+Math.min(start+5,c.ids.length)+' из '+c.ids.length+'</h3>'+
 c.ids.slice(start,start+5).map(i=>{
   const r=rows[i];
   return '<div class="transfer">'+badge(r.sender_account)+'<button data-jump="'+i+'">'+esc(r.transaction_id)+' · '+exact(r.amount)+' '+pill(r.risk_score)+' <b>→</b></button>'+badge(r.receiver_account)+'</div>';
 }).join('')+'<div class="groupNav"><button id="prevGroup">← Назад</button><span>От большего риска к меньшему</span><button id="nextGroup">Далее →</button></div>');
 $('prevGroup').disabled=!page;$('nextGroup').disabled=start+5>=c.ids.length;
 $('prevGroup').onclick=()=>showCommunity(key,page-1);
 $('nextGroup').onclick=()=>showCommunity(key,page+1);
}

function drawTimeline(path){
 const line=$('timeline'),data=chronology(rows,path);
 if(!data){line.textContent='Для хронологии нужно время каждого перевода.';return path}
 const ids=data.steps.map(x=>x.i);
 if(ids.length<2){line.textContent='Один перевод. Продолжение по выписке не установлено.';return ids}
 const same=data.steps.some(step=>step.lag===0);
 line.innerHTML='<div class="timeHead"><b>Возможный маршрут · '+elapsed(data.total)+'</b>'+
   (data.ratio?'<span>Второй перевод к первому · '+data.ratio+'</span>':'')+'</div>'+
   (same?'<p>При одинаковом времени порядок переводов неизвестен.</p>':'')+
   data.steps.map(({i,lag})=>{
    const r=rows[i];
    return '<button class="step" data-step="'+i+'" aria-current="'+(selection===i?'step':'false')+'"><b>'+esc(r.transaction_id)+'</b><time>'+esc(r.timestamp)+'</time><span>'+esc(r.sender_account)+' → '+esc(r.receiver_account)+'</span><strong>'+exact(r.amount)+'</strong><span>'+(lag==null?'Начало':'+'+elapsed(lag))+'</span></button>';
   }).join('');
 line.onclick=e=>{
   const button=e.target.closest('[data-step]');if(!button)return;
   const chain=$('chains').value;
   choose(+button.dataset.step,ids);$('chains').value=chain;
   line.querySelector('[aria-current="step"]')?.focus({preventScroll:true});
 };
 return ids;
}

function resetSimulation(){
 calculation?.abort();calculation=null;
 $('runSim').disabled=false;
 for(const id of ['revised','simDelta','simStatus'])$(id).replaceChildren();
}
function stopSimulation(){
 resetSimulation();
 if($('scenario').open)$('scenario').close();
}
function scenarioFacts(r,title){
 return '<h3>'+title+'</h3><strong>'+exact(r.amount)+' '+esc(dataset.unit)+'</strong> '+pill(r.risk_score,' · '+r.level)+
 '<p>Связей по суммам · '+r.link_count+'<br>Сопоставлено дальше · '+fmt(r.after)+'%</p><ol>'+r.reasons.map(v=>'<li>'+esc(v)+'</li>').join('')+'</ol>';
}
$('cancelSim').onclick=stopSimulation;
$('scenario').oncancel=stopSimulation;
$('whatIf').onclick=()=>{
 resetSimulation();
 const r=rows[selection];
 $('simTitle').textContent='Что изменится, если… · '+r.transaction_id;
 $('initial').innerHTML=scenarioFacts(r,'В выписке');
 $('simAmount').value=r.amount;
 $('scenario').showModal();$('simAmount').select();
};
$('simAmount').oninput=resetSimulation;
$('simulate').onsubmit=async e=>{
 e.preventDefault();resetSimulation();
 const amount=$('simAmount').value.trim().replace(',','.'),index=selection,base=rows[index],gen=seq;
 const message=$('simStatus');
 if(!/^[0-9]{1,16}(?:\.[0-9]{1,8})?$/.test(amount)||!(Number(amount)>0)){
   message.textContent='Нужна положительная сумма, до 16 целых и 8 дробных знаков.';return;
 }
 const task=new AbortController();calculation=task;
 message.textContent='Пересчитываем всю выписку…';$('runSim').disabled=true;
 try {
   const body=statement||await (await fetch('/example.csv',{signal:task.signal})).blob();
   const result=await fetch('/simulate',{method:'POST',headers:{'X-Amount':amount,'X-Index':String(index)},body,signal:task.signal});
   const r=await result.json();
   if(task!==calculation||gen!==seq||selection!==index)return;
   if(!result.ok||base.transaction_id!==r.transaction_id)throw Error(r.error||'Проверьте исходную выписку.');
   const diff=r.risk_score-base.risk_score;
   $('revised').innerHTML=scenarioFacts(r,'В копии');
   $('simDelta').textContent='Изменение балла · '+(diff>0?'+':'')+diff+'   ('+base.risk_score+' → '+r.risk_score+'). Это сценарий для проверки гипотезы.';
   message.textContent='';
 }catch(err){if(task===calculation)message.textContent='Пересчёт недоступен. '+err.message}
 finally{if(task===calculation){calculation=null;$('runSim').disabled=false}}
};
