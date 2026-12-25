"""Shared, application and member budgets. All counters use the same call row.

A write transaction reserves capacity before dispatch. Network I/O never holds
that transaction. Periods are calendar periods in Shanghai, not rolling limits.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Annotated
import time

from . import compute_guard as guard, compute_pricing as pricing
from .core import (
    Context, Field, Model, Problem, audit, dump, found, insert, key, now,
    one, parsed, require, rows, scalar, transaction, update,
)

APPS = {"center": "算力中心", "courses": "课堂运行", "client": "个人工具"}
SCOPES = {"team": "全团队", **APPS}
PROVIDERS = {
    "anthropic": "Claude", "openai": "OpenAI", "gemini": "Gemini",
    "zhipu": "智谱 GLM", "deepseek": "DeepSeek", "aliyun": "阿里云百炼",
    "minimax": "MiniMax", "kimi": "Kimi", "other": "其他",
}
ModelID = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.:/+-]{0,119}$")]
Count = Annotated[int, Field(ge=0, le=10**12, strict=True)]
SHANGHAI = pricing.SHANGHAI
Fen = Annotated[int, Field(ge=0, le=100_000_000, strict=True)]
PERIODS = (("day", "今日"), ("week", "本周"), ("month", "本月"))
LEASE = 300


class Policy(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    revision: Count
    enabled: bool = Field(strict=True)
    models: list[ModelID] = Field(max_length=200)
    apps: list[str] = Field(max_length=3)
    day_requests: Count
    day_fen: Fen
    week_fen: Fen
    month_fen: Fen
    rpm: int = Field(strict=True, ge=0, le=100000)
    parallel: int = Field(strict=True, ge=1, le=1000)


class ModelFields(Model):
    id: ModelID
    title: str = Field(min_length=1, max_length=64)
    provider: str = Field(max_length=24)
    enabled: bool = Field(strict=True)
    max_output: int = Field(strict=True, ge=1, le=131072)
    revision: Count
    custom_price: pricing.CustomPrice | None = None


class ModelEntry(ModelFields):
    channel: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,48}$")


def initial_fen(tokens):
    """One-time allowance conversion only. Flash peak, 75% fresh in, 25% out."""
    if not tokens:
        return 0
    return min(100_000_000, max(1, (tokens * 35 + 50_000) // 100_000))


def migrate_cny(db):
    """Runs in core.init's write transaction. Old token counters stay read-only."""
    for table, additions in (
        ("compute_models", {"custom_price": "TEXT"}),
        ("compute_policies", {p+"_fen": "INTEGER" for p, _ in PERIODS}),
        ("compute_calls", dict(cost_nano="INTEGER", reserved_nano="INTEGER", price_snapshot="TEXT",
                               cached_tokens="INTEGER", write_tokens="INTEGER", long_write_tokens="INTEGER",
                               gateway_channel="TEXT", gateway_nano="INTEGER")),
    ):
        columns = {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}
        for name, kind in additions.items():
            if name not in columns:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
    db.execute("CREATE INDEX IF NOT EXISTS compute_guard_time ON compute_calls(gateway_channel,started,gateway_nano)")
    for rule in rows(db, """SELECT * FROM compute_policies
            WHERE day_fen IS NULL OR week_fen IS NULL OR month_fen IS NULL"""):
        values = {p+"_fen": initial_fen(rule[p+"_tokens"]) for p, _ in PERIODS if rule[p+"_fen"] is None}
        update(db, "compute_policies", rule["id"], dict(values, revision=rule["revision"]+1))
    # Old calls lack cache splits. Keep them clearly marked as estimates.
    # Never guess a price for an unknown model or silently grant free use.
    for row in db.execute("""SELECT c.id,c.model,c.started,c.input_tokens,c.output_tokens,c.units,c.state,
            m.provider,m.custom_price FROM compute_calls c JOIN compute_models m ON m.id=c.model
            WHERE c.cost_nano IS NULL AND c.price_snapshot IS NULL"""):
        book = pricing.card(dict(id=row["model"], provider=row["provider"], custom_price=row["custom_price"]))
        snapshot = dict(legacy=True)
        amount = 0 if not row["units"] or row["state"] == "failed" else None
        if book and amount is None:
            snapshot.update(pricing.freeze(book, row["started"]))
            inp = row["input_tokens"] or 0
            out = row["output_tokens"] if row["output_tokens"] is not None else row["units"] - inp
            rate = pricing.select(snapshot, inp)
            amount = pricing.charge(rate, pricing.Usage(inp, out))
        update(db, "compute_calls", row["id"], dict(cost_nano=amount, reserved_nano=amount,
               price_snapshot=dump(snapshot), estimated=int(row["state"] != "failed")))


def policy(db, scope):
    row = one(db, "SELECT * FROM compute_policies WHERE id=?", (scope,))
    if row:
        for p, _ in PERIODS:
            row.pop(p+"_tokens")
        row.update(enabled=bool(row["enabled"]), apps=parsed(row["apps"]), models=parsed(row["models"]))
        return row
    shared = scope in SCOPES
    return dict(
        id=scope, enabled=scope in ("center", "client"), models=[],
        apps=[] if shared else ["center"], day_requests=0 if shared else 100,
        day_fen=0 if shared else 35, week_fen=0 if shared else 123, month_fen=0 if shared else 280,
        parallel=16 if shared else 2, rpm=120 if shared else 15, revision=0,
    )


def scope_name(scope):
    return SCOPES.get(scope, "个人")


def save(db, table, data):
    # The caller holds the write transaction and validated the record.
    record = data.model_dump()
    ident = record.pop("id")
    revision = record["revision"]
    previous = scalar(db, f"SELECT revision FROM {table} WHERE id=?", (ident,))
    require((previous or 0) == revision, "配置已更新，请刷新后重试", 409)
    record["revision"] += 1
    if table == "compute_models":
        custom = record.get("custom_price")
        if custom is not None:
            require(all(Decimal(v) > 0 for v in custom.values()), "自定义单价必须大于零", 422)
            record["custom_price"] = dump(custom)
        require(not data.enabled or custom or pricing.preset(data.provider, ident),
                "该模型缺少价格，请先设置人民币单价", 422)
    if table == "compute_policies" and not previous:
        # Required by legacy schema. Rollback must disable new spending first.
        record.update(day_tokens=0, week_tokens=0, month_tokens=0)
    for k in ("models", "apps"):
        if k in record:
            record[k] = dump(record[k])
    if previous:
        update(db, table, ident, record)
    else:
        insert(db, table, dict(id=ident, **record))


def save_policy(c, data: Policy):
    scope = data.id
    db = c.db
    require(len(set(data.models)) == len(data.models) and len(set(data.apps)) == len(data.apps)
            and set(data.apps) <= APPS.keys(), "模型或工具选择无效", 422)
    require(set(data.models) <= {r[0] for r in db.execute("SELECT id FROM compute_models")},
            "请从已接入的模型中选择", 422)
    if scope in SCOPES:
        require(not data.apps, "工具策略不能配置其他工具", 422)
        if scope == "courses":
            require(len(data.models) <= 1 and (not data.enabled or data.models),
                    "请为课堂指定一个模型", 422)
    else:
        found(one(db, "SELECT id FROM users WHERE id=?", (scope,)), "成员不存在")
        require(not data.enabled or (data.models and data.apps), "请选择可用模型和工具", 422)
        if not data.enabled or "client" not in data.apps:
            db.execute("UPDATE compute_keys SET revoked=? WHERE uid=? AND revoked IS NULL", (now(), scope))
        else:
            # A credential must never regain removed scopes on a later re-grant.
            for row in rows(db, "SELECT id,models FROM compute_keys WHERE uid=? AND revoked IS NULL", (scope,)):
                keep = [m for m in parsed(row["models"]) if m in data.models]
                update(db, "compute_keys", row["id"], {"models": dump(keep)} if keep else {"revoked": now()})
    save(db, "compute_policies", data)
    audit(c, "compute.policy", "enabled" if data.enabled else "disabled", scope)
    return policy(db, scope)


def access(c, app, token=None):
    """Reload mutable membership and grants, including for non-browser callers."""
    user = one(c.db, "SELECT * FROM users WHERE id=? AND active=1", (c.uid,))
    require(user, "账号已停用", 401)
    live = Context(c.db, user)
    live.need("compute.use")
    if app == "courses":
        live.need("course.room.list")
    limits = [policy(c.db, name) for name in ("team", app, c.uid)]
    for rule in limits:
        require(rule["enabled"], scope_name(rule["id"]) + "尚未开通算力")
    member = limits[-1]
    require(app in member["apps"], "当前账号未获此工具的算力权限")
    models = set(member["models"])
    for rule in limits[:2]:
        if rule["models"]:
            models.intersection_update(rule["models"])
    if token:
        cred = one(c.db, """SELECT models FROM compute_keys WHERE id=? AND uid=?
            AND revoked IS NULL AND expires>?""", (token, c.uid, now()))
        require(cred, "密钥已过期或撤销", 401)
        models.intersection_update(parsed(cred["models"]))
    return limits, models


def windows(t):
    day = datetime.fromtimestamp(t, SHANGHAI).replace(hour=0, minute=0, second=0, microsecond=0)
    week = day - timedelta(days=day.weekday())
    return int(day.timestamp()), int(week.timestamp()), int(day.replace(day=1).timestamp())


def expire(db, t):
    # An abrupt process exit cannot free an already-dispatched request for free.
    # We keep its reserved usage and mark it as an estimate.
    db.execute("""UPDATE compute_calls SET state='interrupted', estimated=1, finished=?, code=504
                  WHERE finished IS NULL AND started<=?""", (t, t - LEASE))


def totals(db, scope, t):
    day, week, month = windows(t)
    clause = "1" if scope == "team" else "app=:id" if scope in APPS else "uid=:id"
    return one(db, f"""SELECT
        COUNT(*) FILTER (WHERE started>=:day AND state!='failed') day_requests,
        COALESCE(SUM(cost_nano) FILTER (WHERE started>=:day),0) day_nano,
        COALESCE(SUM(cost_nano) FILTER (WHERE started>=:week),0) week_nano,
        COALESCE(SUM(cost_nano) FILTER (WHERE started>=:month),0) month_nano,
        COUNT(*) FILTER (WHERE started>=:day AND cost_nano IS NULL) day_unpriced,
        COUNT(*) FILTER (WHERE started>=:week AND cost_nano IS NULL) week_unpriced,
        COUNT(*) FILTER (WHERE started>=:month AND cost_nano IS NULL) month_unpriced,
        COALESCE(SUM(units) FILTER (WHERE started>=:day),0) day_tokens,
        COALESCE(SUM(units) FILTER (WHERE started>=:week),0) week_tokens,
        COALESCE(SUM(units) FILTER (WHERE started>=:month),0) month_tokens,
        COUNT(*) FILTER (WHERE started>:minute) rpm,
        COUNT(*) FILTER (WHERE finished IS NULL AND started>:lease) parallel
        FROM compute_calls WHERE {clause} AND started>=:oldest""",
        dict(day=day, week=week, month=month, minute=t-60, lease=t-LEASE,
             oldest=min(week, month, t-LEASE), id=scope))


def next_reset(period, t):
    day, week, month = windows(t)
    if period == "day":
        return day + 86400
    if period == "week":
        return week + 7 * 86400
    start = datetime.fromtimestamp(month, SHANGHAI)
    return int((start + timedelta(days=32)).replace(day=1).timestamp())


def reset_text(reset):
    return datetime.fromtimestamp(reset, SHANGHAI).strftime("北京时间 %Y-%m-%d %H:%M 重置")


def yuan(amount):
    return "¥" + f"{Decimal(amount) / 10**9:.9f}".rstrip("0").rstrip(".")


class Limit(Problem):
    """Only non-sensitive scope names, never a member id or someone else's usage."""
    def __init__(self, scope, period, detail, reset=None, **fields):
        super().__init__(429, detail + "。本次未调用模型，不扣额度。")
        self.quota = dict(scope=scope if scope in SCOPES or scope == "gateway" else "personal", period=period,
                          reset_at=reset, **fields)


def projection(c, app, model, incoming, requested, default_max, t, token=None, explicit_cache=False):
    """The preview is advisory. Repeat every check under the reservation lock."""
    db = c.db
    rules, allowed = access(c, app, token)
    require(model in allowed, "未授权此模型")
    entry = one(db, "SELECT * FROM compute_models WHERE id=? AND enabled=1", (model,))
    require(entry, "该模型未启用")
    book = pricing.card(entry)
    require(book, "模型缺少人民币单价，请联系管理员", 503)
    snapshot = pricing.freeze(book, t, explicit=explicit_cache)
    rate = pricing.select(snapshot, incoming)
    cap = entry["max_output"]
    require(requested is None or requested <= cap, f"模型输出上限为 {cap} tokens", 400)
    capacity = cap
    for rule in rules:
        current = totals(db, rule["id"], t)
        prefix = scope_name(rule["id"])
        for field, label in (("parallel", "并发"), ("rpm", "每分钟请求"), ("day_requests", "今日请求")):
            if rule[field] and current[field] >= rule[field]:
                reset = next_reset("day", t) if field == "day_requests" else None
                advice = (reset_text(reset) if reset else
                          "请在一分钟后重试" if field == "rpm" else "请等当前请求结束后重试")
                raise Limit(rule["id"], field, f"{prefix}{label}已达上限（{rule[field]} 次），{advice}",
                            reset, maximum=rule[field])
        for p, label in PERIODS:
            limit = rule[p+"_fen"] * pricing.NANO_PER_FEN
            if not limit:
                continue
            require(not current[p+"_unpriced"], prefix + label + "有未定价的旧记录，请联系管理员核对", 429)
            remaining = limit - current[p+"_nano"]
            available = pricing.output_capacity(rate, incoming, remaining)
            if available < (requested or 1):
                reset = next_reset(p, t)
                minimum = pricing.provision(rate, incoming, requested or 1)
                left = max(remaining, 0)
                hint = "，请缩短输入或降低输出上限" if left else ""
                raise Limit(rule["id"], p, f"{prefix}{label}人民币额度不足，剩余 {yuan(left)} / {yuan(limit)}"
                            f"{hint}。{reset_text(reset)}", reset,
                            remaining_nano=left, limit_nano=limit, minimum_nano=minimum)
            capacity = min(capacity, available)
    capacity = guard.project(db, entry, t, incoming, requested, capacity, snapshot)
    output = requested or min(default_max, capacity)
    reserved = pricing.provision(rate, incoming, output)
    snapshot.update(input=incoming, output=output)
    return entry, output, reserved, snapshot


def reserve(c, app, model, incoming, requested, default_max, *, token=None, room="", request_id=None,
            explicit_cache=False, feature=None):
    """Reserve once across all three scopes; a rejection never consumes a call."""
    db = c.db
    with transaction(db):
        t = now()
        expire(db, t)
        entry, output, reserved, snapshot = projection(
            c, app, model, incoming, requested, default_max, t, token, explicit_cache)
        if feature:
            snapshot["feature"] = feature
        ident = request_id or key("cc_")
        require(not scalar(db, "SELECT 1 FROM compute_calls WHERE id=?", (ident,)), "请勿重复发送请求", 409)
        insert(db, "compute_calls", dict(id=ident, uid=c.uid, app=app, model=model, started=t,
            room=room, key_id=token, state="pending", units=incoming+output,
            cost_nano=reserved, reserved_nano=reserved, price_snapshot=dump(snapshot),
            **guard.provision(snapshot, entry, incoming, output)))
        if token:
            update(db, "compute_keys", token, {"last_used": t})
        return ident, entry, output


def finish(ident, started, state, code, usage=None):
    from .core import connection
    with connection() as db, transaction(db):
        call = one(db, "SELECT price_snapshot FROM compute_calls WHERE id=? AND finished IS NULL", (ident,))
        if not call:
            return
        elapsed = max(0, int(1000 * (time.monotonic() - started)))
        # Unknown usage on a partial delivery keeps the reservation. A definite
        # rejection (no output) releases it. The final update is idempotent.
        inp = out = read = write = long_write = None
        snapshot = parsed(call["price_snapshot"] or "{}")
        usd = 0 if "gateway_rate" in snapshot and state == "failed" else None
        cost = actual = 0 if state == "failed" else None
        if usage and state != "failed":
            counts = pricing.Usage(*usage)
            inp, out, read, write, long_write = counts
            actual = inp + out
            rate = pricing.select(snapshot, inp)
            if "gateway_rate" in snapshot:
                usd = guard.charge(snapshot["gateway_rate"], counts)
            cost = pricing.charge(rate, counts)
        db.execute("""UPDATE compute_calls SET finished=?,elapsed_ms=?,state=?,code=?,input_tokens=?,
            output_tokens=?,units=coalesce(?,units),estimated=?,cached_tokens=?,write_tokens=?,long_write_tokens=?,
            cost_nano=coalesce(?,cost_nano),gateway_nano=coalesce(?,gateway_nano) WHERE id=? AND finished IS NULL""",
            (now(), elapsed, state, code, inp, out, actual, int(actual is None), read, write, long_write, cost, usd, ident))


def report(db, uid=None, *, as_of=None):
    # Use one instant for the report and the peak-rate indicator.
    t = now() if as_of is None else as_of
    day, _, month = windows(t)
    params = {"user": uid, "since": day-6*86400, "month": month}
    condition = "uid=:user" if uid else "1"
    week = rows(db, f"""SELECT (started-:since)/86400 AS pos, SUM(units) tokens, COALESCE(SUM(cost_nano),0) nano,
        COUNT(*) FILTER(WHERE state!='failed') requests FROM compute_calls
        WHERE {condition} AND started>=:since GROUP BY pos""", params)
    series = {v["pos"]: v for v in week}
    by_model = rows(db, f"""SELECT model,SUM(units) tokens,COALESCE(SUM(cost_nano),0) nano,COUNT(*) requests FROM compute_calls
        WHERE {condition} AND started>=:month AND state!='failed' GROUP BY model
        ORDER BY nano DESC""", params)
    by_app = rows(db, f"""SELECT app,SUM(units) tokens,COALESCE(SUM(cost_nano),0) nano,COUNT(*) requests FROM compute_calls
        WHERE {condition} AND started>=:month AND state!='failed' GROUP BY app""", params)
    by_feature = rows(db, f"""SELECT app, json_extract(price_snapshot,'$.feature') feature,
        COALESCE(SUM(cost_nano),0) nano,COUNT(*) requests FROM compute_calls
        WHERE {condition} AND started>=:month AND state!='failed' GROUP BY app,feature ORDER BY nano DESC""", params)
    by_period = rows(db, f"""SELECT COALESCE(json_extract(price_snapshot,'$.period'),'未定价') period,
        SUM(units) tokens,COALESCE(SUM(cost_nano),0) nano,COUNT(*) requests,
        COALESCE(SUM(input_tokens) FILTER(WHERE estimated=0),0) input,
        COALESCE(SUM(cached_tokens) FILTER(WHERE estimated=0),0) cached,
        COALESCE(SUM(output_tokens) FILTER(WHERE estimated=0),0) output,
        COUNT(*) FILTER(WHERE estimated!=0 OR finished IS NULL) estimates FROM compute_calls
        WHERE {condition} AND started>=:month AND state!='failed' GROUP BY period""", params)
    calls = rows(db, f"""SELECT x.id,x.model,x.app,x.room,x.started,x.state,x.units,x.input_tokens,
        x.output_tokens,x.estimated,x.code,x.elapsed_ms,x.uid,k.label,u.name,x.cost_nano,x.reserved_nano,
        x.cached_tokens,x.write_tokens,x.long_write_tokens,x.price_snapshot FROM compute_calls x
        JOIN users u ON u.id=x.uid LEFT JOIN compute_keys k ON k.id=x.key_id
        WHERE {'x.uid=:user' if uid else '1'} ORDER BY x.started DESC,x.rowid DESC LIMIT 50""", params)
    for call in calls:
        snapshot = parsed(call.pop("price_snapshot") or "{}")
        incoming = call["input_tokens"] if call["input_tokens"] is not None else snapshot.get("input", 0)
        call.update(feature=snapshot.get("feature"), rate=pricing.select(snapshot, incoming) if snapshot.get("rates") else None,
                    usd=snapshot.get("usd"), as_of=snapshot.get("as_of"),
                    reserved_input=snapshot.get("input"), reserved_output=snapshot.get("output"))
    return dict(used=totals(db, uid or "team", t), models=by_model, apps=by_app, features=by_feature, periods=by_period, recent=calls,
                week=[dict(series.get(i, {"tokens": 0, "requests": 0, "nano": 0}), date=params["since"]+i*86400)
                      for i in range(7)])
