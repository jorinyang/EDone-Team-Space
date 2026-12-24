// Only explicitly selected, visible content crosses the local review boundary.
// The source id is hashed in the browser. No raw envelope or tool output is uploaded.
const kinds=new Set(["user","correction","assistant","milestone","decision","constraint","failure","attempt","next","result"])
function requireThat(ok,message){if(!ok)throw new Error(message)}
const hidden=new Set(["analysis","reasoning","thinking","redacted_thinking","tool_use","tool_call","tool_result"])
function visible(row){
  return row&&typeof row==="object"&&!row.hidden&&row.visible!==false&&!row.isMeta&&!row.isSidechain&&
    !row.isHidden&&!row.internal&&row.visibility!=="hidden"&&row.visibility!=="internal"&&
    !hidden.has(row.channel) &&
    !hidden.has(row.phase) && (!row.recipient||row.recipient==="all")
}
function textOnly(value){
  if(typeof value==="string")return value
  requireThat(Array.isArray(value),"可见消息缺少正文")
  const parts=[]
  for(const part of value){
    requireThat(part&&typeof part==="object","未知的消息片段")
    if(!visible(part))continue
    if(["thinking","reasoning","redacted_thinking","tool_use","tool_result","tool_call"].includes(part?.type))continue
    requireThat(["text","input_text","output_text"].includes(part?.type)&&typeof part.text==="string",
      "所选消息包含附件或未知片段。请先核对附件，另行准备纯文字审阅稿")
    parts.push(part.text)
  }
  return parts.join("")
}
export function selectedHistory(text){
  const raw=text.replace(/^\uFEFF/,"")
  requireThat(raw.trim(),"文件为空")
  let entries,envelope
  try{
    let j
    try{j=JSON.parse(raw)}catch{j=raw.split(/\r?\n/).filter(l=>l.trim()).map(l=>JSON.parse(l))}
    envelope=!Array.isArray(j)&&(j.events||j.messages)?j:null
    entries=envelope?j.events||j.messages:Array.isArray(j)?j:[j]
  }catch{throw Error("文件不是完整的 JSON 或 JSONL，未导入任何内容")}
  requireThat(Array.isArray(entries)&&entries.length&&entries.length<=100000&&entries.every(x=>x&&typeof x==="object"),"会话记录数量或格式不符")
  const ids=new Set()
  const families=new Set()
  const results=[]
  const users=[]
  function addId(id){
    if(id==null)return
    requireThat(typeof id==="string"&&id.trim()&&id.length<512,"来源编号无效")
    ids.add(id)
  }
  if(envelope){
    requireThat(visible(envelope)&&!(envelope.events&&envelope.messages),"审阅稿来源不完整或被标为非公开")
    addId(envelope.sourceId);addId(envelope.sessionId);addId(envelope.session_id)
  }
  const normalized=envelope?.format==="edone.visible.v1"
  if(normalized)requireThat(["DSH","Claude Code","Codex","manual"].includes(envelope.host)&&!!envelope.sourceId,"预处理稿缺少框架或来源标识")
  let headers=0
  for(const row of entries){
    addId(row.sessionId)
    addId(row.session_id)
    if(row.type==="session_meta"){
      headers++
      families.add("Codex");addId(row.payload?.id)
    }else if(row.type==="session"){
      requireThat(row.version===4,"无法识别此 DSH 记录版本")
      headers++;families.add("DSH");addId(row.id)
    }else if(row.type==="response_item"||row.type==="event_msg"){
      families.add("Codex")
      if(row.payload?.type==="user_message"&&visible(row)&&visible(row.payload))users.push(row.payload.message)
    }else if(["user/message","assistant/message"].includes(row.type))families.add("DSH")
    else if(["user","assistant"].includes(row.type)&&row.message)families.add("Claude Code")
  }
  requireThat(ids.size<=1&&families.size<=1,"文件混入多个会话或框架，请先拆分")
  const host=normalized?envelope.host:Array.from(families)[0]||"manual"
  requireThat(!normalized||!families.size,"预处理稿混入原始记录")
  requireThat(!envelope?.host||host===envelope.host,"请使用带来源编号的完整导出或标准预处理稿")
  if(!normalized&&["Codex","DSH"].includes(host))requireThat(headers===1,"需要唯一的会话版本头")
  if(host!=="manual")requireThat(ids.size===1,"无法验证原会话编号，请选择带标识的完整导出")
  function push(kind,content){
    requireThat(kinds.has(kind),"未知的可见事件类型，请改用明确标注的文字稿")
    const text=textOnly(content)
    if(!text.trim())return
    requireThat(!/<(?:think|analysis|reasoning|thinking|tool_call|tool_result|system-reminder)(?:[ >])/i.test(text),
      "正文含有非公开片段，请先整理可见内容")
    results.push({kind,text})
  }
  let matched=0
  for(const row of entries){
    if(!visible(row))continue
    if(normalized){
      requireThat(!row.role&&!row.type&&typeof row.text==="string","预处理稿格式错误")
      push(row.kind,row.text)
    }else if(host==="DSH"){
      const msg=row.data
      if(!visible(msg))continue
      if(row.type==="user/message"&&msg.source?.kind==="user"&&visible(msg.source)){
        requireThat(msg.role==="user","DSH 用户来源不一致")
        push("user",msg.content)
      }
      if(row.type==="assistant/message"&&visible(msg.message)){
        requireThat(!msg.message.role||msg.message.role==="assistant","DSH 答复身份不一致")
        push("assistant",msg.message.content)
      }
    }else if(host==="Claude Code"){
      if(!["user","assistant"].includes(row.type))continue
      const m=row.message
      requireThat(ids.has(row.sessionId)&&m?.role===row.type,"Claude Code 来源或内外身份不一致")
      if(visible(m))push(m.role,m.content)
    }else if(host==="Codex"){
      const m=row.payload
      if(row.type!=="response_item"||m?.type!=="message"||!visible(m))continue
      if(m.role==="user"){
        const t=textOnly(m.content)
        if(matched<users.length&&t===users[matched]){push("user",t);matched++}
        else requireThat(t.trimStart().startsWith("<environment_context>")&&t.trimEnd().endsWith("</environment_context>"),"用户输入与原始事件不一致，不能确认可见范围")
      }
      if(m.role==="assistant"&&[undefined,null,"final_answer","final","commentary","milestone"].includes(m.phase))
        push(["commentary","milestone"].includes(m.phase)?"milestone":"assistant",m.content)
    }else{
      if(["tool","tool_result","system","developer","reasoning","thinking","log"].includes(row.role||row.kind||row.type))continue
      requireThat((!row.kind||!row.role||row.kind===row.role)&&(!row.type||row.type==="message"||row.type===(row.role||row.kind)),"可见事件身份不一致")
      push(row.kind||row.role,row.text??row.content)
    }
  }
  requireThat(matched===users.length,"缺少配对的用户消息")
  requireThat(results[0]?.kind==="user","原话不完整，请勿把输出或环境说明当作用户输入")
  requireThat(results.length<=4000,"超过 4,000 条，请按任务拆分会话")
  if(host!=="manual")requireThat(results.some(e=>e.kind==="assistant"||e.kind==="milestone"),"所选会话缺少可见答复")
  const result={host,events:results,sourceId:Array.from(ids)[0]||"",total:entries.length}
  if(normalized&&host==="manual"&&typeof envelope.suggestedTitle==="string"&&
    envelope.suggestedTitle.trim()&&envelope.suggestedTitle.length<=140&&!/[\x00-\x1f\x7f]/.test(envelope.suggestedTitle)){
    result.suggestedTitle=envelope.suggestedTitle
  }
  if(normalized&&envelope.selected_sha256){
    requireThat(/^[0-9a-f]{64}$/.test(envelope.selected_sha256),"审阅稿校验值无效")
    result.selectedHash=envelope.selected_sha256
  }
  return result
}
