"""Synthetic workspace shared by CLI and offline UI demos. Never points at a live site."""
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import contextmanager
from datetime import date,timedelta
import json,os,sys

DOCUMENTS=[
    ('青禾','案例','BOM 清单核对与差异复查','采购和研发使用不同版本的物料清单。先按物料编码和批次匹配，检查数量、单位和差异。无法对应的条目必须交负责人复核，最终保存来源和差异表。'),
    ('知远','案例','把散落的纠偏还原到项目交接中','接手人按原方案排期，漏掉了第二次改期。团队将用户原话、修订原因与取舍放入同一份交接记录。'),
    ('小满','案例','订单跟踪中的异常交付预警','销售和仓库分别维护日期。统一核对承诺日和签收日，未签收的订单保留待核。'),
    ('青禾','案例','管理咨询访谈的证据整理','多人访谈对同一件事有不同解释。按岗位保留原话与互相矛盾的证据，先核实再形成管理建议。'),
    ('青禾','课程','从业务问题到可验证的任务','先确定交付物，再选择适合的协作工具。每一轮都要能回答「怎么知道已经完成」。'),
    ('知远','课程','工作坊讲师手册 · 45 分钟版','导入 5 分钟。示范 12 分钟。独立完成 20 分钟。交叉复核 8 分钟。'),
    ('小满','课程','练习样本与评分说明','提供同一份输入，列出验收要求。每次反馈都要能定位到证据，不按字数给分。'),
    ('青禾','方法论','项目验收核对表','按交付清单检查版本、签收人和验收记录。负责人核对原始证据，口径不一致时必须暂停。'),
    ('知远','方法论','物料差异分级复核方法','核对物料编码与版本。先统一数量单位，再检查替代关系。差异项需人工确认。'),
    ('小满','方法论','业务陪跑复盘提问清单','最早的预期是什么？哪条观察改变了它？下一步用什么证据验收？'),
    ('知远','案例','供应商交货偏差复盘','相同问题反复出现在多张表格。将每次改期和原因放回订单时间线，标明处理人。'),
    ('青禾','案例','AI 大赛作品评审交接','评审结果散落在不同成员的文件夹。按作品编号校验演示资料、授权和复核记录。'),
    ('小满','案例','项目进度与验收分开记录','排期结束时仍有成果未交。运营登记实际投入，负责人依据签收记录单独确认完成度。'),
    ('知远','案例','跨部门材料核价','供应商报价使用不同单位。先保留原始数量，再按统一口径核对差异。'),
    ('小满','案例','用会议原话澄清需求边界','客户会议后对改动范围有分歧。回看听记中的原始约定，按变更项发起复核。'),
    ('青禾','案例','将交付检查表整理成可复用的 Skill','每个项目都从空白文档开始。提取共用步骤，写出输入与验收条件，审核后共享文件清单。'),
    ('知远','案例','仓储现场的质量巡检','照片和记录没有对应关系。将巡检记录与批次、区域和复核结论对应。'),
    ('知远','案例','回看一条错误的验收标准','曾以完成演示代替交付确认。改为核对证据，保留改动原因和前后版本。'),
    ('小满','案例','公开展示前的资料核对','内部草稿含原始报价。基于可展示内容另做独立展稿，检查访问期限和凭证。'),
    ('青禾','案例','评估一次工具登记申请','团队想直接共享个人密钥。改为登记服务地址和说明，每位成员按自己的权限完成连接。'),
    ('知远','案例','把一次试讲沉淀成可查证的案例','复盘只留下结论。补上失败尝试、原始约束和结果边界，核对后才放入团队画廊。'),
    ('青禾','案例','产销协作中的需求预测','不同版本的需求表混在一起。按日期归档，标明预测与正式订单的区别。'),
]
PROCESS=dict(input_count=2,correction_count=1,milestone_count=2,output_count=1,events=[
    dict(kind='user',text='请核对本周订单，找出交付偏差。'),
    dict(kind='correction',text='发货不代表签收。没有签收单的先列为待核。'),
    dict(kind='milestone',text='我已把承诺日和发货日拆开，接下来核对签收单。'),
    dict(kind='decision',text='只从签收凭证判断是否完成。'),
    dict(kind='attempt',text='曾按照发货日标记已交付。'),
    dict(kind='failure',text='拆单发货时一张发货单可能只覆盖部分数量。需要核对明细行。'),
    dict(kind='milestone',text='有两笔订单分批交货，已单独列出未签收的部分。'),
    dict(kind='assistant',text='交付偏差表已整理成三栏，分别记录已签收、分批交货和待核订单。'),
    dict(kind='result',text='保留两笔待核记录，请项目负责人确认。')])
def content(folder):
    for i,(teacher,category,title,body) in enumerate(DOCUMENTS):
        file=folder/teacher/category/(title+'.md')
        file.parent.mkdir(parents=True,exist_ok=True)
        details=''
        if category=='案例':
            problem,_,method=body.partition('。')
            details=('\n\n## 背景\n\n'+problem+'。\n\n## 做法\n\n'+method+
                     '\n\n## 人工复核\n\n负责人逐条核对引用范围和验收条件。'+
                     '\n\n## 验收证据\n\n保留修订前后的两份工作样例，仅供演示。')
        file.write_text('# '+title+'\n\n'+body+details+'\n\n## 使用限制\n\n虚构数据，仅用于演示。\n',encoding='utf-8')
        if category=='案例':
            meta=dict(company='星舟演示团队',industry=['制造业','企业咨询','项目服务'][i%3],role=['业务顾问','项目管理','运营支持','方案咨询'][i%4],stage=['调研','验收','复盘'][i%3],summary=body,
                      kind=['业务改善','协同流程','工具实践','经验复盘'][i%4],featured=body.split('。')[-2] if i in (0,1,2,4,8,11,13,15,17) else '',
                      boundary='示意案例，无真实客户或业务数据。')
            file.with_suffix('.json').write_text(json.dumps(meta,ensure_ascii=False),encoding='utf-8')
@contextmanager
def workspace():
    # A separate process is mandatory because the server resolves its paths at import time.
    if 'server.core' in sys.modules:raise RuntimeError('Start in a new Python process.')
    with TemporaryDirectory(prefix='edone-demo-') as t:
        base=Path(t);docs=base/'docs';data=base/'space'
        os.environ.update(EDONE_ROOT=str(data),EDONE_DOMAIN='team.example.test',EDONE_BIN=str(base/'offline'),
             EDONE_SYNC_DIR=str(base/'sync'),EDONE_FRONTEND=str(Path(__file__).resolve().parents[1]/'web/dist'),
             DING_ADMIN='sample-owner',DING_CORP='sample-corp',DING_KEY='sample-app',DING_SECRET='disabled')
        os.environ.pop('EDONE_MCP_TOKEN',None)
        os.environ.pop('EDONE_YSCOT_SECRET',None)
        from pipeline.markdown import compile_folder
        content(docs)
        compile_folder(docs,data)
        from server import core as C,auth,app
        C.init()
        with C.connection() as db:
            author=auth.ensure_user(db,dict(userid='sample-owner',name='青禾（演示）'))
            reader=auth.ensure_user(db,dict(userid='sample-reader',name='知远（演示）'))
            yield C,C.Context(db,author),C.Context(db,reader)
def seed_ui(C,c,z):
    def call(tool_name,**kwargs):return C.dispatch(c,tool_name,kwargs)
    today=date.today()
    day=lambda n:(today+timedelta(days=n)).isoformat()
    m=C.dispatch(z,'minutes.publish',dict(title='订单访谈 · 交货与签收',source='sampledemo0001',occurred=day(-1),
        summary='核对订单、发货与签收凭证。拆分发货的订单按明细行确认。',transcript='00:00　青禾　如何确认订单已交付？\n00:08　知远　以签收为准，分批发货的部分逐项检查。',confirm_team=True))
    cards=[
        ('background','项目约束与验收标准','EDone','顾问组','以实际签收凭证为依据，区分已交付和待核订单。'),
        ('dialog','订单交付偏差 · 第二版','Codex','顾问电脑',None),
        ('material','交货样本与签收单','EDone','素材库','保留拆单发货的全部批次，核对签收日期与实收数量。'),
        ('session','客户交付改善方案','Claude Code','演示设备','交付物包含改进方案、复核清单和试点记录。汇报前核对。')]
    ids=[]
    for kind,title,agent,device,body in cards:
        payload=dict(body=body) if body else dict(process=PROCESS)
        author=C.Context(c.db,c.user,channel="mcp",scopes=["session.register"]) if not body else c
        ids.append(C.dispatch(author,'session.register',dict(title=title,agent=agent,device=device,kind=kind,**payload))['id'])
    for sid,(x,y) in zip(ids,[(0,20),(385,159),(0,311),(781,159)]):
        call('canvas.place',id=sid,x=x,y=y)
    for i,j in [(0,1),(2,1),(1,3)]:
        e=call('context.attach',source=ids[i],target=ids[j],version=1)
        if j==1:call('context.ack',id=e['id'],sha=call('context.pull',id=e['id'],window=dict(window_tokens=32768,used_tokens=12000))['sha'])
    call('session.publish',id=ids[1],version=1,confirm_team=True)
    call('session.publish',id=ids[2],version=1,confirm_team=True)
    topic=call('topic.create',name='订单交付改善 · 方案共创',purpose='核对访谈与签收证据，补充业务调整建议。')
    for ix,(sid,x,y) in enumerate([(ids[2],70,70),(m['id'],70,372),(ids[1],555,207)]):
        call("topic.place",id=topic["id"],revision=ix+1,session_id=sid,version=1,x=x,y=y)
    for ix,(sid,label) in enumerate([(ids[2],"核对批次"),(m["id"],"确认口径")]):
        call("topic.relate",id=topic["id"],revision=ix+4,source=sid,target=ids[1],label=label)
    call('memory.save',title='签收检查表',body='按订单行核对各批次到货与签收状态。',session_id=ids[1])
    for i,(title,progress,owner,desc) in enumerate([
        ('星舟 · 订单交付改善',65,'青禾','完成交付访谈，待复核拆单数据和签收清单。'),
        ('运营创新大赛',40,'小满','收集可公开的案例，核对来源与授权范围。'),
        ('企业管理诊断',85,'知远','汇总访谈和经营数据，确定问题优先级。')]):
        v=call('project.create',title=title,status="active",description=desc,progress=progress,owner=owner,start=day(-7-i),end=day(8+i),as_of=day(0))
        if i==0:example=v['id']
        for j,task in enumerate(['核对交付样本','复盘试点结果','完成交付验收']):
            call('project.item.add',project_id=v['id'],kind='milestone' if j==2 else 'event',title=task,person=owner,
                start=day(i+j*2)+'T'+str(10+i)+':00',end=day(i+j*2)+'T'+str(11+i)+':00')
        call('project.item.add',project_id=v['id'],kind='staff',title='方案设计与核对',person=owner,hours=6.0)
    for slug,title in [('handoff-review','检查交接内容是否保留用户原话、纠偏与验收标准。'),('order-check','复核承诺日、交付与签收证据。'),('source-audit','核对来源、适用范围及分享权限。')]:
        call('skill.upload',filename='SKILL.md',content='---\nname: '+slug+'\ndescription: '+title+'\n---\n\n'+title+'\n只返回建议，不自动发布。',confirm_team=True)
    call('connector.publish',title='项目资源检索',endpoint='https://resources.example.test/mcp',
         description='在授权的项目案例中查找相关材料。',instructions='仅作演示。请勿向示例地址发送凭证。',confirm_team=True)
    std=call('spec.save',name='项目进度登记',objective='核对项目后记录阶段进度',
        rules='先读取项目及当前版本。写入前核对实际提交记录和完成百分比。',allowed=['project.get','project.progress'],required=['进度'])
    flow=call('workflow.save',name='更新项目进度',spec_id=std['id'],spec_revision=std['revision'],steps=[
        dict(tool='project.get',args={'id':example}),
        dict(tool='approve',note='按实际提交记录核对目标项目、进度与填报日期。'),
        dict(tool='project.progress',args=dict(id='$step.1.id',revision='$step.1.revision',progress='$input.进度',as_of=day(0),status='active'))])
    return dict(topic=topic['id'],cards=ids,meeting=m['id'],workflow=flow['id'],project=example)
