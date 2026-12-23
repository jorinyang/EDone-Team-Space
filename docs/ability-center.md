# 能力共享中心

从工作台进入「能力共享」。如果只想查一份资料，选择开源项目。要把操作方法装进自己的工具，选择 Skill。要交给智能体按统一口径计算或交接，选择 MCP 服务。

| 入口 | 可以做什么 | 试一次 |
| --- | --- | --- |
| Skill 库 | 查看来源、包内文件、调用名和脚本提示，再下载 | 在启用精选目录的环境里找女娲，核对调用名 `huashu-nuwa` |
| MCP 服务 | 按任务查看工作单，试算业务数据，复制专用服务配置 | 在餐饮行业选择订货，修改可用库存，检查整包订货数量 |
| 开源项目 | 默认按 GitHub Star 数降序浏览 13 个项目，按领域筛选，查看配图和使用场景 | 搜索 Three.js，点「图片来源」试用汽车材质演示，或点「查看 README 配图」对照立方体示例 |

[打开离线流程图](flows.html) 后选择「能力中心」，按需求选择技能、服务或开源项目。另见[案例库的四类内容导航示例](case-sitemap.md)。

## 开源项目的排序与配图

网页和 `oss.list` 使用同一份 [GitHub Star 统计](../server/library_stars.json)。搜索、按领域筛选和翻页时都保持降序，Star 数相同的项目按仓库全名排序。页面标明统计日期。详情页可点击配图查看大图，也可回到固定版本的 README。

维护目录时，使用已登录的 GitHub CLI 在仓库根目录运行 `python deployment/refresh_oss_stars.py`。脚本核对所有仓库后再写入统计值和北京时间日期。若 GitHub 查询失败，保留原统计。检查差异并随版本发布，运行中的服务无需连接 GitHub。

首图优先展示项目界面、操作过程或实际产出。若 README 里的图只展示标志或封面，可从项目仓库、官方演示或示例中选取首图，将原配图保留在「查看 README 配图」中。切换时图注、大图和来源链接会一起更新。

新增项目时，在 [项目清单](../server/library_projects.json) 中填写 `image.src`、中文图注 `image.alt` 和来源链接 `image.source`。选用仓库素材时链接到固定提交，运行截图可链接到对应的官方演示。另有 README 配图时用同样的格式填写 `readme_image`。将静态 WebP 放进 [配图目录](../web/public/assets/oss/)，同步更新[来源与署名](../web/public/assets/oss/NOTICE.txt)和 Star 统计。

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
