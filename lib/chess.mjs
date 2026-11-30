import {clubSwiss} from "./club-swiss.mjs";
export const scores={"1–0":[1,0],"½–½":[.5,.5],"0–1":[0,1],"1F–0":[1,0],"0–1F":[0,1],"0F–0F":[0,0],"Bye":[1,0],"Rest":[0,0]};
export function requireValue(ok,message){if(!ok)throw new Error(message)}
const check=requireValue;
export function field(value,label,max=100){const s=String(value??"").trim();check(s.length>0&&s.length<=max,"Enter a valid "+label+".");return s;}
export function newEvent(input,user){
 const name=field(input.name,"tournament name",90),venue=field(input.venue,"venue"),date=field(input.date,"date");
 check(/^\d{4}-\d{2}-\d{2}$/.test(date)&&!Number.isNaN(Date.parse(date)),"Choose a date.");
 check(["Round robin","Club Swiss","Swiss import"].includes(input.format),"Select a format.");
 const limit=Number(input.limit||5);check(Number.isInteger(limit)&&limit>=1&&limit<=30,"Choose 1–30 Swiss rounds.");
 return {id:crypto.randomUUID(),version:1,name,venue,date,time:field(input.time,"time control",35),format:input.format,autoPair:input.format!=="Swiss import"&&input.autoPair!==false,limit,owner:user.userId,staff:[],players:[],rounds:[],audit:[],status:"Registration",demo:false};
}
export function role(e,u){
 if(!u)return "Spectator";
 if(e.owner===u.userId||["Superadmin","Administrator"].includes(u.siteRole))return "Administrator";
 const assigned=e.staff.find(s=>s.email===u.email.toLowerCase())?.role;
 return assigned||(["Organizer","Judge","Arbiter"].includes(u.siteRole)?u.siteRole:"Player");
}
export function standings(e){
 const rows=e.players.map(p=>({id:p.id,name:p.name,points:0,wins:0,played:0})),by=new Map(rows.map(p=>[p.id,p]));
 for(const r of e.rounds.filter(r=>r.state!=="Draft"))for(const g of r.games){
  if(!g.result)continue; const [a,b]=scores[g.result]; const w=by.get(g.w),k=by.get(g.b);
  w.points+=a;if(k)k.points+=b;
  if(k&&["1–0","½–½","0–1"].includes(g.result)){w.played++;k.played++;if(a===1)w.wins++;if(b===1)k.wins++;}
 }
 rows.sort((a,b)=>b.points-a.points||b.wins-a.wins||a.id-b.id);
 rows.forEach((p,i)=>p.rank=i&&p.points===rows[i-1].points&&p.wins===rows[i-1].wins?rows[i-1].rank:i+1);
 return rows;
}
export function roundRobin(ids,n){
 const wheel=[...ids];if(wheel.length%2)wheel.push(0);
 for(let i=1;i<n;i++)wheel.splice(1,0,wheel.pop());
 return Array.from({length:wheel.length/2},(_,i)=>{
  let a=wheel[i],b=wheel[wheel.length-1-i];if((i===0?n:i)%2===0)[a,b]=[b,a];
  if(!a)[a,b]=[b,a];return {w:a,b,result:b?"":"Rest",reports:{}};
 });
}
export function swissPairs(e,input,active){
 const lines=field(input,"pairing list",12000).split(/\r?\n/).filter(s=>s.trim());
 const seen=new Set(),prior=e.rounds.flatMap(r=>r.games);
 const games=lines.map(line=>{
  check(/^\s*\d+\s*,\s*\d+\s*$/.test(line),"Use one White ID,Black ID pair per line. Use 0 for a bye.");
  const [w,b]=line.split(",").map(Number);
  check(w&&w!==b&&active.includes(w)&&(!b||active.includes(b)),"Each board must use eligible player IDs.");
  for(const id of [w,b].filter(Boolean)){check(!seen.has(id),"A player appears twice.");seen.add(id);}
  check(!prior.some(g=>g.b&&b&&((g.w===w&&g.b===b)||(g.w===b&&g.b===w))&&!(g.result||"").includes("F")),"This pair already played.");
  if(!b)check(!prior.some(g=>(g.w===w&&["Bye","1F–0"].includes(g.result))||(g.b===w&&g.result==="0–1F")),"This player already received an unplayed full point.");
  return {w,b,result:b?"":"Bye",reports:{}};
 });
 check(seen.size===active.length&&games.filter(g=>!g.b).length===active.length%2,"Include every active player and one bye only for an odd field.");return games;
}
function prepareRound(e, action, state) {
 const active = e.players.filter(p => p.checked && !p.withdrawn).map(p => p.id);
 check(active.length >= 2, "Check in at least two players.");
 const n = e.rounds.length + 1;
 const maximum = active.length - 1 + active.length % 2;
 const limit = n === 1 && e.format === "Round robin" ? maximum : e.limit;
 check(n <= limit, "All scheduled rounds are complete.");
 if (n === 1 && e.format === "Club Swiss") {
  check(limit <= maximum, "More checked-in players are needed for the scheduled Swiss rounds.");
 }
 let games;
 if (e.format === "Round robin") games = roundRobin(active, n);
 else if (e.format === "Club Swiss") games = clubSwiss(active, e.rounds, standings(e), n);
 else games = swissPairs(e, action.pairs, active);
 e.limit = limit;
 e.rounds.push({n, state, start:String(action.start || "").trim().slice(0,80), games});
 e.status = "In play";
 e.pairingIssue = "";
}

function finishRound(e, round) {
 round.state = "Closed";
 if (round.n === e.limit) { e.status = "Finished"; return "Tournament finished"; }
 if (!e.autoPair) return "Round closed";
 try {
  prepareRound(e, {}, "Published");
  return "Published round " + (round.n + 1);
 } catch (error) {
  // Keep the confirmed scores when the field cannot produce another valid pairing.
  e.pairingIssue = error.message;
  return "Automatic pairing paused: " + error.message;
 }
}
export function apply(e,a,u){
 check(u&&!e.demo,"Sign in to manage a real tournament.");
 const actor=role(e,u),admin=actor==="Administrator",org=admin||actor==="Organizer",arb=admin||actor==="Arbiter";
 const r=e.rounds.at(-1),pre=e.status==="Registration",open=e.status!=="Finished";
 const p=e.players.find(p=>p.id===Number(a.player)),mine=e.players.find(p=>p.uid===u.userId);
 const yours=p&&p.uid===u.userId;
 let detail=a.type;
 switch(a.type){
 case "staff":{
  check(admin,"Administrator access required.");const email=field(a.email,"email",254).toLowerCase();
  check(/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)&&["Organizer","Arbiter","Remove"].includes(a.role),"Enter an email and role.");
  e.staff=e.staff.filter(s=>s.email!==email);if(a.role!=="Remove")e.staff.push({email,role:a.role});detail+=" "+a.role;break;
 }
 case "register":{
  check(pre&&!r,"Registration has closed.");check(a.self===true?!mine:org,"This account already has an entry or lacks organizer access.");
  const name=field(a.name,"player name",70);check(e.players.length<256,"This event is full.");
  e.players.push({id:e.players.length+1,name,uid:a.self===true?u.userId:null,checked:a.self===true&&a.checkIn===true,withdrawn:false});break;
 }
 case "attendance":{
  check(p&&(org||arb||yours),"You can only change your own attendance.");
  check(open&&(!r||r.state==="Closed"),"Attendance is locked while a round is open.");
  check(pre||e.format!=="Round robin","The round-robin field is fixed. Record an absence as a forfeit.");
  if(pre){p.checked=!p.checked;p.withdrawn=false;}else{check(p.checked,"Player was absent from the starting roster.");p.withdrawn=!p.withdrawn;}break;
 }
 case "mode":{
  check(arb&&open&&e.format!=="Swiss import","Only an arbiter can change automatic pairing for this format.");
  check(!r||r.state!=="Draft","Publish or discard the draft first.");
  check(typeof a.enabled==="boolean","Choose a pairing mode.");
  e.autoPair=a.enabled;e.pairingIssue="";detail=a.enabled?"Automatic pairing enabled":"Arbiter review enabled";break;
 }
 case "start":
 case "draft":{
  check(arb&&open&&(!r||r.state==="Closed"),"An arbiter can pair only after the preceding round closes.");
  check(a.type===(e.autoPair?"start":"draft"),"Use the selected pairing mode.");
  prepareRound(e,a,e.autoPair?"Published":"Draft");
  detail=(e.autoPair?"Published round ":"Prepared round ")+e.rounds.length;break;
 }
 case "discard":check(arb&&r?.state==="Draft","Only a draft can be discarded.");e.rounds.pop();if(!e.rounds.length)e.status="Registration";break;
 case "publish":check(arb&&r?.state==="Draft","A draft is required.");r.state="Published";break;
 case "result":
 case "judgeReport":
 case "report":{
  check(a.round==null||Number(a.round)===r?.n,"The round has changed. Reopen the board.");
  const g=r?.games[Number(a.board)];check(r?.state==="Published"&&g?.b&&Object.hasOwn(scores,a.result)&&!["Bye","Rest"].includes(a.result),"Choose an open board and a valid result.");
  if(a.type==="report"){check(mine&&[g.w,g.b].includes(mine.id)&&!g.result,"Report only your own unfinished game.");check(["1–0","½–½","0–1"].includes(a.result),"Forfeits require arbiter review.");g.reports[mine.id]=a.result;}
  else if(a.type==="judgeReport"){
    check(actor==="Judge"&&!g.result,"A judge can submit a result for an unfinished board.");
    g.judgeReport={name:u.name,result:a.result};
    detail="Judge reported "+a.result+" on board "+(Number(a.board)+1);
  }
  else {check(arb,"Arbiter access required.");if(g.result&&g.result!==a.result)detail+=" correction "+field(a.reason,"correction reason",180);
    detail+=" board "+(Number(a.board)+1)+" "+(g.result||"pending")+" → "+a.result;g.result=a.result;g.reports={};
    if(e.autoPair&&r.games.every(game=>game.result))detail+=". "+finishRound(e,r);}break;
 }
 case "amend":{
  check(arb,"Arbiter access required.");const old=e.rounds.find(x=>x.n===Number(a.round));
  const game=old?.games[Number(a.board)];check(old?.state==="Closed"&&game?.b,"Choose a played board in a closed round.");
  check(Object.hasOwn(scores,a.result)&&!["Bye","Rest"].includes(a.result),"Choose a valid result.");
  const why=field(a.reason,"correction reason",180);detail="round "+old.n+" board "+(Number(a.board)+1)+" corrected "+game.result+" → "+a.result+" · "+why;
  game.result=a.result;game.reports={};
  if(r?.state==="Draft")e.rounds.pop();
  break;
 }
 case "close":check(arb&&r?.state==="Published"&&r.games.every(g=>g.result),"Confirm every board before closing the round.");detail=finishRound(e,r);break;
 default:throw new Error("Unknown operation.");
 }
 e.audit.push({at:new Date().toISOString(),actor:u.email,detail});e.version++;return e;
}
export function visible(e,u){
 const access=role(e,u),desk=["Administrator","Arbiter"].includes(access),mine=e.players.find(p=>u&&p.uid===u.userId)?.id??null;
 return {...e,owner:undefined,staff:access==="Administrator"?e.staff:[],audit:desk?e.audit.slice(-50):[],role:access,mine,
 players:e.players.map(({uid,...p})=>p),rounds:e.rounds.filter(r=>r.state!=="Draft"||desk).map(r=>({...r,games:r.games.map(g=>({...g,judgeReport:!g.result&&(desk||access==="Judge")?g.judgeReport:undefined,reports:desk||[g.w,g.b].includes(mine)?g.reports:{}}))}))};
}
