import {env} from "cloudflare:workers";
import {getChatGPTUser} from "../../chatgpt-auth";
import {apply,newEvent,visible} from "../../../lib/chess.mjs";
export const dynamic="force-dynamic";
const json=(body:unknown,status=200)=>Response.json(body,{status,headers:{"Cache-Control":"private, no-store"}});
export async function GET(req:Request){
 const u=await getChatGPTUser(),id=new URL(req.url).searchParams.get("id");
 if(id){const row=await env.DB!.prepare("select data from tournaments where id=?").bind(id).first<{data:string}>();return row?json(visible(JSON.parse(row.data),u)):json({error:"Tournament not found."},404);}
 const rows=await env.DB!.prepare("select id,json_extract(data,'$.name') name,json_extract(data,'$.date') date,json_extract(data,'$.venue') venue,json_extract(data,'$.time') time,json_extract(data,'$.format') format,json_extract(data,'$.status') status,json_array_length(data,'$.players') playerCount,json_array_length(data,'$.rounds') roundCount from tournaments order by rowid desc").all();
 return json({user:u?{name:u.fullName||"Club member"}:null,events:rows.results});
}
export async function POST(req:Request){
 if(req.headers.get("origin")&&req.headers.get("origin")!==new URL(req.url).origin)return json({error:"Invalid request origin."},403);
 const u=await getChatGPTUser();if(!u)return json({error:"Sign in to continue."},401);
 try{const a=await req.json();if(a.type==="create"){const e=newEvent(a,u);await env.DB!.prepare("insert into tournaments(id,version,data) values(?,?,?)").bind(e.id,1,JSON.stringify(e)).run();return json(visible(e,u),201);}
 const selfEntry=a.type==="register"&&a.self===true;
 for(let attempt=0;attempt<(selfEntry?8:1);attempt++){
 const row=await env.DB!.prepare("select data,version from tournaments where id=?").bind(String(a.id)).first<{data:string,version:number}>();
 if(!row)return json({error:"Event not found."},404);
 const event=JSON.parse(row.data);
 if(selfEntry&&event.players.some((p:{uid:string|null})=>p.uid===u.userId))return json(visible(event,u));
 if(!selfEntry&&a.version!==row.version)return json({error:"Another update was saved. Review the refreshed round and retry."},409);
 const e=apply(event,a,u);const res=await env.DB!.prepare("update tournaments set version=?,data=? where id=? and version=?").bind(e.version,JSON.stringify(e),e.id,row.version).run();
 if(res.meta.changes===1)return json(visible(e,u));
 }
 return json({error:"Another update was saved. Review and retry."},409);
 }catch(err){return json({error:err instanceof Error?err.message:"Unable to save."},400);}
}