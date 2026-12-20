// Runs only inside the disposable, internal-only acceptance network.
// Return distinct protocol shapes. Never log the question, headers or credentials.
const http=require("node:http");
const port=8096;
if(process.argv.includes("relay")){
  http.createServer((req,res)=>{
    if (!/^\/(v1\/|health$)/.test(req.url))return res.writeHead(404).end();
    const upstream=http.request({hostname:"gateway",port:8080,path:req.url,method:req.method,
      headers:{...req.headers,host:"gateway:8080"}},r=>{
        res.writeHead(r.statusCode,r.headers);
        r.pipe(res);
      });
    upstream.on("error",()=>res.writeHead(503).end());
    req.pipe(upstream);
  }).listen(19328,"0.0.0.0");
}else{
  http.createServer((req,res)=>{
    let buf="";
    req.on("data",c=>buf+=c);
    req.on("end",()=>{
      const body=buf?JSON.parse(buf):{};
      const url=new URL(req.url,"http://fixture");
      const model=body.model||url.pathname.split("/models/")[1]?.split(":")[0]||"gpt-4o";
      const mockCredential=String(req.headers.authorization||req.headers["x-api-key"]||
        req.headers["x-goog-api-key"]||url.searchParams.get("key")||"");
      const channel=mockCredential.match(/fixture-([a-z0-9]+)-only/)?.[1];
      if(!channel)return res.writeHead(401).end();
      const text=channel==="demo"?"83":"ok-"+channel;
      const stream=body.stream||url.pathname.includes("streamGenerateContent");
      const write=obj=>{res.writeHead(200,{"Content-Type":"application/json"});res.end(JSON.stringify(obj))};
      const begin=()=>res.writeHead(200,{"Content-Type":"text/event-stream","Cache-Control":"no-cache"});
      const event=(obj,tag=false)=>res.write((tag?"event: "+obj.type+"\n":"")+"data: "+JSON.stringify(obj)+"\n\n");
      console.log(channel,url.pathname,stream?"stream":"json");
      if(url.pathname.endsWith("/count_tokens"))return write({input_tokens:26});
      if(url.pathname.endsWith("/messages")){
        const msg={id:"msg_synthetic",role:"assistant",type:"message",model,content:[],stop_reason:null,stop_sequence:null,
          usage:{input_tokens:26,output_tokens:0}};
        if(!stream)return write({...msg,content:[{type:"text",text}],stop_reason:"end_turn",usage:{input_tokens:26,output_tokens:2}});
        begin();
        event({type:"message_start",message:msg},true);
        event({type:"content_block_start",index:0,content_block:{type:"text",text:""}},true);
        event({type:"content_block_delta",index:0,delta:{type:"text_delta",text}},true);
        event({type:"content_block_stop",index:0},true);
        event({type:"message_delta",delta:{stop_reason:"end_turn",stop_sequence:null},usage:{output_tokens:2}},true);
        event({type:"message_stop"},true);
        return res.end();
      }
      if(url.pathname.includes("GenerateContent")||url.pathname.endsWith(":generateContent")){
        const obj={modelVersion:model,candidates:[{index:0,content:{role:"model",parts:[{text}]},finishReason:"STOP"}],
          usageMetadata:{promptTokenCount:26,candidatesTokenCount:2,totalTokenCount:28}};
        if(!stream)return write(obj);
        begin();event(obj);return res.end();
      }
      if(!url.pathname.endsWith("/chat/completions"))return res.writeHead(404).end();
      const base={id:"chatcmpl-lab",created:Math.floor(Date.now()/1000),object:"chat.completion",model};
      const usage={prompt_tokens:26,completion_tokens:2,total_tokens:28};
      const first=body.tools?.[0]?.function;
      if(first?.name==="demo_lookup"){
        const tool_calls=[{id:"call_synthetic",type:"function",function:{name:first.name,arguments:'{"demo":true}'}}];
        return write({...base,choices:[{index:0,message:{role:"assistant",content:null,tool_calls},finish_reason:"tool_calls"}],usage});
      }
      if(!stream)return write({...base,choices:[{index:0,message:{role:"assistant",content:text},finish_reason:"stop"}],usage});
      begin();
      const chunk=d=>event({...base,object:"chat.completion.chunk",...d});
      chunk({choices:[{index:0,delta:{role:"assistant",content:text},finish_reason:null}]});
      chunk({choices:[{index:0,delta:{},finish_reason:"stop"}]});
      chunk({choices:[],usage});
      res.end("data: [DONE]\n\n");
    });
  }).listen(port,"0.0.0.0");
}
