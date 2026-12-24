import MarkdownView from "react-markdown"
import remarkGfm from "remark-gfm"
import {ExternalLink} from "lucide-react"

export default function MarkdownBody({text}:{text:string}){
  return <MarkdownView remarkPlugins={[remarkGfm]} skipHtml
    components={{img:({alt})=><em>{alt||'原文图片'}</em>,a:({href,children})=>href?.startsWith('https://')?<a href={href} rel="noreferrer noopener" target="_blank">{children}<ExternalLink size={12}/></a>:<>{children}</>}}>{text}</MarkdownView>
}
