# 业务页面接入算力中心

站内模型功能使用本站已有的登录会话。每次调用由 [算力中心](compute.md) 统一查权限、预留、转发和结算。业务模块不保存厂商密钥，不接收客户端指定的用户编号或上游地址。内置检索、格式解析、查看和手工编辑无需调用外部模型。

## 接入步骤

1. 在 [功能表](../server/compute_features.py) 登记功能、允许的站点、原业务权限、固定任务和输出上限。涉及已存资料时，指定来源类型。在 `check_source` 核实可见性、当前版本及撤回状态。来源标识仅用于服务端检查，不转交模型。
2. 在 [共用组件](../web/src/ComputeAssist.tsx) 的 `Feature` 类型加入标识。页面通过 `<ComputeAssist feature="project" label="分析进度" source={{id,version:p.revision}} text={()=>p.description}/>` 提供当前用户可见的最小片段。避免把整个对象、链接参数、附件、个人档案或未选择的历史传入。现有业务站点顶部也可直接打开「算力助手」粘贴文字。
3. 可选的 `apply` 只能将成员已确认的结果填入未保存的草稿。发布、写回、触发工作流仍须经过原有业务流程。结果按纯文本显示。保留手工处理入口。
4. 预览和执行使用同源 `/api/compute/features/{name}`。GET 只读取本站授权模型与本人额度。POST `/quote` 只需模型及序列化后去掉引号的 UTF-8 字节数。预览不占用预算。真正执行时 POST 模型、文字、随机 nonce 及必要来源，服务器从会话绑定操作者，复核权限，按实际请求重新计算。重传同一次操作要复用 nonce。禁止自动重试已发送的请求。
5. 站内调用一律归入 `center`，按功能名细分统计。课堂通过内部签名使用 `courses`，个人模型密钥走 `client`。三个入口均调用 `compute_budget.reserve` 与 `compute_gateway.Delivery`。同一行记录从预留更新为实际用量，报表的三种视角不可相加。未来新增独立服务需先完成身份绑定和业务授权，不能给后台任务共用一个有额度的成员账号。
6. 无权限时保留手工入口。额度限制返回 HTTP 429，网页返回 `error` 字符串和 `quota`，兼容接口在 `error.message`、`error.quota` 中返回说明。按范围、周期和重置时间显示可读提示。课程多步任务已执行的调用仍各自计量。

## 验收

- 运行 `python -B -m pytest -q tests/test_compute_features.py tests/test_compute_guard.py tests/test_compute_courses.py`。课堂测试需要准备好固定版本的课堂程序并设置 `EDONE_COURSE_TEST_DIR`。
- 构建网页后使用 `python -B -m pytest -q tests/ui_compute_features.py tests/ui_compute.py::test_ui_synthetic tests/ui_compute.py::test_ui_compute_handbook`。通过 `EDONE_COMPUTE_BROWSER=webkit` 复测。测试只使用临时账号、本机接口与虚构内容。
- 检查未开通、授权收回、来源撤回、过期版本、跨站、重复操作、余额不足、并发争用最后一个名额，以及移动端能读完提示。协议及供应商模拟测试见 [隔离实验](../tests/compute_lab/run.py)。

## 可选的网关滚动保护

适用于单个独享 Sub2API 服务密钥和稳定的内部单价。每个受保护的通道必须对应独立密钥，所有流量都从同一个 EDone 工作区进入。Sub2API v0.2.30 的 [1 天和 7 天窗口对齐零点](https://github.com/Wei-Shaw/sub2api/blob/v0.2.30/backend/internal/repository/usage_billing_repo.go#L450-L457)。本地补充最近 24 小时、168 小时及累计检查。成员人民币计价不受内部美元单价影响。

先核实网关分组倍率、缓存价格和密钥历史用量，在无进行中调用的窗口备份。以应用服务账号和相同的服务环境运行 `python -B deployment/compute_protection.py --initialize < 已核对的配置.json`，该命令拒绝覆盖已有配置。去掉参数可只读核对三项保护额。文件不可包含密钥、用户名、提示词或答复。

| 字段 | 含义 |
| --- | --- |
| channel | 现有模型通道名 |
| prices | 以模型 ID 为键，值中含 input、read、write、long_write、output 五个正数字符串，单位为美元每百万 Token，须覆盖通道内所有启用的模型 |
| day、week、lifetime | 三个正整数，单位为十亿分之一美元 |
| brought_forward | 上线前该密钥累计已用的十亿分之一美元，包含下列近期记录 |
| recent | 上线前最近 7 天的 [Unix 秒, 该笔十亿分之一美元] 数组，逐笔按密钥精度核对，禁止混入上线后的同一笔调用 |

管理员在「团队管理 → 团队用量」可查看滚动估算。达到任一限额的 80% 就提示复核，累计额不会自动重置或充值。窗口按发起时间计算。新请求在同一个事务内预留两种单位，网关调用完成后按实际用量更新。明确失败释放，缺少回执时保留预留值。上游价格、倍率或密钥变更，以及绕过 EDone 的直接调用，会让估算偏离网关记录。调整前先暂停相关通道，对账并保留历史，检查独立的网关限制。
