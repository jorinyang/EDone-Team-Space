"""Generate the internal permission reference without starting the app or opening a database."""
from pathlib import Path
import argparse
import sys

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from server.app import app
from server.core import TOOLS

GROUPS = {
    "智能体协作": {"collab"},
    "知识与案例": {"kb", "case"},
    "钉钉 AI 听记": {"minutes"},
    "会话与个人记忆": {"session", "memory"},
    "上下文地图": {"context", "canvas", "topic", "material"},
    "能力共享": {"connector", "skill", "oss"},
    "标准 AI 大赛运营套件": {"contest"},
    "标准餐饮行业技能包": {"catering"},
    "项目与日程": {"project"},
    "协作标准与工作流": {"spec", "workflow"},
    "课程运营": {"course"},
    "算力中心": {"compute"},
}
ROLE = {"member": "成员", "editor": "编辑者", "admin": "管理员"}

def render():
    remote = sum(not t.web_only for t in TOOLS.values())
    lines = [
        "# 工具与权限目录", "",
        "独立服务 `/mcp/contest` 和 `/mcp/catering` 仅提供对应的业务工具。使用各自的 OAuth 授权或按套件选取令牌权限，不会自动扩大原有授权。", "",
        f"共 {len(TOOLS)} 项业务操作。{remote} 项可以通过 MCP 授权，{len(TOOLS)-remote} 项仅能在网页登录后执行。管理员单独授权或禁用的设置优先于默认角色。还需满足所有权、数据可见性与当前令牌范围。", "",
        "默认地址 `/mcp` 通过 `edone.catalog` 查看授权目录，按 `next` 翻页。选择一个工具后调用 `edone.describe`，按返回的 `invoke` 与 `schema_id` 使用 `edone.read` 或 `edone.write`。这四项只负责发现与调用，不额外授予业务权限。兼容地址 `/mcp/full` 用 `tools/list` 直接列出具名工具与完整参数。", "",
        "表中的必填项来自输入结构。互斥、条件必填、有效版本和本人确认等约束由服务端再次核对。[接入说明](../bridge/README.md)包含调用示例。", "",
        "「编排」表示标准允许时可以作为工作流步骤。每个写入步骤都要先放置人工复核节点。远程 Agent 无权批准。开发者在修改注册表后运行 `python deployment/tool_reference.py` 更新本页，加 `--check` 可检查是否一致。", "",
        "本机桥接可选的 `edone.sync`、`edone.minutes.prepare`、`edone.minutes.inspect`、`edone.minutes.publish` 只服务当前设备。它们不计入远程工具，详见[桥接手册](../bridge/README.md)。", ""
    ]
    used = set()
    for title, prefixes in GROUPS.items():
        group = sorted((t for t in TOOLS.values() if t.name.partition('.')[0] in prefixes), key=lambda t:t.name)
        lines += [f"## {title}（{len(group)}）", "", "| 操作 | 用途 | 必填参数 | 默认角色 | 类型 | 编排 |", "| --- | --- | --- | --- | --- | --- |"]
        for t in group:
            if t.name in used:
                raise ValueError(t.name)
            used.add(t.name)
            desc = t.description.replace("|", "｜").replace("\n", " ")
            required = "、".join(f"`{v}`" for v in t.schema.get("required", [])) or "无"
            roles = "全部" if set(t.roles) == set(ROLE) else "、".join(ROLE[r] for r in t.roles)
            action = ("仅网页" if t.web_only else "") + ("写入" if t.write else "读取")
            lines.append(f"| `{t.name}` | {desc} | {required} | {roles} | {action} | {'可用' if t.loop else '—'} |")
        lines.append("")
    if used != set(TOOLS):
        raise ValueError(set(TOOLS) - used)
    return "\n".join(lines)

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    target = APP/"docs/tools.md"
    content = render()
    if p.parse_args().check:
        if target.read_text(encoding="utf8") != content:
            raise SystemExit("Regenerate docs/tools.md")
    else:
        target.parent.mkdir(exist_ok=True)
        target.write_text(content, encoding="utf8", newline="\n")
    print(len(TOOLS), "registered", sum(not t.web_only for t in TOOLS.values()), "MCP")
