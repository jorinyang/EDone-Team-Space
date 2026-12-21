"""Initialize sliding limits for a dedicated, already restricted gateway channel.

Read a non-secret JSON price and allowance file on stdin. The existing usage
must be reconciled first. Do not pass vendor or gateway credentials.
"""
import argparse
from pathlib import Path
import sys

from pydantic import ValidationError

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server import app, core as C, compute_guard as guard, compute_gateway as gateway  # noqa: E402,F401


def install(db, rule):
    with C.transaction(db):
        C.require(not C.scalar(db, "SELECT 1 FROM compute_calls WHERE finished IS NULL LIMIT 1"),
                  "请在没有进行中调用时执行。")
        enabled = {r[0] for r in db.execute(
            "SELECT id FROM compute_models WHERE channel=? AND enabled=1", (rule.channel,))}
        C.require(enabled and enabled <= rule.prices.keys(), "请核实通道已启用的全部模型与价格。")
        guard.initialize(db,rule,C.now())
        operator=C.Context(db,{"id":None,"name":"算力网关保护设置"},channel="deployment")
        C.audit(operator,"compute.protection",target=rule.channel)
        return guard.summary(db,C.now())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--initialize",action="store_true",help="读取已核对的通道保护配置，仅用于首次启用")
    args=parser.parse_args()
    C.require((C.STATE/"edone.sqlite").is_file(),"找不到已初始化的工作区。")
    with C.connection() as db:
        if args.initialize:
            rule=guard.Guard.model_validate_json(sys.stdin.buffer.read(2*1024*1024))
            gateway.connect(rule.channel)
            report=install(db,rule)
        else:
            report=guard.summary(db,C.now())
        print(C.dump(report))


if __name__=="__main__":
    try:
        main()
    except ValidationError:
        raise SystemExit("配置字段或价格有误，已停止。") from None
    except C.Problem as error:
        raise SystemExit(error.detail) from None
