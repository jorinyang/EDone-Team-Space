# 能力共享中心

从工作台进入「能力共享」。如果只想查一份资料，选择开源项目。要把操作方法装进自己的工具，选择 Skill。要交给智能体按统一口径计算或交接，选择 MCP 服务。

| 入口 | 可以做什么 | 试一次 |
| --- | --- | --- |
| Skill 库 | 查看来源、包内文件、调用名和脚本提示，再下载 | 在启用精选目录的环境里找女娲，核对调用名 `huashu-nuwa` |
| MCP 服务 | 按任务查看工作单，试算业务数据，复制专用服务配置 | 在餐饮行业选择订货，修改可用库存，检查整包订货数量 |
| 开源项目 | 在 13 个项目中按领域筛选，查看功能、试用场景和注意事项 | 搜索 three.js，从详情返回对应提交的原版 README |

[打开离线流程图](flows.html) 后选择「能力中心」，按需求选择技能、服务或开源项目。另见[案例库的四类内容导航示例](case-sitemap.md)。

## 两个独立的 MCP 服务

在套件详情的「接入 MCP」复制自己的服务地址。智能体支持远程 OAuth 时，按提示登录并选择所需范围。使用个人令牌时，进入管理页按套件预选工具，另行核对有效期和权限。不要将令牌写入公开配置。

| 服务路径 | 工作单 | 操作 |
| --- | --- | --- |
| `/mcp/contest` | 24 项 | `contest.catalog` 查任务，`contest.guide` 看步骤，`contest.handoff` 查交接，`contest.board` 核对进度，`contest.runsheet` 排路演，`contest.score` 核分 |
| `/mcp/catering` | 34 项 | `catering.catalog` 查任务，`catering.guide` 看步骤，`order`、`quote`、`cost`、`menu`、`roster` 和 `campaign` 均使用 `catering.` 前缀 |

两个套件只计算请求中提供的数据。活动通知、下单和结果发布由负责人另行处理。专用入口按用户权限和令牌范围返回本套件的工具。原有 `/mcp` 与 `/mcp/full` 仍可使用，完整目录应当跟随 `nextCursor` 翻页。开源项目对应 `oss.list` 与 `oss.get`。

## 管理员启用精选目录

没有安装精选目录时，原知识库导入方式保留。启用后只保留 `keep` 中有权读取的导入包，并加入校验通过的三份上游包。团队成员另行上传的包仍按原有审核和撤下规则管理。此配置不会删除知识库原件。

1. 依据 [curation.py](../server/curation.py) 中的固定提交，人工复核三个上游包，按 `<源目录>/<仓库名>/skill/` 存放。保留技能文件、相应目录和 LICENSE。不要执行下载的脚本。选定文件的摘要必须与清单一致。
2. 在受控目录创建本地 `selection.json`，例如 `{"schema":1,"keep":[],"aliases":{"contest.program":["legacy-contest"]}}`。要保留原技能，在 `keep` 填入本租户对应的 24 位十六进制 ID。映射使用 `套件.任务` 作为键。别名仅供检索，不把原包内容写入工作单。
3. 在新目录准备和校验。确保运行账号可读，目录仅供管理员写入。

```sh
python deployment/prepare_abilities.py --source "$SOURCE" --selection "$SELECTION" --output "$STAGE/ability-library-v1"
python deployment/prepare_abilities.py --check --output "$STAGE/ability-library-v1"
```

4. 备份旧配置后，将通过校验的目录部署到 `EDONE_ROOT/ability-library-v1`。用普通成员核对清单、下载文件、工作单和令牌权限。目录损坏时读取会失败，恢复时切回上次通过校验的版本。不要把租户清单、私有材料或访问令牌提交到仓库。
