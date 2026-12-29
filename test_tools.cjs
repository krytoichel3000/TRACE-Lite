// Optional UI logic tests. Node.js 18+, no npm packages.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const tools=vm.runInNewContext(fs.readFileSync(path.join(__dirname,'investigate.js'),'utf8')+'\n;({csvCell,accountReport,communities,chronology,elapsed})');
assert.equal(tools.csvCell('  =4+4'),'"\'  =4+4"');
assert.equal(tools.csvCell('x"y,z'),'"x""y,z"');
for(const bad of ['=','\t+','-','＠','@','\n','\r','+'])assert.ok(tools.csvCell(bad+'1').startsWith('"\''));
const tx=(a,b,id='T1',amount='2.3',timestamp='2026-01-01 00:00:00')=>({transaction_id:id,sender_account:a,receiver_account:b,amount,timestamp,risk_score:70,reasons:['x,y'],paired:Boolean(a&&b)});
const report=tools.accountReport([tx('A','B'),tx('C','A'),tx('A','A'),tx('B','C')],'A');
assert.equal(report.trim().split('\r\n').length,4);
for(const term of ['исходящий','входящий','себе'])assert.ok(report.includes(term));
console.log('Account report OK');
const graph=[tx('A','B'),tx('B','C'),tx('C','A'),tx('D','E'),tx('E','F'),tx('F','D'),tx('C','D')];
const groupTest=data=>tools.communities(data,'ABCDEFG').parts;
for(const test of [graph,graph.slice().reverse()]){
 const parts=groupTest(test);
 assert.deepEqual(Array.from(parts,p=>p.members.join('')),['ABC','DEF','G']);
 assert.deepEqual(Array.from(parts,p=>[p.ids.length,p.total,p.border]),[[3,'6.9',1],[3,'6.9',1],[0,'0',0]]);
}
assert.equal(tools.communities([],[]).parts.length,0);
assert.equal(groupTest([tx('A','B','X','9999999999999999.99999999'),tx('B','A','Y','0.00000001')])[0].total,'10000000000000000');
console.log('Groups, exact decimal totals, bridge and isolate OK');

const timed=[tx('A','B'),tx('B','C'),tx('C','D','X','1.21','2026-01-02 01:00:11')];
const same=tools.chronology(timed,[2,0,1]);
assert.equal(same.steps[1].lag,0);assert.equal(same.ratio,null);
assert.equal(tools.elapsed(same.total),'25 ч 00 мин 11 с');
assert.equal(tools.chronology(timed,[0]).total,0);
assert.equal(tools.chronology([tx('A','B','X','20','')],[0]),null);
console.log('Chronology, equal times, midnight rollover and single transfer OK');
