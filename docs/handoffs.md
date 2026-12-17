# 从交接摘要读到协作原文

收到一条「已更新交付表」时，先确认是谁用什么工具、在哪台设备上提交的，再确认哪些文字确实保存了。

## 找版本

连接自托管域名下的 `https://mcp.team.example.test/mcp`，使用你的团队配置替换保留域名。原生客户端建议使用 OAuth 授权码和 PKCE。个人令牌只保存在用户私有配置中。需要 stdio 的客户端可参考[本机桥接](../bridge/README.md)。

- 先用 `edone.catalog` 按 `group=session` 找工具。它只列出当前身份能用的条目。
- 给 `edone.describe` 传 `{"name":"session.list"}`。用返回的 `invoke` 入口传入 `name`、`schema_id` 和 `arguments`。在本例中 arguments 为 `{"scope":"team","kind":"session"}`。
- 列表用于筛选。拿到编号和已授权版本后，重新为 `session.get` 加载定义。工具间不能共用同一份定义标识。
- 按 `view="events"` 读取目标。在同一版本下将每页的 `next` 传给下一次 `offset`，直到 `next` 为空。按事件 `seq` 与片段 `offset` 拼合，保留换行、空格和重复输入。服务端偏移按 Unicode 字符计，不能按 UTF-8 字节或 JavaScript 的 UTF-16 单元自算分页游标。
- 版本变更、撤回、摘要校验不符或读取中断时停止。新版本要重新核对，不能把两版拼接成一条记录。

## 上传一条完整记录

以下 JSON 是 `session.register` 的业务参数。先获取最新定义并检查个人授权，再把业务参数放入 `edone.write` 的 `arguments`。请先在本机审阅，只提交用户批准的文字。每条事件都来自可见对话或可公开的工作结论。

```json
{
  "title": "交付偏差复核",
  "agent": "Codex",
  "device": "项目笔记本",
  "process": {
    "input_count": 2,
    "correction_count": 1,
    "output_count": 1,
    "milestone_count": 2,
    "events": [
      {"kind": "user", "text": "请检查昨天到期的订单。"},
      {"kind": "milestone", "text": "已按订单编号合并销售和仓库两张表，发现两个日期字段。"},
      {"kind": "correction", "text": "发货不能算交付，以客户签收为准。"},
      {"kind": "milestone", "text": "已分开承诺日、发货日和签收日，另列缺失回单的订单。"},
      {"kind": "assistant", "text": "复核已完成。\n两笔订单缺少签收单，已放入待核清单。"},
      {"kind": "result", "text": "交付物为差异表和待核清单，项目负责人复核后才能关闭。"}
    ]
  }
}
```

`user` 与 `correction` 都计入 input_count。纠偏还要单计。每一次用户可见的阶段汇报保留为 `milestone`，正式答复为 `assistant`。`result` 只记录交付物或证据。可另附 `constraint`、`decision`、`attempt`、`failure` 和 `next`。不采集内部推理、系统指令、工具请求、命令回显、进度条和重复状态。

`agent` 填实际用到的框架名称，如 WorkBuddy、DeepSeek Harness 或千问办公。`device` 应使用适合披露的别名。二者由上传方填写，不能用来认定身份。上传者来自已认证账号。更新时使用 `session.update`，提交当前版本、本批来源、按顺序新增的事件和本批计数。追加不会自动更新公共看板。

## 判断拿到的内容

| record_quality | 读者应如何理解 |
| --- | --- |
| original_events | 按原文协议提交的事件。服务端可以校验条数与传输完整性，无法替代提交人核对原始对话。 |
| partial_or_mixed | 包含不同方式或历史批次写入的材料。按 `source_version` 对照 `sources` 看每一段的来历。 |
| no_original_output | 没有单独保存智能体原文或阶段汇报。已有结果说明不能补原文。 |
| handoff | 手工交接说明。缺少可用原文时用 `mode="handoff"` 和 `body` 明确登记。 |

## 控制披露与上下文

登记后默认私有。`session.publish` 需要选定版本并明确同意团队可见。向主题画布放置卡片前检查分享范围。主题关系线用于标注依据，单独确认引用后才传入本人的目标会话。团队展示处的会话含上传人及框架，素材等卡片标注上传人。设备详情遵循来源和可见性限制。

`context.inbox` 列出引用，`context.pull` 需要宿主给出实时窗口总量、用量和预留空间。容量不足时先在本机压缩当前会话，再获取新数值复检。没有窗口信息、压缩能力或充足空间时暂停。确认正文版本与摘要后再 `context.ack`。剥离和撤回阻止后续拉取，已读内容与导出文件需要在使用端另行处理。

## 可复现检查

```bash
python -m pytest -q tests/test_topics.py tests/test_collaboration.py
python -m demo.relay
```

HTTP 用例以两个临时身份分别上传和领取，覆盖四种框架名称、跨页拼接、Unicode、换行、重复纠偏、来源变化和撤回。客户端名称是测试样本。这项验证不代表各厂商桌面软件完成了端到端登录。
