import http from "node:http";
import {DatabaseSync} from "node:sqlite";
import {randomBytes,randomUUID,createHash,scrypt,timingSafeEqual} from "node:crypto";
import {promisify} from "node:util";
import {readFileSync,mkdirSync} from "node:fs";
import {fileURLToPath} from "node:url";
import path from "node:path";
import {newEvent,apply,visible} from "../lib/chess.mjs";
const hashPassword=promisify(scrypt);
const here=path.dirname(fileURLToPath(import.meta.url)), port=Number(process.env.PORT||5184);
const origin=new URL(process.env.BOARDROOM_ORIGIN||"http://127.0.0.1:"+port).origin;
const host=process.env.BOARDROOM_HOST||"127.0.0.1",secure=origin.startsWith("https:");
const folder=process.env.BOARDROOM_DATA||path.join(here,"data");mkdirSync(folder,{recursive:true});
const db=new DatabaseSync(path.join(folder,"chess.sqlite"));db.exec(`PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, login TEXT UNIQUE, salt TEXT, pass TEXT, staff_id TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, uid TEXT, expires INTEGER);
CREATE TABLE IF NOT EXISTS tournaments(id TEXT PRIMARY KEY,version INTEGER,data TEXT);
`);
const files={"/app.js":["text/javascript","app.js"],"/":["text/html;charset=utf-8","index.html"],"/style.css":["text/css","style.css"],"/chess-hero.webp":["image/webp","chess-hero.webp"]};
const assets=Object.fromEntries(Object.entries(files).map(([k,[type,name]])=>[k,[type,readFileSync(path.join(here,"assets",name))]]));
const digest=s=>createHash("sha256").update(s).digest("hex"),encode=s=>String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const back=v=>{try{const url=new URL(v||"/",origin);return url.origin===origin&&!url.pathname.startsWith("//")?url.pathname+url.search:"/";}catch{return "/";}};
const attempts=new Map();setInterval(()=>{for(const [k,v] of attempts)if(v.until<Date.now())attempts.delete(k);db.prepare("DELETE FROM sessions WHERE expires<?").run(Date.now());},60000).unref();
function authPage(target,notice=""){return '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Boardroom account</title><link rel="stylesheet" href="/style.css"><main style="max-width:480px;padding:36px 8px"><p class="over">BOARDROOM CHESS</p><h1>Club account</h1><section class="panel padded" style="margin-top:22px"><p>Sign in or create your player account.</p>'+(notice?'<p role="alert" class="error">'+encode(notice)+'</p>':'')+'<form method="post" action="/account"><input type="hidden" name="target" value="'+encode(target)+'"><label>Username<input required name="name" minlength="3" maxlength="32" autocomplete="username"></label><label>Password<input type="password" required name="pass" minlength="12" maxlength="128" autocomplete="current-password"></label><small>Use 3–32 letters, digits, dots, underscores or hyphens for your username and at least 12 characters for your password.</small><button class="primary" name="mode" value="login">Sign in</button><button class="secondary" name="mode" value="new">Create account</button></form></section><p><a href="/">Tournament desk</a></p></main></html>';}
async function read(req){let s="";for await(const b of req){s+=b;if(s.length>50000)throw Error("Request exceeds size limit.");}return s;}
export async function handle(req,res){const headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"same-origin","Content-Security-Policy":"default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'self'; form-action 'self'"};
 const send=(status,type,body,extra={})=>{res.writeHead(status,{...headers,"Content-Type":type,...extra});res.end(body);},json=(d,s=200)=>send(s,"application/json",JSON.stringify(d));
 try{const url=new URL(req.url,origin),token=/\bbr_session=([0-9a-f]{64})(?:;|$)/.exec(req.headers.cookie||"")?.[1];
 const u=token?db.prepare("SELECT u.id AS userId,u.login AS name,u.staff_id AS email FROM sessions s JOIN users u ON u.id=s.uid WHERE s.token=? AND s.expires>?").get(digest(token),Date.now()):null;
 if(req.method==="POST"&&req.headers.origin!==origin)return json({error:"Open the configured site address to submit changes."},403);
 if(req.method==="GET"&&assets[url.pathname]){const [t,bytes]=assets[url.pathname];return send(200,t,bytes);}
 if(req.method==="GET"&&url.pathname==="/signin-with-chatgpt")return send(200,"text/html;charset=utf-8",authPage(back(url.searchParams.get("return_to"))));
 if(req.method==="GET"&&url.pathname==="/account"){if(!u)return send(200,"text/html;charset=utf-8",authPage("/"));
 return send(200,"text/html;charset=utf-8",'<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/style.css"><main style="max-width:520px;padding-top:40px"><p class="over">BOARDROOM CHESS</p><h1>My account</h1><section class="panel padded"><b>'+encode(u.name)+'</b><p>Your staff assignment ID</p><code>'+encode(u.email)+'</code><p>Give this ID to the event administrator if you are an organizer or arbiter.</p><form method="post" action="/logout"><button class="secondary">Sign out</button></form></section><a href="/">Tournament desk</a></main>');}
 if(req.method==="POST"&&url.pathname==="/account"){
 const data=new URLSearchParams(await read(req)),name=(data.get("name")||"").trim().toLowerCase(),pass=data.get("pass")||"",target=back(data.get("target")),register=data.get("mode")==="new";
 const bad=m=>send(400,"text/html;charset=utf-8",authPage(target,m));
 if(!/^[a-z0-9_.-]{3,32}$/.test(name)||pass.length<12||pass.length>128)return bad("Check the username and password lengths.");
 const key=req.socket.remoteAddress+":"+name;let attempt=attempts.get(key);if(!attempt||attempt.until<Date.now()){attempt={count:0,until:Date.now()+600000};attempts.set(key,attempt);}if(++attempt.count>15)return bad("Too many attempts. Try again in ten minutes.");
 let account=db.prepare("SELECT * FROM users WHERE login=?").get(name);
 if(register){if(account)return bad("That username is already taken.");const salt=randomBytes(16).toString("hex"),p=await hashPassword(pass,salt,64);const id=randomUUID();
 db.prepare("INSERT INTO users VALUES(?,?,?,?,?)").run(id,name,salt,p.toString("hex"),"staff-"+randomBytes(8).toString("hex")+"@boardroom.local");
 account={id};}else{const p=await hashPassword(pass,account?.salt||"boardroom-dummy-salt",64);if(!account||!timingSafeEqual(p,Buffer.from(account.pass,"hex")))return bad("Username or password did not match.");}
 const session=randomBytes(32).toString("hex");db.prepare("INSERT INTO sessions VALUES(?,?,?)").run(digest(session),account.id,Date.now()+604800000);attempts.delete(key);
 return send(303,"text/plain","",{"Location":target,"Set-Cookie":"br_session="+session+"; HttpOnly; SameSite=Lax; Path=/; Max-Age=604800"+(secure?"; Secure":"")});}
 if(req.method==="POST"&&url.pathname==="/logout"){if(token)db.prepare("DELETE FROM sessions WHERE token=?").run(digest(token));return send(303,"text/plain","",{Location:"/","Set-Cookie":"br_session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"});}
 if(url.pathname!=="/api/events")return json({error:"Page not found."},404);
 if(req.method==="GET"){if(url.searchParams.has("id")){let row=db.prepare("SELECT data FROM tournaments WHERE id=?").get(url.searchParams.get("id"));return row?json(visible(JSON.parse(row.data),u)):json({error:"Unknown tournament."},404);}
 return json({user:u?{name:u.name}:null,events:db.prepare("SELECT id,json_extract(data,'$.name') name,json_extract(data,'$.date') date,json_extract(data,'$.status') status,json_extract(data,'$.format') format,json_extract(data,'$.venue') venue,json_extract(data,'$.time') time,json_array_length(data,'$.players') playerCount,json_array_length(data,'$.rounds') roundCount FROM tournaments ORDER BY rowid DESC").all()});}
 if(req.method!=="POST"||!u)return json({error:"Sign in to continue."},401);
 const a=JSON.parse(await read(req));if(a.type==="create"){const e=newEvent(a,u);db.prepare("INSERT INTO tournaments VALUES(?,?,?)").run(e.id,e.version,JSON.stringify(e));return json(visible(e,u),201);}
 const row=db.prepare("SELECT version,data FROM tournaments WHERE id=?").get(String(a.id));if(!row)return json({error:"Unknown event."},404);const event=JSON.parse(row.data),selfEntry=a.type==="register"&&a.self===true;
 if(selfEntry&&event.players.some(p=>p.uid===u.userId))return json(visible(event,u));
 if(!selfEntry&&row.version!==a.version)return json({error:"Another update was saved. Review and retry."},409);
 if(a.type==="staff"&&a.role!=="Remove"&&!db.prepare("SELECT id FROM users WHERE staff_id=?").get(String(a.email).trim().toLowerCase()))return json({error:"Enter the staff assignment ID shown on the member’s account page."},400);
 const e=apply(event,a,u);const updated=db.prepare("UPDATE tournaments SET version=?,data=? WHERE id=? AND version=?").run(e.version,JSON.stringify(e),e.id,row.version);
 return updated.changes===1?json(visible(e,u)):json({error:"Refresh before saving."},409);
 }catch(err){return json({error:err.message||"Unable to process request."},400);}
}
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url))http.createServer(handle).listen(port,host,()=>console.log("Boardroom is ready at "+origin));
