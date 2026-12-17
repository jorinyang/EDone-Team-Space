import {GalleryHorizontalEnd} from "lucide-react"
import {Btn,call,can,linkTo,useApp,useAction} from "./lib"

export default function ConvertCase({id,part=1}:{id:string,part?:number}){
  const {me,toast}=useApp(),a=useAction()
  if(!can(me,"case.convert")||!can(me,"case.read"))return null
  return <Btn icon={GalleryHorizontalEnd} loading={a.busy} title="摘编当前资料为私人草稿，保留原文出处" onClick={()=>a.run(
    ()=>call("case.convert",{source_id:id,part}),
    r=>{
      toast(r.reused?"打开已有案例草稿":"已创建个人草稿")
      location.href=linkTo("case",{case:r.id,draft:"1",edit:"1",mine:"1"})
    })}>一键转案例</Btn>
}
