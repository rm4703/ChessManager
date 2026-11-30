import {build} from "esbuild";
import {mkdirSync,copyFileSync,writeFileSync} from "node:fs";
mkdirSync("selfhost/assets",{recursive:true});
const client=await build({stdin:{contents:'import {createRoot} from "react-dom/client";import Home from "./app/page.jsx";createRoot(document.getElementById("app")).render(<Home/>);',resolveDir:process.cwd(),loader:"jsx"},bundle:true,format:"iife",jsx:"automatic",minify:true,write:false,define:{"process.env.NODE_ENV":'"production"',"process.env.NEXT_PUBLIC_BOARDROOM_SELFHOST":'"1"'}});
writeFileSync("selfhost/assets/app.js",client.outputFiles[0].contents);copyFileSync("public/chess-hero.webp","selfhost/assets/chess-hero.webp");copyFileSync("app/globals.css","selfhost/assets/style.css");
writeFileSync("selfhost/assets/index.html",'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Boardroom · Tournament desk</title><link rel="stylesheet" href="/style.css"></head><body><div id="app"></div><script src="/app.js"></script></body></html>');
