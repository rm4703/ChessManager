import assert from "node:assert/strict";import {Readable} from "node:stream";
import {mkdtempSync} from "node:fs";import {tmpdir} from "node:os";import path from "node:path";
process.env.BOARDROOM_DATA=mkdtempSync(path.join(tmpdir(),"boardroom-test-"));
const {handle}=await import("../selfhost/server.mjs");
async function request(method,url,data,cookie,origin="http://127.0.0.1:5184"){
 const req=Readable.from(data?[typeof data==="string"?data:JSON.stringify(data)]:[]);Object.assign(req,{method,url,headers:{origin,cookie},socket:{remoteAddress:"loopback"}});
 const r={writeHead(s,h){this.status=s;this.h=h;},end(v){this.text=String(v??"");}};
 await handle(req,r);return r;
}
const cookie=r=>r.h["Set-Cookie"].split(";")[0], body=r=>JSON.parse(r.text);
assert.equal((await request("GET","/")).status,200);assert.equal((await request("GET","/app.js")).status,200);
assert.equal((await request("POST","/api/events",{type:"create"})).status,401);
const account=async name=>cookie(await request("POST","/account","mode=new&name="+name+"&pass=TestingForChessOnly123"));const owner=await account("host"),player=await account("alice"),arb=await account("referee");
const token=(await request("GET","/account",null,arb)).text.match(/staff-[a-f0-9]+@boardroom.local/)[0];
let ev=body(await request("POST","/api/events",{type:"create",name:"Rehearsal",venue:"Hall",date:"2026-12-01",time:"10+5",format:"Round robin",autoPair:false},owner));
async function action(type,input={},c=owner){let res=await request("POST","/api/events",{type,...input,id:ev.id,version:ev.version},c);assert.equal(res.status,200,res.text);ev=body(res);}
await action("staff",{email:token,role:"Arbiter"});await action("register",{self:true,name:"Alice"},player);await action("attendance",{player:1},player);await action("register",{name:"Bob"});await action("attendance",{player:2});await action("draft",{},arb);
assert.equal(body(await request("GET","/api/events?id="+ev.id)).rounds.length,0);
assert.equal((await request("POST","/api/events",{id:ev.id,version:ev.version,type:"publish"},player)).status,400);
await action("publish",{},arb);await action("report",{board:0,result:"1–0"},player);await action("result",{board:0,result:"1–0"},arb);await action("close",{},arb);assert.equal(ev.status,"Finished");
assert.equal((await request("POST","/api/events",{id:ev.id,version:1,type:"close"},arb)).status,409);
assert.equal((await request("POST","/api/events",{},arb,"https://other.example")).status,403);
const pub=body(await request("GET","/api/events?id="+ev.id));assert.equal(pub.staff.length,0);assert.equal(pub.audit.length,0);assert.equal(pub.rounds[0].games[0].result,"1–0");

const arrivals=await Promise.all(["bravo","charlie","delta","echo","waitlist"].map(account));
const confirmed=[player,...arrivals.slice(0,4)];
for(const format of ["Round robin","Club Swiss"]){
 ev=body(await request("POST","/api/events",{type:"create",name:"Automatic event",date:"2026-12-01",venue:"Hall",time:"10+5",format,limit:3},owner));
 const id=ev.id;
 await action("staff",{email:token,role:"Arbiter"});
 const version=ev.version;
 const entries=await Promise.all([...confirmed,arrivals[4]].map((c,i)=>request("POST","/api/events",{id,version,type:"register",self:true,name:"Entrant "+i,checkIn:i<5},c)));
 assert(entries.every(r=>r.status===200));
 ev=body(await request("GET","/api/events?id="+id,null,owner));
 assert.equal(ev.players.length,6);assert.equal(ev.players.filter(p=>p.checked).length,5);
 const retry=await request("POST","/api/events",{id,version,type:"register",self:true,name:"Entrant 0",checkIn:true},player);
 assert.equal(body(retry).players.length,6);
 await action("start",{},arb);
 assert.equal(ev.rounds[0].state,"Published");
 const total=format==="Round robin"?5:3,byeRecipients=new Set(),pairs=new Set();
 for(let n=1;n<=total;n++){
  const current=ev.rounds.at(-1);assert.equal(current.n,n);assert.equal(current.state,"Published");
  let done=0;const boards=current.games.filter(g=>g.b).length;
  for(const [i,g] of current.games.entries()){
   assert.notEqual(g.w,6);assert.notEqual(g.b,6);
   if(!g.b){assert(!byeRecipients.has(g.w));byeRecipients.add(g.w);continue;}
   const key=[g.w,g.b].sort().join(",");assert(!pairs.has(key));pairs.add(key);
   const before=ev.version;const result=Object.keys((await import("../lib/chess.mjs")).scores)[0];
   await action("report",{round:n,board:i,result},confirmed[g.w-1]);
   assert.equal(ev.rounds.at(-1).n,n);assert.equal(ev.rounds[n-1].games[i].result,"");
   await action("result",{round:n,board:i,result},arb);
   const replay=await request("POST","/api/events",{id,version:before,type:"result",round:n,board:i,result},arb);
   assert.equal(replay.status,409);
   if(++done<boards)assert.equal(ev.rounds.at(-1).n,n);
  }
  assert.equal(ev.rounds[n-1].state,"Closed");
 }
 assert.equal(ev.status,"Finished");assert.equal(ev.rounds.length,total);
 const {DatabaseSync}=await import("node:sqlite");const persisted=new DatabaseSync(path.join(process.env.BOARDROOM_DATA,"chess.sqlite"),{readOnly:true});
 const stored=JSON.parse(persisted.prepare("SELECT data FROM tournaments WHERE id=?").get(id).data);persisted.close();
 assert.equal(stored.status,"Finished");assert.equal(stored.players.length,6);
 console.log(format+": six independent registrations, five checked-in players, automatic rounds, duplicate protection and SQLite persistence passed.");
}
