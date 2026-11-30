// Club Swiss uses deterministic score-based matching for unrated events.
export function clubSwiss(active,rounds,rankings,n){
 if(active.length>128)throw Error("Automatic club Swiss supports 128 active players. Use an imported Swiss event for larger fields.");
 const players=new Map(active.map(id=>[id,{id,points:rankings.find(r=>r.id===id)?.points||0,opponents:new Set(),colors:[],free:false}]));
 for(const r of rounds)for(const g of r.games){
  const w=players.get(g.w),b=players.get(g.b);
  if(g.result==="Bye"||g.result==="1F–0"){if(w)w.free=true;}
  if(g.result==="0–1F"&&b)b.free=true;
  if(g.b){w?.opponents.add(g.b);b?.opponents.add(g.w);if(!g.result.includes("F")){w?.colors.push(1);b?.colors.push(-1);}}
 }
 const ordered=[...players.values()].sort((a,b)=>b.points-a.points||a.id-b.id);
 const byes=ordered.length%2?[...ordered].reverse().filter(p=>!p.free):[null];
 let steps=0;
 function colorCost(p,c){let last=p.colors.at(-1);return Math.abs(p.colors.reduce((a,b)=>a+b,0)+c)*3+(last===c?2:0)+(last===c&&p.colors.at(-2)===c?30:0);}
 function match(pool){
  if(!pool.length)return [];if(++steps>90000)throw Error("Pairing search reached its limit. Review the field with the arbiter.");
  const [a,...rest]=pool;
  const choices=rest.filter(b=>!a.opponents.has(b.id)).map((b,i)=>{
   const forward=colorCost(a,1)+colorCost(b,-1),reverse=colorCost(b,1)+colorCost(a,-1);
   const white=forward===reverse?((n+a.id)%2===0):forward<reverse;
   return {b,white,score:Math.abs(a.points-b.points)*1000+Math.min(forward,reverse)*3+Math.abs(i-Math.floor(pool.length/2)+1)};
  }).sort((a,b)=>a.score-b.score||a.b.id-b.b.id);
  for(const {b,white} of choices){const tail=match(rest.filter(x=>x!==b));if(tail)return [{w:white?a.id:b.id,b:white?b.id:a.id,result:"",reports:{}},...tail];}
  return null;
 }
 for(const bye of byes){const result=match(ordered.filter(p=>p!==bye));if(result){if(bye)result.push({w:bye.id,b:0,result:"Bye",reports:{}});return result;}}
 throw Error("No legal opponent or bye assignment remains for this field.");
}