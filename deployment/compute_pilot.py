"""One-time opt-in configuration for an empty EDone compute center.

Run under the EDone service account with the same environment as edone-web.
This tool never creates a login or personal key, and refuses to overwrite data.
"""
from pathlib import Path
import argparse
import asyncio
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import app, core as C, compute_budget as B, compute_gateway as G  # noqa: F401,E402


def initialize(db, model):
    with C.transaction(db):
        for table in ("compute_models", "compute_policies", "compute_keys", "compute_calls"):
            C.require(not C.scalar(db, f"SELECT 1 FROM {table} LIMIT 1"),
                      "已有算力配置或记录，请改用团队管理。")
        admins=C.rows(db, "SELECT * FROM users WHERE active=1 AND role='admin'")
        C.require(len(admins)==1 and admins[0]["ding"]==os.environ.get("DING_ADMIN"),
                  "需要唯一的在用管理员与企业配置匹配。")
        owner=C.Context(db,admins[0])
        owner.need("compute.use")
        owner.need("course.room.list")
        operator=C.Context(db,{"id":None,"name":"算力中心初始部署"},channel="deployment")
        B.save(db, "compute_models", model)
        C.audit(operator,"compute.model","enabled",model.id)
        for scope in (*B.SCOPES,owner.uid):
            individual=scope==owner.uid
            total=scope=="team"
            policy=B.Policy(**{**B.policy(db,scope),
                "enabled":True, "models":[model.id], "apps":list(B.APPS) if individual else [],
                "day_requests":200 if total else 100,
                "day_fen":70 if total else 35,
                "week_fen":175 if total else 123,
                "month_fen":350 if total else 280,
                "rpm":30 if total else 15, "parallel":4 if total else 2})
            B.save_policy(operator,policy)
        for name in B.APPS:
            C.require(B.access(owner,name)[1]=={model.id}, "请核对模型与工具权限。")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--enable-deepseek-flash",action="store_true",required=True)
    p.parse_args()
    model=B.ModelEntry(id="deepseek-flash",title="DeepSeek Flash",provider="deepseek",
                       channel="deepseek",enabled=True,max_output=8500,revision=0)
    C.require((C.STATE/"edone.sqlite").is_file() and os.getenv("EDONE_COMPUTE_COURSES")=="1",
              "须先上线EDone 服务与课堂入口。")
    C.require(model.id in asyncio.run(G.catalog(model.channel)), "请先配置受限通道并确认模型目录。")
    with C.connection() as db:
        initialize(db,model)
    print("已启用试运行限额。仅为当前企业管理员开通网页、个人工具和课堂。")


if __name__=="__main__":
    try:
        main()
    except C.Problem as err:
        raise SystemExit(err.detail) from None
