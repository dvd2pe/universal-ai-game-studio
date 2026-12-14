// Actual Spector MCP against an independently authored, authorized fixture only.
import http from "node:http";
import assert from "node:assert/strict";
import {Client} from "@modelcontextprotocol/sdk/client/index.js";
import {StdioClientTransport} from "@modelcontextprotocol/sdk/client/stdio.js";
const html='<!doctype html><canvas id="fixture" width="256" height="192"></canvas><script>const g=document.querySelector("canvas").getContext("webgl");const sh=(t,s)=>{let a=g.createShader(t);g.shaderSource(a,s);g.compileShader(a);if(!g.getShaderParameter(a,g.COMPILE_STATUS))throw Error(g.getShaderInfoLog(a));return a};let p=g.createProgram();g.attachShader(p,sh(g.VERTEX_SHADER,"attribute vec2 a;uniform float offset;void main(){gl_Position=vec4(a+vec2(offset,0.),0.,1.);}"));g.attachShader(p,sh(g.FRAGMENT_SHADER,"precision mediump float;uniform vec3 tint;void main(){gl_FragColor=vec4(tint,1.);}"));g.linkProgram(p);g.useProgram(p);let b=g.createBuffer();g.bindBuffer(g.ARRAY_BUFFER,b);g.bufferData(g.ARRAY_BUFFER,new Float32Array([-.4,-.4,.4,-.4,0,.4]),g.STATIC_DRAW);let a=g.getAttribLocation(p,"a");g.enableVertexAttribArray(a);g.vertexAttribPointer(a,2,g.FLOAT,false,0,0);let t=g.getUniformLocation(p,"tint"),o=g.getUniformLocation(p,"offset");function frame(){g.clearColor(.1,.2,.3,1);g.clear(g.COLOR_BUFFER_BIT);g.uniform1f(o,-.4);g.uniform3f(t,1,0,0);g.drawArrays(g.TRIANGLES,0,3);g.uniform1f(o,.4);g.uniform3f(t,0,1,0);g.drawArrays(g.TRIANGLES,0,3);requestAnimationFrame(frame)}requestAnimationFrame(frame)</script>';
const host=http.createServer((req,res)=>{res.setHeader("Content-Type","text/html");res.end(html)});
await new Promise(ok=>host.listen(0,"127.0.0.1",ok));
const transport=new StdioClientTransport({command:process.execPath,args:["dist/index.js"]});
const client=new Client({name:"game-factory-spector-qa",version:"1.0"});
try{
 await client.connect(transport);
 const call=async(name,args={})=>{const r=await client.callTool({name,arguments:args});assert(!r.isError,JSON.stringify(r.content));return r.content.filter(x=>x.type==="text").map(x=>x.text).join("\n")};
 const load=await call("load_url",{url:"http://127.0.0.1:"+host.address().port});
 assert(/Canvases found:\*\* 1/.test(load),load);
 const cap=await call("capture_frame",{quickCapture:true});
 assert(/Draw calls: 2\b/.test(cap),cap);
 assert(/No GL errors detected/.test(cap),cap);
 const draws=await call("get_draw_calls");assert((draws.match(/drawArrays\(/g)||[]).length===2,draws);
 const cmd=Number(draws.match(/\[(\d+)\] drawArrays/)[1]);
 const detail=await call("get_command_details",{commandId:cmd});assert(detail.includes("drawArrays"),detail);
 const context=await call("get_context_info");
 const shaders=await call("get_shaders");
 console.log("SPECTOR_V5_RECEIPT "+JSON.stringify({scope:"authorized synthetic WebGL fixture, no third-party game inspection",capture:cap,draw_calls:2,command_details_verified:true,context_verified:context.includes("WebGL Context Info"),shader_program_response:shaders.slice(0,200),source:"0e8d1fc6d127ed03c1dcc457858682e7de5115d7"}));
}finally{await client.close();host.close()}
