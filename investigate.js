'use strict';
// Presentations over the full immutable statement. No imports from the risk model.
function csvCell(value) {
  let s=String(value??'');
  if (/^[\s\u200B-\u200F\uFEFF]*[=+\-@＝＋－＠]/u.test(s)||/[\r\n\t]/.test(s)) s="'"+s;
  return '"'+s.replace(/"/g,'""')+'"';
}
function accountReport(data,key) {
  const lines=[['account_id','transaction_id','timestamp','direction','amount','risk_score','reasons','counterparty']];
  for(const r of data) {
    const sent=r.sender_account===key,received=r.receiver_account===key;
    if(!sent&&!received)continue;
    const direction=sent&&received?'себе':sent?'исходящий':'входящий';
    lines.push([key,r.transaction_id,r.timestamp,direction,r.amount,r.risk_score,r.reasons.join(' | '),sent?r.receiver_account:r.sender_account]);
  }
  return '\uFEFF'+lines.map(line=>line.map(csvCell).join(',')).join('\r\n')+'\r\n';
}
// One level of greedy modularity optimization, then split disconnected fragments.
// Weights are transfer counts. A self-transfer contributes to totals, never to membership.
function communities(data,keys) {
  const nodes=Array.from(new Set(keys)).filter(Boolean).sort(),n=nodes.length;
  const idx=new Map(nodes.map((v,i)=>[v,i])),edges=nodes.map(()=>new Map());
  const inc=(map,x,w)=>map.set(x,(map.get(x)||0)+w);
  let twice=0;
  for(const r of data){
    const a=idx.get(r.sender_account),b=idx.get(r.receiver_account);
    if(!r.paired||a==null||b==null||a===b)continue;
    inc(edges[a],b,1);inc(edges[b],a,1);twice+=2;
  }
  const degree=edges.map(m=>Array.from(m.values()).reduce((a,v)=>a+v,0));
  const group=nodes.map((_,i)=>i),sum=degree.slice();
  for(let pass=0;pass<40&&twice;pass++) {
    let changed=false;
    for(let i=0;i<n;i++){
      if(!degree[i])continue;
      const weights=new Map(),from=group[i];
      for(const [j,count] of edges[i]) inc(weights,group[j],count);
      sum[from]-=degree[i];
      const gain=c=>(weights.get(c)||0)*twice-degree[i]*sum[c];
      const base=gain(from);
      let best=from,high=base;
      for(const c of weights.keys()){
        const score=gain(c);
        if(score>high||(score===high&&high>base&&c<best)){best=c;high=score}
      }
      group[i]=best;sum[best]+=degree[i];if(best!==from)changed=true;
    }
    if(!changed)break;
  }
  const byId=new Map(),parts=[];
  for(let i=0;i<n;i++){
    if(byId.has(nodes[i]))continue;
    const part={number:parts.length+1,members:[],ids:[],total:0n,missing:0,border:0,high:0};
    const todo=[i];byId.set(nodes[i],part);
    while(todo.length){
      const k=todo.pop();part.members.push(nodes[k]);
      for(const j of edges[k].keys())if(group[k]===group[j]&&!byId.has(nodes[j])){
        byId.set(nodes[j],part);todo.push(j);
      }
    }
    part.members.sort();parts.push(part);
  }
  data.forEach((r,i)=>{
    if(!r.paired)return;
    const a=byId.get(r.sender_account),b=byId.get(r.receiver_account);
    if(!a||!b)return;
    if(a!==b){a.border++;b.border++;return}
    a.ids.push(i);
    if(r.risk_score>=70)a.high++;
    if(!r.amount){a.missing++;return}
    const [whole,frac='']=r.amount.split('.');
    a.total+=BigInt(whole+frac.padEnd(8,'0'));
  });
  for(const part of parts){
    const cents=part.total.toString().padStart(9,'0');
    part.total=(cents.slice(0,-8)+'.'+cents.slice(-8)).replace(/\.?0+$/,'');
    part.ids.sort((i,j)=>(data[j].risk_score??-1)-(data[i].risk_score??-1)||i-j);
  }
  return {byId,parts};
}

function elapsed(seconds){
 if(seconds==null)return 'нет времени';
 const h=Math.floor(seconds/3600),m=Math.floor(seconds/60)%60,s=seconds%60;
 const two=n=>String(n).padStart(2,'0');
 return (h?h+' ч ':'')+(h||m?(h?two(m):m)+' мин ':'')+(h||m?two(s):s)+' с';
}
function chronology(data,path){
 const ordered=path.map(i=>({i,time:Date.parse(data[i].timestamp.replace(' ','T')+'Z')}));
 if(ordered.some(x=>!Number.isFinite(x.time)))return null;
 ordered.sort((a,b)=>a.time-b.time);
 let ratio=null;
 if(ordered.length>1&&ordered[1].time>ordered[0].time){
   const [first,next]=ordered.slice(0,2).map(x=>data[x.i]);
   if(first.amount&&next.amount&&first.receiver_account===next.sender_account){
     const value=s=>{const [a,b='']=s.split('.');return BigInt(a+b.padEnd(8,'0'))};
     const a=value(first.amount),b=value(next.amount);
     if(a>0n){
       const num=((b*10000n+a/2n)/a).toString().padStart(3,'0');
       ratio=num.slice(0,-2)+','+num.slice(-2)+'%';
     }
   }
 }
 const steps=ordered.map(({i,time},j)=>({i,lag:j?(time-ordered[j-1].time)/1000:null}));
 return {steps,total:steps.length?(ordered.at(-1).time-ordered[0].time)/1000:0,ratio};
}
