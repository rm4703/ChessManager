import assert from "node:assert/strict";
import {newEvent,apply,visible,standings,roundRobin} from "../lib/chess.mjs";
const admin={userId:"owner",email:"owner@example.test"}, arb={userId:"arb",email:"arb@example.test"}, player={userId:"p1",email:"p1@example.test"};
for(const format of ["Club Swiss","Round robin","Swiss import"]){
 const e=newEvent({name:"Rehearsal",date:"2026-12-01",venue:"Hall",time:"10+5",format,autoPair:false,limit:3},admin);
 const act=(type,p={},u=admin)=>apply(e,{type,...p},u);
 act("staff",{email:arb.email,role:"Arbiter"});
 act("register",{self:true,name:"One"},player);act("attendance",{player:1},player);
 for(let i=2;i<=5;i++){act("register",{name:"Player "+i});act("attendance",{player:i});}
 assert.throws(()=>act("draft",{},player));assert.equal(visible(e,player).staff.length,0);
 if(format==="Swiss import")assert.throws(()=>act("draft",{pairs:"1,2\n1,3\n4,5"},arb));
 const opponents=new Set(),byes=new Set();
 for(let n=1;n<=(format==="Round robin"?5:3);n++){
  const pairs=roundRobin([1,2,3,4,5],n).map(g=>[g.w,g.b].join(",")).join("\n");
  act("draft",{pairs},arb);assert.equal(visible(e,player).rounds.length,n-1);act("publish",{},arb);
  const r=e.rounds.at(-1);assert.throws(()=>act("close",{},arb));
  for(const [board,g] of r.games.entries()){
   if(!g.b){assert(!byes.has(g.w));byes.add(g.w);continue;}
   const key=[g.w,g.b].sort().join(",");assert(!opponents.has(key));opponents.add(key);
   if([g.w,g.b].includes(1)){act("report",{board,result:"1–0"},player);assert.equal(g.result,"");}
   act("result",{board,result:"½–½"},arb);
  }
  act("close",{},arb);
 }
 assert.equal(e.status,"Finished");assert.equal(standings(e).length,5);
 const board=e.rounds[0].games.findIndex(g=>g.b);act("amend",{round:1,board,result:"1–0",reason:"Signed score sheet"},arb);assert(e.audit.at(-1).detail.includes("Signed score sheet"));
 console.log(format+": registration, permissions, draft visibility, pairing, results, standings and correction passed.");
}
for(let size=2;size<=32;size++){const ids=Array.from({length:size},(_,i)=>i+1),pairs=new Set();
 for(let n=1;n<=size-1+size%2;n++)for(const g of roundRobin(ids,n)){if(g.b)pairs.add([g.w,g.b].sort().join(","));}
 assert.equal(pairs.size,size*(size-1)/2);}
console.log("All round-robin cross tables verified for fields of 2–32.");