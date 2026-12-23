"""Read one approved local checklist. No remote fetch, macros, formulas, or recurring-event expansion."""
from __future__ import annotations
from datetime import date, datetime, timedelta, timezone
import base64,binascii,csv,io,zipfile
from xml.etree import ElementTree as ET
from .core import *
from . import auth,projects,document_text,materials,handoffs,knowledge

TZ=timezone(timedelta(hours=8))
MAX_ROWS=200
FMAX=8*1024**2
Year=Annotated[int,Field(ge=1900,le=2200)]
Encoded=Annotated[RawText,Field(max_length=11184812)]
Text=Annotated[RawText,Field(max_length=250000)]
Name=Annotated[str,Field(max_length=200)]

def local_minute(value:str)->str:
    # Project previews display local timestamps with a space. Canonicalize at
    # the shared input boundary, before matching, conflict checks and signing.
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}",value):
        return value.replace(" ","T")
    return value

Day=Annotated[str,Field(max_length=50),AfterValidator(local_minute)]

class Task(Model):
    title:Name=""
    person:Name=""
    start:Day=""
    end:Day=""
    phase:Label=""
    kind:Literal['','event','milestone']=''
    operation:Literal['auto','cancel','add','change']='auto'
    ref:Annotated[str,Field(max_length=240)]=""
    item:Label=""
    position:Label=""
    warning:Annotated[str,Field(max_length=260)]=""

FIELDS={
    "title":("任务","事项","标题","任务名称","具体任务/动作","任务/动作","具体任务","节点","活动名称","任务内容","日程","工作内容","项目任务","title","task","summary"),
    "person":("人","负责人","责任人","责任人（角色·人名）","执行人","执行人员","责任方","主责","主负责人","主责老师","owner","person"),
    "phase":("阶段","环节","实施阶段","所属阶段","phase","stage"),
    "start":("开始","日期","起始日期","开始日期","开始时间","计划日期","执行日期","计划开始","计划开始时间","start","date"),
    "end":("结束","截止时间","截止日期","结束时间","结束日期","计划结束","计划结束时间","end"),
    "time":("时间","时段","时间段","time"),
    "ref":("任务编号","任务id","唯一标识","任务标识","uid","ref"),
    "item":("edone编号","原日程id","item"),
    "kind":("类别","类型","任务类型","kind"),
    "operation":("变更","状态","操作","调整","operation","status")}
def norm(v):return re.sub(r"[\s：:]+","",v.lower().replace("(","（").replace(")","）"))
COLUMNS={norm(alias):name for name,list_ in FIELDS.items() for alias in list_}

def normalize_date(v,year):
    v=v.strip().replace("年","-").replace("月","-").replace("日","").replace("：",":")
    if not v:return ""
    v=re.sub(r"（?周[一二三四五六日天]）?$","",v).strip()
    # Only treat plausible modern Excel serial dates in date columns as dates.
    if re.fullmatch(r"\d{5}(?:\.\d+)?",v) and 30000<=float(v)<90000:
        dt=datetime(1899,12,30)+timedelta(minutes=round(float(v)*1440))
        return dt.isoformat(timespec="minutes") if dt.hour or dt.minute else dt.date().isoformat()
    m=re.fullmatch(r"(?:(\d{4})[./-])?(\d{1,2})[./-](\d{1,2})(?:[ T]+(\d{1,2}):(\d{2})(?::00)?)?",v)
    if not m or not (m[1] or year):return v
    result=f"{int(m[1] or year):04d}-{int(m[2]):02d}-{int(m[3]):02d}"
    return result+(f"T{int(m[4]):02d}:{m[5]}" if m[4] else "")

def parse_clock(v):
    v=v.strip().replace("：",":")
    if re.fullmatch(r"0?\.\d+",v):
        minutes=round(float(v)*1440)
        return f"{minutes//60:02d}:{minutes%60:02d}"
    m=re.fullmatch(r"(\d{1,2}):(\d{2})(?::00)?",v)
    return f"{int(m[1]):02d}:{m[2]}" if m else ""

def as_task(data,position,year):
    g=lambda k:data.get(k,'').strip()
    warnings=[]
    def field(k,limit):
        if len(g(k))>limit:warnings.append("字段过长，请精简")
        return g(k)[:limit]
    start=normalize_date(g('start'),year)
    end=normalize_date(g('end'),year)
    if parse_clock(end) and len(start)>=10:end=start[:10]+'T'+parse_clock(end)
    timing=g("time")
    if timing and timing not in ("全天","全日","-","—"):
        fields=re.split(r"\s*(?:-|—+|~|～|至|–)\s*",timing)
        clocks=list(map(parse_clock,fields))
        if len(start)==10 and len(fields)<=2 and all(clocks):
            if len(fields)==2:
                if end and len(end)!=10:warnings.append("结束时段不明确")
                else:end=(end or start)+'T'+clocks[1]
            start+='T'+clocks[0]
        else:warnings.append("请核对时段 "+timing[:26])
    action=g("operation").lower()
    if action in ("撤销","取消","已取消","cancel","cancelled"):op="cancel"
    elif action in ("新增","add"):op="add"
    elif action in ("改期","修改","调整","change"):op="change"
    else:
        op="auto"
        if action not in ("","auto","planned","计划","已排期","待执行","待办","未开始"):warnings.append("请核对状态 "+action[:16])
    kind=g('kind').lower()
    if kind in ('里程碑','milestone','节点'):kind='milestone'
    elif kind in ('event','日程','活动','会议','任务'):kind='event'
    elif kind:kind='';warnings.append("需核对任务类型")
    if len(start)>50 or len(end)>50:warnings.append("日期过长")
    return Task(title=field('title',200),person=field('person',200),phase=field("phase",100),ref=field("ref",240),
                item=field("item",100),position=position[:100],start=start[:50],end=end[:50],kind=kind,
                operation=op,warning=" · ".join(dict.fromkeys(warnings))[:260])

def xlsx(raw):
    materials.check_file("schedule.xlsx",raw)
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if "xl/workbook.xml" in z.namelist():
                props=document_text.xml(z,"xl/workbook.xml").find("{*}workbookPr")
                require(props is None or props.get("date1904","false") not in ("1","true"),"1904 日期系统请先另存为 CSV。",422)
        for name,text in document_text._office(raw,".xlsx"):
            yield name.split(" · ")[0],name,text.split("\t")
    except (KeyError,ValueError,IndexError,RuntimeError,ET.ParseError,zipfile.BadZipFile):
        raise Problem(422,"无法读取工作表，请另存为 CSV 后重试") from None

def table(text):
    text=text.strip("\ufeff\r\n ")
    require("\0" not in text and not re.search(r"(?i)^(?:https?|webcal)://",text),
            "只读取选定文件或粘贴的清单，不抓取日历链接。请选用本地 ICS。",422)
    choices=("\t","|",",","，",";")
    delimiter=max(choices,key=lambda d:max([line.count(d) for line in text.splitlines()[:18]] or [0]))
    try:
        for n,cells in enumerate(csv.reader(io.StringIO(text),delimiter=delimiter,strict=True),1):
            if not cells:continue
            if delimiter=="|" and all(re.fullmatch(r"[ :\-]*",c) for c in cells):continue
            yield "清单",f"第 {n} 行",cells
    except csv.Error:raise Problem(422,"清单分隔符或引号有误，请检查 CSV。") from None

def from_table(groups,year,sheet):
    available={};headers={};extra=[]
    for name,position,cells in groups:
        columns={COLUMNS[norm(value)]:i for i,value in enumerate(cells) if norm(value) in COLUMNS}
        if "title" in columns and ("start" in columns or "person" in columns):
            headers[name]=columns
            available.setdefault(name,[])
            continue
        if name not in headers:continue
        fields={k:cells[i] for k,i in headers[name].items() if i<len(cells)}
        if not any(fields.get(k,"").strip() for k in ("title","person","start","end","operation")):continue
        if len(available[name])>=MAX_ROWS:
            if name not in extra:extra.append(name)
            continue
        available[name].append(as_task(fields,position,year))
    keys=[k for k in available if available[k]]
    require(keys,"没有找到任务表头。至少应包含任务和日期或负责人，请使用示例表头。",422)
    selected=sheet or keys[0]
    require(selected in keys,"请重新选择有效工作表",422)
    require(selected not in extra,"每次最多 200 行，请拆分清单",413)
    return dict(tasks=available[selected],sheets=keys,sheet=selected)

def ical_dt(key,value):
    at=key.split(";")
    require(all(k in ("TZID=ASIA/SHANGHAI","TZID=ASIA/CHONGQING","TZID=UTC","VALUE=DATE","VALUE=DATE-TIME") for k in at[1:]),
            "仅支持北京时间和 UTC，请先将其他时区转换。",422)
    try:
        if re.fullmatch(r"\d{8}",value):
            return date(int(value[:4]),int(value[4:6]),int(value[6:])).isoformat()
        require(re.fullmatch(r"\d{8}T\d{6}Z?",value),"日历日期格式有误",422)
        d=datetime.strptime(value.rstrip("Z"),"%Y%m%dT%H%M%S")
        if value.endswith("Z") or "TZID=UTC" in at:d=d.replace(tzinfo=timezone.utc).astimezone(TZ)
        require(not d.second,"日程精确到分钟，请复核秒数。",422)
        return d.replace(tzinfo=None).isoformat(timespec="minutes")
    except (ValueError,OverflowError):raise Problem(422,"请检查 ICS 中的起止日期") from None

def ical(text,project):
    tasks=[];event=None
    for line in re.sub(r"\r?\n[ \t]","",text).splitlines():
        key,_,value=line.partition(":")
        key=key.upper()
        if key=="BEGIN" and value.upper()=="VEVENT":event={};continue
        if event is None:continue
        if key=="END" and value.upper()=="VEVENT":
            item=""
            ref=event.get("UID","")
            code,_,domain=ref.partition("@")
            if domain==auth.HOSTS["project"] and re.fullmatch(r"i_[\w-]+",code):item=code
            title=event.get("SUMMARY","").replace("\\,",",").replace("\\;",";").replace("\\n"," ").replace("\\\\","\\")
            if item:title=title.removeprefix(project["title"]+" · ")
            end=event.get("DTEND","")
            if len(end)==10:
                require(end>event.get("DTSTART",""),"请检查全天日程的非包含结束日期",422)
                end=(date.fromisoformat(end)-timedelta(days=1)).isoformat()
                if end==event.get("DTSTART"):end=""
            data=dict(title=title,start=event.get("DTSTART",""),end=end,ref=digest(ref) if ref and not item else "",item=item,
                       person=event.get("X-EDONE-PERSON",""),operation='cancel' if event.get("STATUS")=="CANCELLED" else "auto")
            tasks.append(as_task(data,f"日历第 {len(tasks)+1} 项",None))
            event=None;continue
        name=key.split(';')[0]
        require(name not in ('RRULE','RDATE','EXDATE','EXRULE','RECURRENCE-ID','DURATION'),"请先将重复日程或时长规则展开为单次起止时间。",422)
        if name in ("DTSTART","DTEND"):event[name]=ical_dt(key,value)
        elif name in ("UID","SUMMARY","X-EDONE-PERSON","STATUS"):event[name]=value
    require(tasks and event is None and "END:VCALENDAR" in text,"未找到完整的 ICS 单次日程",422)
    return dict(tasks=tasks,sheets=[],sheet='')

def approved(c,id):
    c.need("kb.read");c.need("kb.download")
    r=knowledge.doc_info(c,id)
    require(r.get("reusable",True),"请选择已获团队复用许可的资料。")
    require(not r['restricted'] and r.get("scope","team")=="team","请选择已获准的团队资料。私人文件不直接生成公共排期。")
    return r

@tool("project.extract","只读解析一份执行清单。可选一个获准的团队 document、粘贴 CSV/TSV 或提供本地 XLSX、ICS 文件。缺年份时应核对 year。",False,projects.EDIT)
def extract(c,project_id:Identifier,text:Text="",filename:Label="",data_base64:Encoded="",document:Identifier|None=None,
            year:Year|None=None,sheet:Label=""):
    c.need("project.get")
    p=projects.project(c,project_id)
    require(sum(map(bool,(text,data_base64,document)))==1,"请选择一种清单来源",422)
    fmt=Path(filename).suffix.lower().strip(".")
    raw=b"";sha=""
    if document:
        item=approved(c,document)
        path=knowledge.file_path(item)
        require(path.is_file() and 0<path.stat().st_size<=FMAX,"资料尚未同步或大于 8 MiB，请选用其中一份清单。",422)
        raw=path.read_bytes();sha=item["sha"]
        require(sha==digest(raw),"知识库原件已变化",409)
        fmt=item['format'].lower().strip('.')
    elif data_base64:
        try:raw=base64.b64decode(data_base64,validate=True)
        except (binascii.Error,ValueError):raise Problem(422,"请检查文件编码") from None
    require(len(raw)<=FMAX,"清单超过 8 MiB",413)
    if fmt=="xlsx":
        require(raw,"请上传 Excel 原件",422)
        result=from_table(xlsx(raw),year,sheet)
    else:
        if raw:
            require(fmt in ("txt","csv","tsv","md","ics"),"请选用 XLSX、CSV、TSV、Markdown 表格或 ICS",422)
            try:text=raw.decode("utf-8-sig")
            except UnicodeError:
                try:text=raw.decode("gb18030")
                except UnicodeError:raise Problem(422,"文本文件需使用 UTF-8 或 GB18030") from None
        require(len(text)<=250000,"请拆分较长的清单",413)
        result=ical(text,p) if text.lstrip().startswith("BEGIN:VCALENDAR") else from_table(table(text),year,sheet)
    require(0<len(result['tasks'])<=MAX_ROWS,"每次最多处理 200 项",413)
    result["tasks"]=[r.model_dump() for r in result['tasks']]
    handoffs.confidential(dump(result['tasks']))
    return dict(**result,document=document or "",source_sha=sha,timezone="Asia/Shanghai",published=False)
