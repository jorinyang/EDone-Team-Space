// Read a small, explicitly selected document in this browser. No network or
// external relationships. Larger/non-text files can still have a manual note.
const max=4*1024*1024
const utf8=new TextDecoder('utf-8',{fatal:true})
const manual='未自动提取正文。可以粘贴需要整理的片段，或填写说明后保存原件。'

async function office(data:ArrayBuffer,word:boolean){
  const v=new DataView(data)
  const u16=(i:number)=>v.getUint16(i,true)
  const u32=(i:number)=>v.getUint32(i,true)
  let end=data.byteLength-22
  while(end>=0&&end>=data.byteLength-65557&&u32(end)!==0x06054b50)end--
  if(end<0||end<data.byteLength-65557||u16(end+10)>5000||u32(end)!==0x06054b50)throw Error()
  let pos=u32(end+16),total=0
  const entries=new Map<number,Uint8Array>()
  for(let i=0;i<u16(end+10);i++){
    if(u32(pos)!==0x02014b50||u16(pos+8)&1)throw Error()
    const name=utf8.decode(new Uint8Array(data,pos+46,u16(pos+28)))
    const slide=name.match(/^ppt\/slides\/slide([1-9]\d{0,3})\.xml$/)
    const part=word?(name==='word/document.xml'?1:0):Number(slide?.[1]||0)
    if(part){
      const offset=u32(pos+42),method=u16(pos+10),len=u32(pos+20),size=u32(pos+24)
      const start=offset+30+u16(offset+26)+u16(offset+28)
      if(entries.size>=120||entries.has(part)||u32(offset)!==0x04034b50||start+len>end||
         (total+=size)>max||!size||![0,8].includes(method))throw Error()
      let buf=new Uint8Array(data,start,len)
      if(method===8){
        const reader=new Blob([buf]).stream().pipeThrough(new DecompressionStream("deflate-raw")).getReader()
        buf=new Uint8Array(size)
        let n=0
        try{
          for(;;){
            const {done,value}=await reader.read()
            if(done)break
            if(n+value.length>size)throw Error()
            buf.set(value,n);n+=value.length
          }
          if(n!==size)throw Error()
        }finally{await reader.cancel()}
      }
      if(buf.byteLength!==size)throw Error()
      entries.set(part,buf)
    }
    pos+=46+u16(pos+28)+u16(pos+30)+u16(pos+32)
    if(pos>end)throw Error()
  }
  const output:string[]=[]
  for(const [n,buf] of [...entries].sort(([a],[b])=>a-b)){
    const xml=utf8.decode(buf)
    if(/<!DOCTYPE|<!ENTITY|<\?xml-stylesheet/i.test(xml))throw Error()
    const doc=new DOMParser().parseFromString(xml,"application/xml")
    if(doc.getElementsByTagName('parsererror').length)throw Error()
    if(!word&&doc.documentElement.getAttribute('show')==='0')continue
    const ns=word?'http://schemas.openxmlformats.org/wordprocessingml/2006/main':'http://schemas.openxmlformats.org/drawingml/2006/main'
    const lines=Array.from(doc.getElementsByTagNameNS(ns,'p'),p=>
      Array.from(p.getElementsByTagNameNS(ns,'t'),t=>t.textContent||'').join('')).filter(line=>line.trim())
    if(lines.length)output.push((word?'':'第 '+n+' 张幻灯片\n')+lines.join('\n'))
  }
  return output.join('\n\n')
}

export async function extractText(file:File){
  const ext=file.name.split('.').pop()?.toLowerCase()
  let text=''
  try{
    if(['md','txt','csv'].includes(ext||'')&&file.size<=max)text=utf8.decode(await file.arrayBuffer())
    else if(ext==='docx'||ext==='pptx')text=await office(await file.arrayBuffer(),ext==='docx')
  }catch{return {text:'',hint:manual}}
  if(!text.trim()||text.includes('\0'))return {text:'',hint:manual}
  if(text.length>160000)return {text:text.slice(0,160000),hint:'仅载入前 16 万字。请核对范围，原件保留完整内容。'}
  return {text,hint:'已在本机提取文字，请核对顺序、遗漏和敏感信息。图片、批注和排版可能没有保留。'}
}

export async function encodeOriginal(file:File){
  const data=new Uint8Array(await file.arrayBuffer())
  let raw=''
  for(let i=0;i<data.length;i+=16384)raw+=String.fromCharCode(...data.subarray(i,i+16384))
  return btoa(raw)
}
