<p align="center">
  <img src="docs/media/overview.svg" width="100%" alt="EDone Team Space 协作全景。分散在成员与 Agent 手中的工作记录，经主动披露进入团队空间，按场景从网页和 MCP 复用。" />
</p>

<p align="center">
  <strong>带着上一轮的证据，继续下一轮工作。</strong><br/>
  <sub>Versioned context for people and agents · React · FastAPI · SQLite · MCP</sub>
</p>
<p align="center">
  <a href="#第一次接手">快速体验</a>　·　
  <a href="#在画布上看见交接">界面实录</a>　·　
  <a href="#系统如何协作">架构</a>　·　
  <a href="#算力中心">算力中心</a>　·　
  <a href="docs/ability-center.md">能力中心</a>　·　
  <a href="docs/collaboration.md">智能体协作</a>　·　
  <a href="docs/file-memory.md">文件记忆与撤回</a>　·　
  <a href="docs/flows.html">协作流程图</a>　·　
  <a href="docs/tools.md">工具清单</a>　·　
  <a href="https://github.com/jorinyang/EDone-Team-Space/archive/refs/heads/main.zip">下载当前源码</a>
</p>

---

## 订单已经发货，为什么还在逾期名单里？

运营说「以客户签收为准」。顾问拿到了拆单清单，负责分析的 Agent 却只看见了发货日。隔天换人接手，如果只留下一句「已完成交付分析」，下一个人很容易再犯同一个错。

在 EDone 里，顾问可以把这次纠偏、Agent 的中间发现和最终答复保存在同一份交接中。团队成员展开会话就能看到判断依据。需要一起核对时，把回单、访谈听记和分析结果放进**同一张主题画布**。选定目标会话和版本，确认范围，再让自己的 Agent 接手。

<table>
<tr>
<td width="50%"><img src="docs/media/topic.png" alt="订单交付改善主题画布，交货样本和访谈听记共同指向订单偏差会话"/><br/><strong>约束、素材和分析分别来自哪里？</strong><br/>主题画布展示成员主动放进来的版本。两条关系线说明了依据。</td>
<td width="50%"><img src="docs/media/process.png" alt="会话详情展开后逐条展示用户原文、纠偏和阶段性成果"/><br/><strong>谁改了判断口径，修改发生在哪一步？</strong><br/>按顺序找回原话、纠偏、阶段成果和答复，保留上传者与来源。</td>
</tr>
</table>

## 第一次接手

**不用注册账号。** 下载 [交互式流程图](https://github.com/jorinyang/EDone-Team-Space/raw/refs/heads/main/docs/flows.html)，保存到本机并用浏览器打开。从协作全景任选一个场景，点击节点查看条件、输入、结果和失败时的处理方式。也可以直接打开仓库的 [docs/flows.html](docs/flows.html)。

**在终端跑一轮真实的 MCP 交接。** 建议使用 Python 3.12，在仓库根目录执行以下命令。

```bash
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows PowerShell 用户改用 .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m demo.relay
```

演示会创建两个临时身份和一套临时数据库。发布者登记原文并授权，接收者通过工具目录找会话、预检剩余窗口、领取指定版本、验证内容并回执。发布方撤回后再次同步，旧引用退出接收端的可用材料。看到 `OK · Two accounts` 就完成了。演示调用本地 ASGI 应用，不监听端口，也不需要模型密钥。

**打开可操作的界面。** 需要 Node.js 22.12+、npm 和 Chromium。首次安装依赖和浏览器需要联网。

```bash
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
npm --prefix web ci --ignore-scripts
npm --prefix web run build
python -m demo.studio
```

在预览窗口试试「上下文地图 → 主题画布 → 订单交付改善」。再从「知识库」挑一份资料，试着起草案例或标准。浏览器将应用请求交给临时工作区，关闭窗口后数据清理。此模式适合尝试操作，外部钉钉登录、真实课堂、外部 Agent 和模型服务需要单独配置。

## 在画布上看见交接

![个人画布中的来源卡、交接卡和目标会话](docs/media/map.png)

| 业务问题 | 可以怎么做 |
| --- | --- |
| 刚接手的需求改过几次？ | 在公共会话看板找主动披露的版本，按用户原话、纠偏或阶段成果筛选。 |
| 多人准备一份咨询方案 | 将素材、听记和会话放到独立主题。连线表达依据，确认后才向个人目标会话建立引用。 |
| 哪些结论可以给客户看？ | 从知识原文起草案例，内部审核后进入画廊。访客只读专门撰写的展稿，支持访问码、期限和撤回。 |
| 谁在投入，能否调整验收时间？ | 同看项目进度、公共日程、人力、资源与历史版本。记录与实际验收分开。 |
| 同类问题反复出现 | 从知识条目起草标准，限定必要输入、规则和可用工具。工作流支持事件、定时与人工触发，写入前核对。 |
| 想复用同事的技能 | 查看 Skill 清单和内容，按需要取文件。共享 MCP 接入方法，个人凭证分别管理。 |
| 今天有线下交付 | 可选接入 YSCOT，单独管理课堂、互动与作业。 |
| 多个工具共用一笔模型预算 | 在算力中心给团队、工具和成员分配人民币额度，按模型、时段与实际用量核算。 |

<details>
<summary><strong>展开看工作台、项目、知识与案例</strong></summary>

| 工作台 | 项目与日程 |
| --- | --- |
| ![工作台](docs/media/space.png) | ![项目与日程](docs/media/projects.png) |
| **知识原文** | **行业与职能筛选** |
| ![知识库检索](docs/media/library.png) | ![案例画廊](docs/media/gallery.png) |

![可拖动的案例展厅](docs/media/case.png)

</details>

<details>
<summary><strong>展开看能力与 MCP 管理</strong></summary>

| 共享 Skill、业务套件和开源项目 | 授权和工具目录 |
| --- | --- |
| ![能力中心](docs/media/skills.png) | ![接入配置](docs/media/registry.png) |

</details>

> 截图由仓库里的演示程序生成。人员、订单、客户、进度和材料均为虚构示例。

## 算力中心

在知识库清洗一份材料、在上下文画布整理一份交接稿、在课堂评阅一份作业，三笔费用如何汇总？算力中心沿用 EDone 成员身份，对每次调用同时检查个人、入口和团队的人民币额度。知识库和上下文共用站内入口，课堂和个人工具各有入口。同一笔请求在团队账上只算一次。可选的私有 [Sub2API](https://github.com/Wei-Shaw/sub2api) 网关保管上游凭据。

工作台「管理 → 算力中心」展示可用模型、剩余额度及按功能划分的用量。在业务页面先核对选中的文字、模型和预计预留，再决定是否发送。额度不足时，页面会标明受限范围和恢复方式。手工整理仍可用。

**先算一笔。** 下载 [离线人民币换算器](https://github.com/jorinyang/EDone-Team-Space/raw/refs/heads/main/docs/compute-pricing.html)，输入未命中缓存的 10,000 个输入 Token 和 2,000 个输出 Token。按内置 DeepSeek Flash 参考价，空闲用 ¥0.018，高峰用 ¥0.036。点「比较不同工作量」可以分别修改两段用量和次数，同时比较八家厂商。试算不需要密钥，也不会向模型发送请求。

新实例默认关闭真实推理。管理员可在「算力中心 → 模型与通道」填写 Provider、Base URL 和 API Key，[读取并添加模型](docs/compute.md#在页面直接添加模型)，也可选择已有的 Sub2API 通道。配置人民币价格和成员策略后即可试用。个人客户端支持 Chat Completions、Responses 和 Messages 的普通与流式文本调用，具体取决于上游协议。

[部署与课堂接入](docs/compute.md) · [接入业务页面](docs/compute-features.md) · [单价与核算公式](docs/compute-pricing.md) · [换算器源文件](handbook/build_pricing.py)

## 系统如何协作

```mermaid
flowchart LR
    subgraph People["各自的工作现场"]
        H["顾问 · 运营 · 项目负责人"]
        A["不同设备上的 Agent"]
    end
    H -->|"选择范围"| W["Web"]
    A -->|"按需发现"| M["MCP / 本地桥接"]
    W --> I["钉钉身份 · 账号与工具范围"]
    M --> I
    I --> D["统一操作与审计"]
    D --> C["会话版本 · 听记 · 画布"]
    D --> K["知识 · 案例 · 索引"]
    D --> B["Skill · MCP 目录"]
    D --> P["项目 · 日程 · 课堂"]
    I --> Q["算力中心 · 成员和工具授权"]
    P -->|"课堂操作人"| Q
    Q -->|"预留人民币预算"| G["API 直连或私有 Sub2API 网关"]
    G -->|"返回实际用量"| Q
    D --> S["标准 · 工作流"]
    S -->|"在权限内触发"| L["执行 · 复核 · 停止"]
    L -->|"核对标准和版本"| D
    K -->|"引用原文"| C
    C -->|"版本 + 窗口预检 + 回执"| A
```

- **上下文**。原文、摘要和交接说明分开。正文按版本保存，事件可分页读取。索引和摘要便于查找，原文用于核对。
- **连接**。网页、MCP 和工作流共用业务操作与权限检查。默认只加载 `edone.catalog`、`edone.describe`、`edone.read`、`edone.write` 四个入口。具体权限随身份、令牌范围和当前授权变化。
- **循环**。标准约束目标、输入和允许的操作。工作流保存路径，执行历史记录结果。需要复核的步骤会等待人工决定。修改标准后重新核对依赖它的流程。

## 给 Agent 的第一条任务

> 查找团队公开的「订单交付偏差」。先看工具目录，再取 session.list 和 session.get 的参数。列表只做定位。固定同一版本，以 events 视图读到 next 为空，按 seq 和 offset 重组文本。列出修改过的要求、对应原话、阶段成果和最终答复。缺失的原文请标为未记录。不要改动、发布或建立关联。

接入真实服务前，阅读 [原文协议与接入示例](docs/handoffs.md)、[Windows 与 stdio 桥接](bridge/README.md)及[部署边界](docs/deploy.md)。示例中的 `team.example.test` 是保留域名。此仓库不提供公共托管账号。

## 协作前先核对

- 在知识库选择已获授权的文件，预览原文和重复项，再确认保存范围。仅自己保存的资料不会出现在同事的团队检索中。撤回后重新读取会检查权限。
- 在项目中导入 CSV、TSV、XLSX 或单次 ICS 清单。先查看新增、调整、取消和冲突，逐项勾选再写入。清单没列出的日程会保留。项目或来源变化后请重新预览。
- 在能力共享中按待核实或团队精品筛选。管理员可以记录复现依据，也可以将仅供演示的版本从安装入口隐藏。复核记录对应具体版本，不会自动沿用到内容不同的包。

## 开发与验证

提交拉取请求前，请先在本地安装开发依赖并构建网页。GitHub Actions 会在每次面向 main 的拉取请求中运行 `EDone verification`，检查前后端、离线交接和文档一致性。

```bash
npm --prefix web run build
python -m pytest -q
python deployment/tool_reference.py --check
npm --prefix web test
python handbook/build.py preview.html
python handbook/build_pricing.py --check
python -m demo.studio --shots ./preview-images
```

最后一条命令要求输出目录尚未创建。浏览器和外部协议测试的依赖、可选服务与跳过条件见[验证说明](docs/deploy.md#验证)。

| 目录 | 内容 |
| --- | --- |
| `server/` · `web/` | 业务操作、鉴权、MCP 传输、界面和画布 |
| `bridge/` · `pipeline/` | 本机审阅、窗口检查、来源标注与知识目录构建 |
| `demo/` · `tests/` | 合成数据、双账号演示、协议和权限测试 |
| `deployment/` · `handbook/` | 自托管示例、恢复演练、交互式流程图源文件 |

[MIT 许可](LICENSE)适用于仓库的原创代码。第三方组件保留各自许可，详见 [licenses](licenses/)。架构参考了 [Context Map](https://github.com/jorinyang/Context-Map)、[agent-autoloop](https://github.com/KKKKhazix/agent-autoloop)、[MCPFS](https://github.com/openai/mcpfs) 和 [MemPalace](https://github.com/MemPalace/mempalace)。知识检索和课堂运营可分别连接 [SAG-Wiki](https://github.com/Zleap-AI/SAG-Wiki) 与 [YSCOT](https://github.com/jorinyang/yscot)。

[版本记录](CHANGELOG.md) · [问题与建议](https://github.com/jorinyang/EDone-Team-Space/issues)
