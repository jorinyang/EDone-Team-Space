# 团队算力中心

[站内接入与滚动保护](compute-features.md) · [人民币计价与预算](compute-pricing.md) · [离线试算](compute-pricing.html) · [协作流程图](flows.html) · [基础部署](deploy.md) · [工具权限](tools.md)

同一位成员可在站内整理资料、在编辑器里使用个人模型密钥，也可在获授权的课堂调用模型。三种入口共用个人和团队的人民币预算。企业负责采购和结算。成员无须在网关创建账号或充值。

**新安装默认不开放模型调用。** 离线换算与试用系统不需要真实密钥。下载 [compute-pricing.html](compute-pricing.html) 后用浏览器打开，可以分别设置空闲和高峰用量，比较八家厂商的参考价格。团队部署只需启用自己已获授权的模型。

## 调用怎么走

```mermaid
flowchart LR
    Web["站内应用 · 工作台、知识库、上下文等"] --> Access["EDone 核对成员与模型权限"]
    Client["个人工具 · 专用密钥"] --> Access
    Course["课堂 · 签名与操作人"] --> Access
    Access --> Budget["团队、入口、个人同时预留人民币预算"]
    Budget --> Gateway["私有 Sub2API · 受限分组"]
    Budget -->|API 直连| Provider
    Gateway --> Provider["已配置的模型 API"]
    Provider --> Result["交还回答并读取用量"]
    Result --> Ledger["按锁定的价目与实际用量结算"]
```

| 入口 | 如何开通 | 额度记在谁名下 |
|---|---|---|
| 站内应用 | 登录后从「管理 → 算力中心」试用，或从业务页直接打开算力助手 | 当前成员 |
| 个人工具 | 在「个人密钥」按客户端签发密钥，选择模型和有效期 | 密钥所属成员 |
| 课堂 | 教师和学员使用同一团队的课堂身份，业务服务签名转交实际成员与场次 | 一般调用按操作人，学员提交简答题触发的评分按提交人 |

知识库的「上传与清洗」可将核对后的草稿保存到个人画布。正文和原件分开处理。只有确认过的文字会发给模型。上下文、听记、项目、案例、能力、标准与工作流也有专门的操作。查看、手工编辑和本地解析不调用模型。各功能同时检查原有业务权限。

在「本月用量」按功能或入口查看费用。不要把个人、入口和团队的数字相加。额度不足时，网页给出原因与恢复方式，客户端收到 HTTP 429。简答题如降为规则评分，学员可见提示，讲师需复核。新成员由管理员显式开通。

EDone 对两种接入方式都执行成员权限和额度检查。成员不能自行指定上游地址。模型个人密钥和 MCP 令牌分别管理。个人密钥最长有效 365 天，每人最多 16 把有效密钥，明文只在创建时显示。丢失时立即撤销。退出网页不会自动撤销设备密钥。

## 在页面直接添加模型

1. 管理员打开「算力中心 → 模型与通道 → 添加模型」，保留默认的「API 直连」。选择 Provider，填写团队获授权的公网 HTTPS Base URL 和服务商 API Key。未列出的兼容厂商选择「其他」。请核对域名，密钥将发给该地址。
2. 点击「读取模型列表」。只填域名时系统补上 `/v1`，自定义路径保持原样。例如 `https://api.example.com/compatible/v1` 会读取 `/compatible/v1/models`。请求使用 Bearer 认证，仅查询目录，不发送提问。选择返回的模型，或在服务商不提供兼容目录时手填准确的模型 ID。模型 ID 区分大小写，在工作区唯一，保存后固定。
3. 核对地区、合同、输出上限和人民币计价。没有匹配价目时填写自定义固定单价，或先取消「启用模型」并保存。直连模型不使用 Sub2API 的美元保护单价，请在上游设置费用上限。已有 Sub2API 通道和保护规则继续生效。
4. 在「团队管理 → 权限与限额」开放团队及所需入口，给成员勾选模型并分配预算。用非敏感短文本试用，核对「团队用量」。列表可读仅说明服务商响应了目录请求。站内功能需要 OpenAI 兼容的 Chat Completions，个人工具的 Responses 和 Messages 也要求上游支持对应协议。
5. 编辑直连模型时，API Key 留空沿用原值。更换厂商或地址后须重新输入密钥。每个模型单独保存连接，换密钥时逐个更新，确认可用后再在服务商端撤销旧密钥。改用 Sub2API 保存后，EDone 会移除该模型的直连凭据。

### 直连密钥的保管与恢复

服务端将密钥加密后写入数据库。首次保存时在 `$EDONE_ROOT/state/compute-direct.key` 生成独立的加密密钥文件。仅允许服务账号读取，Linux 权限为 `0600`。请在首次保存后将它单独备份到受控密钥库，切勿提交到 Git、放入 Web 目录或与数据库快照一同分发。`deployment/snapshot.py` 会排除此文件。恢复时先停用团队调用，恢复数据库与对应的密钥文件，核对权限、厂商授权和试用结果后再开放。已有直连记录时，系统不会自动生成替代文件。

## 接入一个私有网关

1. 先按[基础部署说明](deploy.md)设置工作台、企业身份和自有域名。参照 [Sub2API v0.2.30](https://github.com/Wei-Shaw/sub2api/releases/tag/v0.2.30) 的[许可](https://github.com/Wei-Shaw/sub2api/blob/v0.2.30/LICENSE)和[部署与运营合规承诺](https://github.com/Wei-Shaw/sub2api/blob/v0.2.30/docs/legal/admin-compliance.zh.md)检查适用范围。由有权代表运营主体的人在自己的实例确认。各厂商 API 授权、适用地区、数据处理与可用客户端需分别确认。
2. 如果已有私有 Sub2API，可直接配置受限分组。新实例可使用下方 Compose 模板。示例假设 EDone 服务运行在宿主机，服务账号和用户组均为 `edone`。以管理员身份在仓库根目录操作，将示例邮箱替换为网关管理员邮箱。

```sh
install -d -m 0710 -o root -g edone /etc/edone-compute
python deployment/compute_config.py init \
  --file /etc/edone-compute/gateway.env \
  --admin admin@example.invalid --host api.deepseek.com
docker compose --env-file /etc/edone-compute/gateway.env \
  -f deployment/compute.compose.yml up -d
```

3. 模板将网关绑定至宿主机回环地址，数据库与缓存不开放宿主机端口。使用受控的本机管理方式完成初始化，关闭不需要的注册、订阅、支付与敏感内容记录。设置厂商 API 凭据、分组、模型白名单、预算和限流。为 EDone 单独签发受限的分组密钥。团队自有 API 通道不依赖个人订阅共享。
4. 下列命令交互读取**分组密钥**。厂商原始密钥、网关管理员口令和运行环境文件均不得放进 Git 仓库。检查命令只核对本地格式和文件权限。

```sh
python deployment/compute_config.py put \
  --file /etc/edone-compute/channels.json --name deepseek --group edone
runuser -u edone -- python deployment/compute_config.py check \
  --file /etc/edone-compute/channels.json
```

5. 仅给 Web 服务设置 `EDONE_SUB2API_CONFIG=/etc/edone-compute/channels.json`。重启后在「算力中心 → 模型与通道」选择 `deepseek`、读取模型列表，核对真实模型 ID、厂商、价格及最大输出。列表检查不发起推理。新增厂商时同时复核网关域名白名单与分组权限。没有可用价目的模型须先配置单价。
6. 在「团队管理 → 权限与限额」设置团队、入口、成员的日、周、月金额及请求上限，最后开放团队开关。每次调用要求三层均授权，任一层不足即暂停。单项预算填 0 表示该项不限。要停用请关授权。按北京时间每日零点、每周一零点和每月一日零点重置相应预算。
7. 需要课堂时，用指定的 [YSCOT 版本](https://github.com/jorinyang/YSCOT/tree/84989bee1228b681d8c2b395765a3f772a73f1a9)和 [EDone 适配脚本](../deployment/yscot.py)重新构建课堂服务。Web 和课堂服务设置相同的独立随机 `EDONE_YSCOT_SECRET`，并均设 `EDONE_COMPUTE_COURSES=1`。课堂入口只选一个模型。内部回调默认走宿主机回环端口 8720，端口不同时为课堂服务设置 `EDONE_COMPUTE_PORT`。公网应拒绝 `/__compute/course`。托管模式不会回退到旧厂商凭据。简答题如显示规则评分，需要讲师复核。

## 个人客户端

将客户端基础地址设为工作台显示的地址，例如 `https://api.team.example.test/v1`。使用 `Authorization: Bearer` 或 `x-api-key` 携带个人模型密钥。不要把密钥写入仓库，也不要贴进工单或调试截图。

| 相对路径 | 功能 |
|---|---|
| `GET /models` | 当前成员与该密钥可用的模型 |
| `POST /chat/completions` | Chat Completions 文本生成 |
| `POST /responses` | Responses 文本生成 |
| `POST /messages` | Messages 文本生成 |

三种文本协议均支持普通响应和流式响应，实际可用性取决于网关与上游。上线前用无敏感内容的小请求核对模型标识、缓存、推理和输出字段。调用正文会交给配置的厂商。EDone 的算力台账只记录身份、入口、模型、状态、用量和价格等信息，不保存问题和回答。网关、业务系统和厂商的留存策略需分别核对。

## 维护与测试

- 通道轮换使用 `compute_config.py put` 附加 `--rotate`。先确认新凭据可用再撤销旧凭据。新通道接管已授权模型会影响已有成员和客户端。
- 恢复前关闭团队调用。分别备份 EDone、网关数据库、私有配置及卷。恢复演练将撤销个人模型密钥、停用团队授权并把未完成请求标为中断。重新开放前还需对照上游账单和最近一次撤权记录，按需重新签发密钥。
- [原生安装](../deployment/compute_native.py)与[原生网关备份](../deployment/compute_backup.py)针对特定 Ubuntu amd64 目录与固定版本的独立服务，不能用于 Compose 的卷。[试运行脚本](../deployment/compute_pilot.py)只适用于已有唯一企业管理员、已开通课堂、已核对 DeepSeek 目录且无算力数据的空实例。它会开启真实调用。一般部署请使用上述管理页面。
- 测试使用临时数据库、模拟账号与合成响应。可选课堂验收需要将 `EDONE_COURSE_TEST_DIR` 指向重新适配的 `templates` 目录。完整网关联调会运行独立的临时 Compose 项目，要求支持 `!reset` 的 Compose 版本，并使用本机 19328 端口。不要把测试配置用作正式部署。

```sh
python -m pytest -q -k "compute or snapshot or guide"
python handbook/build.py docs/flows.html
python handbook/build_pricing.py --check
npm --prefix web run build
npm --prefix web test
python -m pytest -q tests/ui_compute_features.py tests/ui_compute.py::test_ui_synthetic tests/ui_compute.py::test_ui_compute_handbook
# 可选，首次运行会下载固定镜像，只使用模拟厂商
python -B tests/compute_lab/run.py --pull --browser
```
