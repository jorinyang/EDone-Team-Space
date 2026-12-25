# 从离线演示到团队部署

## 先验证离线演示

建议在全新目录检出仓库，在新的 Python 虚拟环境运行命令。[快速体验](../README.md#第一次接手)给出了具体步骤。CLI 演示与界面演示各自在独立进程中使用临时数据。浏览器预览通过请求路由连接应用，避免把演示身份暴露给局域网。

| 路径 | 可验证的范围 | 另需接入 |
| --- | --- | --- |
| `python -m demo.relay` | 两个身份、MCP 发现、原文交接、预检、撤回 | 无 |
| `python -m demo.studio` | 个人和主题画布、模拟项目、案例、资料、工具界面 | 已编译的前端和浏览器 |
| 团队服务 | 真实身份、跨设备同步、OAuth、项目、标准和工作流 | 企业应用、域名、HTTPS、独立运行账号、持久存储 |
| 可选集成 | SAG-Wiki 检索、重排、YSCOT、音视频与文档抽取 | 相应依赖、上游源代码或本地模型和经过审阅的数据 |
| [算力中心](compute.md) | 离线人民币试算、模拟计量、三层额度与撤权 | 管理员可直接配置获授权的兼容 API，或选择私有 Sub2API 通道 |

离线示例不包含生产站点、网盘导出、团队操作录像、内部种子项目、企业标识或凭证。请勿把 demo 的临时身份逻辑放进正式服务。

## 生成知识目录

准备一个本机私有目录。每份文稿使用 UTF-8 Markdown，文件结构如下。

```text
input/
  contributor-a/
    案例/
      交付核对.md
      交付核对.json
    方法论/
      验收标准.md
  contributor-b/
    课程/
      操作练习.md
```

相邻 JSON 为可选的案例元数据，字段以 [导入器](../pipeline/markdown.py) 为准。先在原始材料中核对权限和引用范围，避免将未审阅的内容带入知识库。以下示例要求输出路径尚未创建，且在输入目录之外。

```bash
python -m pipeline.markdown ../input ../workspace-private
```

输出包含按哈希寻址的文件、证据和目录数据库。运维人员可以将这一目录作为全新实例的 `EDONE_ROOT`。现有数据库变更前要单独备份、比对版本并设计迁移，禁止用新目录覆盖正在使用的工作区。检索连接不可用时，应用会说明已降级为目录与原文匹配。

## 自托管清单

**仓库包含应用源码和部署参考。** `deployment/release.py` 面向已准备好的 Linux 主机，需要现有服务账号、依赖缓存、校验值、虚拟环境和 systemd。它不会配置云账号、签发证书或替你申请企业权限。

- **站点**。示例保留域名为 `team.example.test`。生产构建前统一调整服务端、OAuth 元数据、Nginx、前端、桥接和示例中的普通域名、转义的正则及回调。环境变量 `EDONE_DOMAIN` 只影响读取它的服务端模块。检查静态资源与回调后再编译两端。为 work、context、kb、case、ability、project、courses、mcp、auth、api、static 分配主机名。配置覆盖全部主机的 TLS、域名解析和必要的备案。不要把未授权静态目录映射到团队数据目录。
- **企业身份**。从独立环境文件提供 `DING_KEY`、`DING_SECRET` 和企业成员 ID `DING_ADMIN`。在企业应用中放行 `https://auth.<你的域名>/callback` 并按实际需要配置应用可见范围和成员查询权限。测试成员登录、退出、禁用和无权访问。环境文件应限运行账号读取，不能写入前端或 Git。
- **数据与运行时**。默认持久目录为 `/srv/edone`，程序目录为 `/opt/edone`，运行账号为 `edone`。Python 环境安装 `requirements.txt`，构建前端并设置 `EDONE_FRONTEND`。检查代理 Host 和回源协议，在回环地址运行 Web 与分离的工作进程，具体参数见 [Web 单元](../deployment/edone-web.service) 和 [工作进程](../deployment/edone-worker.service)。Web 按域名区分站点，直接打开 localhost 不会进入演示账号。
- **MCP**。在 `/mcp` 公开受保护的 Streamable HTTP 入口。未登录应得到带受保护资源元数据的 401。原生 OAuth 需要客户端支持发现、S256 和准确的回调，附加回调按 [服务端实现](../server/oauth.py) 配置。签发最小范围凭证。只有明确需要一次性加载所有权限内工具的旧客户端才选择 `/mcp/full`。
- **知识检索**。示例以 SAG-Wiki 为独立服务，目录由 `EDONE_BIN` 和 `SAG_DATA_DIR` 指定。先按上游版本建立文档索引，再核对授权与检索命中。深度重排额外需要 `requirements-rank.txt`、匹配的本地 tokenizer 和 ONNX 模型，见 [ranker.py](../server/ranker.py)。验收脚本内的资源哈希属于参考构建，换版本时应重新核验上游包及许可。
- **课堂**。适配器固定 [YSCOT 84989be](https://github.com/jorinyang/yscot/tree/84989bee1228b681d8c2b395765a3f772a73f1a9) 的特定归档与代码位置。使用 `deployment/yscot.py` 前核验归档 SHA-256。自托管时为 Web 和课堂后端提供相同的独立随机 `EDONE_YSCOT_SECRET`。限制回源端口，仅代理可访问。没有接入课堂时不要启用对应入口或发放工具权限。
- **上线与恢复**。先用临时域名和非敏感数据测试。完整参考部署的验收脚本会检查全部集成，精简部署要明确记录未启用项。备份数据库、会话版本、附件和入口配置，在隔离位置试恢复后再切换。定期核对授权、撤回、过期证书、检索一致性和磁盘容量。

## 验证

需要接入模型或将课堂切换到团队共享预算时，请按[算力中心部署步骤](compute.md)配置。单纯验证页面和计价不需要厂商账号。

```bash
python -m pytest -q -rs
python -m pytest -q tests/test_topics.py tests/test_collaboration.py
python deployment/tool_reference.py --check
python deployment/measure_discovery.py
npm --prefix web test
```

先按主文档构建前端，并使用包含 `requirements-dev.txt` 的独立虚拟环境。部分套件依赖 Nginx、Linux 文件系统、YSCOT、MCP 或 A2A SDK。用 `-rs` 查看所在机器的具体跳过原因。SDK 版本之间可能存在依赖差异，可使用独立环境分别运行对应测试。不要把跳过解释为已验证。

### 发布前的最小检查

1. 使用 `demo.relay` 检查未发布会话、跨身份读取、容量不足、回执与撤回。
2. 在合成数据中核对订正、原文、版本、附件来源和主题画布的隔离。确认失效版本不会通过旧链接继续取得。
3. 从浏览器验证案例访客稿与内部证据隔离，检查访问码和撤回。
4. 未认证请求返回登录跳转或挑战。权限不足时拒绝操作，授权码只能兑换一次。
5. 生成独立的公开包，复查所有跟踪文件、图片、域名和打包产物。不得包含运行日志、私有仓库历史、本机状态、令牌和会议全文。

## 发布前同步协作流程图

功能入口、操作步骤、授权或异常处理发生变化时，在同一份改动中更新协作流程图和对应使用说明。

1. 核对 `handbook/journeys.json` 中的目标、步骤、动作、失败分支和关联流程。保留旧书签的步骤编号，新增分支追加到原有步骤后。同步更新 `sketches.js` 的图形与 `structure.js` 的协作关系。
2. 核对工作台「协作流程图」的跳转和步骤的返回入口。用普通成员和受限成员检查可见状态，验证电脑与手机布局。没有配套视频的操作用图文步骤，不能复用无关视频。
3. 同步更新 `handbook/build.py` 的入口清单和 `handbook/atlas.js` 的实际跳转。用 `python handbook/build.py docs/flows.html` 重新生成并提交自包含页面。离线打开时保留操作说明和菜单位置。
4. 运行 `python -m pytest tests/test_collaboration_diagrams.py tests/test_guide.py -q`。测试核对工具、已发布页面和受登录保护的入口。用浏览器检查原有书签和新流程。
