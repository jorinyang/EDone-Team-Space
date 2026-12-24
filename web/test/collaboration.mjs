import test from "node:test"
import {strict as assert} from "node:assert"
import {selectedHistory} from "../src/coSource.js"

const parse=obj=>selectedHistory(JSON.stringify(obj))
const text=(value,flags={})=>({type:"text",text:value,...flags})
const manual=[{kind:"user",text:" A \n"},{kind:"assistant",text:" B "}]
const dsh=[
  {type:"session",version:4,id:"dsh_A"},
  {type:"user/message",data:{source:{kind:"user"},role:"user",content:[text(" A \n")]}},
  {type:"assistant/message",data:{message:{role:"assistant",content:[text(" B ")]}}}
]
const m=(role,content)=>({type:role,sessionId:"claude_A",message:{role,content}})
const codex=(role,value,overrides={})=>({type:"response_item",payload:{role,type:"message",content:[text(value)],...overrides}})
const turns=[
  {type:"session_meta",payload:{id:"codex_A"}},
  codex("user","<environment_context>ignored</environment_context>"),
  codex("user"," A \n"),
  {type:"event_msg",payload:{type:"user_message",message:" A \n"}},
  codex("assistant","not visible",{phase:"analysis"}),
  codex("assistant"," B ",{phase:"final_answer"})
]
test("selected raw formats preserve the visible text, order and origin",()=>{
  for(const [rows,host,id] of [[dsh,"DSH","dsh_A"],[turns,"Codex","codex_A"],
    [[m("user"," A \n"),m("assistant",[text(" B ")])],"Claude Code","claude_A"]]){
    const r=selectedHistory("\uFEFF"+rows.map(x=>JSON.stringify(x)).join("\r\n"))
    assert.deepEqual(r.events,manual)
    assert.equal(r.host,host)
    assert.equal(r.sourceId,id)
  }
})
test("excluded fields, hidden containers, phases, fragments and tools never become evidence",()=>{
  const hidden=text("discard",{visible:false})
  const extra=[hidden,text("discard",{phase:"redacted_thinking"}),text("discard",{channel:"tool_result"}),{type:"thinking",thinking:"discard"},{type:"tool_result",content:"discard"}]
  const data={message:{role:"assistant",content:[...extra,text(" B ")]}}
  assert.deepEqual(parse([...dsh.slice(0,2),{type:"assistant/message",data:{...data,hidden:true}},
    {type:"assistant/message",data}]).events,manual)
  assert.deepEqual(parse([m("user"," A \n"),m("assistant",[...extra,text(" B ")]),
    {...m("assistant","discard"),isSidechain:true}]).events,manual)
  assert.deepEqual(parse([...turns.slice(0,-1),codex("assistant",null,{content:[...extra,text(" B ")]})]).events,manual)
  assert.throws(()=>parse({events:manual,visible:false}))
  assert.throws(()=>parse({messages:manual,hidden:true}))
  assert.throws(()=>parse([{kind:"user",role:"system",content:"internal"}]))
})
test("prepared handoff has explicit origin, duplicate corrections stay distinct",()=>{
  const events=[...manual,...Array(2).fill({kind:"correction",text:"精确到行"})]
  const raw={format:"edone.visible.v1",host:"DSH",sourceId:"A123",events}
  assert.deepEqual(parse(raw),{host:"DSH",sourceId:"A123",events,total:4})
  assert.throws(()=>parse({...raw,format:"unknown"}))
  assert.throws(()=>parse({...raw,sourceId:""}))
  assert.throws(()=>parse({...raw,events:[...events,...dsh]}))
})
test("reject mixed, interrupted, unpaired, malformed and nontext records",()=>{
  for(const rows of [
    [...dsh,...dsh],dsh.slice(1),[...dsh,...turns],turns.filter(t=>t.type!=="event_msg"),
    [...turns,codex("user","orphan")],[...turns,codex("user","<environment_context>unclosed")],
    [m("user","a"),{...m("assistant","b"),sessionId:"x"}],
    [m("user","a"),{...m("assistant","b"),type:"user"}],
    [m("user","a"),m("assistant",[{type:"image",source:"data"}])],
    [...manual,{kind:"assistant",text:"<thinking>unwanted</thinking>"}],
    [{kind:"assistant",text:"missing user"}],[{kind:"user",text:" "}],[{type:"log-only"}]
  ])assert.throws(()=>parse(rows))
  assert.throws(()=>selectedHistory(JSON.stringify(manual[0])+"\n{"))
})
test("only manually prepared visible notes can suggest a one-line editable title",()=>{
  const note={format:"edone.visible.v1",host:"manual",sourceId:"one",events:manual,suggestedTitle:"签收说明"}
  assert.equal(parse(note).suggestedTitle,"签收说明")
  assert.deepEqual(parse(note).events,manual)
  for(const delta of [{format:"other"},{host:"DSH"},{suggestedTitle:"  "},
    {suggestedTitle:"a".repeat(141)},{suggestedTitle:"a\nb"}]){
    assert.equal(parse({...note,...delta}).suggestedTitle,undefined)
  }
})
