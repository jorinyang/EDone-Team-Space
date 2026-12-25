"""EDone's authenticated 算力中心 and the constrained API client entry point."""
from __future__ import annotations

import hmac
import os
import re
import secrets
from contextlib import contextmanager, nullcontext

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import auth, compute_budget as budget, compute_gateway as gateway, compute_pricing as pricing
from . import compute_direct as direct, compute_features as features
from .core import (
    Context, Field, Identifier, Model, Problem, audit, connection, digest, dump, found, insert,
    key, now, one, parsed, require, rows, scalar, tool, transaction, update,
)

router = APIRouter()


@tool("compute.use", "使用算力中心，查询个人额度与授权模型。实际调用还需管理员分配模型及额度。",
      web_only=True)
def personal_limits(c):
    return dict(policy=budget.policy(c.db, c.uid), used=budget.totals(c.db, c.uid, budget.now()))


class Issue(Model):
    label: str = Field(min_length=1, max_length=50)
    models: list[budget.ModelID] = Field(min_length=1, max_length=200)
    days: int = Field(strict=True, ge=1, le=365)


class Revoke(Model):
    id: Identifier


class Catalog(Model):
    channel: Identifier


@contextmanager
def console(request, admin=False):
    require(auth.host(request) == auth.HOSTS["work"], "请从工作台打开算力中心", 404)
    write = request.method == "POST"
    with connection() as db:
        c = auth.web(db, request, mutate=write)
        auth.rate.use("compute:web:"+c.uid, 120)
        with transaction(db) if write else nullcontext():
            if write:
                # Recheck the session and role under the same write lock as the change.
                c = auth.web(db, request, mutate=True)
            if admin:
                c.admin_only()
            elif not c.admin:
                c.need("compute.use")
            yield c


def credentials(c, uid=None):
    items = rows(c.db, """SELECT k.id,k.uid,k.label,k.prefix,k.models,k.created,k.expires,k.last_used,k.revoked,
                     u.name FROM compute_keys k JOIN users u ON u.id=k.uid
                     WHERE (? IS NULL OR k.uid=?) ORDER BY (k.revoked IS NULL AND k.expires>?) DESC,
                     k.created DESC,k.rowid DESC LIMIT 500""", (uid,uid,now()))
    for item in items:
        item["models"] = parsed(item["models"])
    return items


def configured():
    try:
        _, channels = gateway.settings()
        return sorted(channels), "" if channels else "尚未配置 Sub2API 通道"
    except Problem as e:
        return [], e.detail


def visible_models(c, app, token=None):
    _, allowed = budget.access(c, app, token)
    channels, _ = configured()
    visible = []
    key_ready = None
    for item in rows(c.db, """SELECT m.id,m.title,m.provider,m.max_output,m.channel,m.custom_price,
                              d.id IS NOT NULL AS connected FROM compute_models m
                              LEFT JOIN compute_direct d ON m.id=d.id
                              WHERE m.enabled=1 ORDER BY m.provider,m.title,m.id"""):
        connected = item.pop("connected")
        if connected and key_ready is None:
            key_ready = direct.key_available()
        ready = connected and key_ready if item["channel"] == direct.CHANNEL else item["channel"] in channels
        if item["id"] in allowed and ready and (book := pricing.card(item)):
            item.pop("custom_price")
            item["price"] = book
            visible.append(item)
    return visible


@contextmanager
def station(request, name, *, dispatch=False):
    """A station action does not need a personal API key or a work-site cookie."""
    write = request.method == "POST"
    with connection() as db:
        host = auth.host(request)
        c = auth.web(db, request, mutate=write)
        auth.rate.use("compute:station:" + c.uid, 180)
        with transaction(db) if dispatch else nullcontext():
            if dispatch:
                c = auth.web(db, request, mutate=True)
            yield c, features.authorize(c, host, name)


@router.get("/api/compute/features/{name}")
def feature_options(request: Request, name: str):
    with station(request, name) as (c, item):
        models = visible_models(c, "center")
        require(models, "站内应用暂无可用模型，请联系管理员", 403)
        return dict(name=item.name, instruction=item.instruction,
                    models=[{k:row[k] for k in ("id","title","max_output")} for row in models],
                    **personal_limits(c))


@router.post("/api/compute/features/{name}/quote")
def feature_quote(request: Request, name: str, data: features.Quote):
    with station(request, name) as (c, item):
        return features.quote(c, item, data)


def prepare_feature(request, name, data):
    with station(request, name, dispatch=True) as (c, item):
        return features.reserve(c, item, data)


def result_for(ident):
    with connection() as db:
        return one(db, "SELECT cost_nano,estimated,state FROM compute_calls WHERE id=?", (ident,))


@router.post("/api/compute/features/{name}")
async def run_feature(request: Request, name: str, data: features.Task):
    ident, entry, body = await run_in_threadpool(prepare_feature, request, name, data)
    reply = await gateway.Delivery(ident).deliver(entry, gateway.CHAT, body)
    # Never render a provider's raw HTML, tool calls or hidden reasoning.
    choices = parsed(reply.body).get("choices")
    first = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
    msg = first.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    require(isinstance(content, str) and content.strip(),
            "模型未返回可显示的正文，请先在算力中心核对本次用量", 502)
    return dict(text=content, truncated=first.get("finish_reason") == "length",
                charge=await run_in_threadpool(result_for, ident))


@router.get("/api/compute")
def summary(request: Request):
    with console(request) as c:
        models, blocked = {}, {}
        for app in budget.APPS:
            try:
                available = visible_models(c, app)
                models[app] = [{k:v for k,v in row.items() if k != "channel"} for row in available]
                if not available:
                    blocked[app] = "还没有可用模型"
            except Problem as e:
                models[app] = []
                blocked[app] = e.detail if e.status != 503 else "模型通道待配置"
        bridge = os.getenv("EDONE_COMPUTE_COURSES") == "1"
        if not bridge:
            models["courses"] = []
            blocked["courses"] = "课堂尚未切换至算力中心"
        t = budget.now()
        return dict(policy=budget.policy(c.db, c.uid), report=budget.report(c.db, c.uid, as_of=t), course_bridge=bridge,
                    peak=pricing.is_peak(t),
                    models=models, blocked=blocked, keys=credentials(c,c.uid),
                    providers=budget.PROVIDERS, apps=budget.APPS, base_url="https://"+auth.HOSTS["api"]+"/v1")


@router.get("/api/compute/admin")
def admin_summary(request: Request):
    with console(request, admin=True) as c:
        channels, warning = configured()
        scopes = [budget.policy(c.db, scope) for scope in budget.SCOPES]
        models = rows(c.db, """SELECT m.*,d.base_url FROM compute_models m
                               LEFT JOIN compute_direct d ON d.id=m.id ORDER BY m.provider,m.title,m.id""")
        key_ready = any(item["base_url"] for item in models) and direct.key_available()
        for item in models:
            url = item.pop("base_url")
            is_direct = item["channel"] == direct.CHANNEL
            item.update(direct={"base_url": url} if is_direct else None,
                        enabled=bool(item["enabled"]), ready=bool(url and key_ready) if is_direct else item["channel"] in channels,
                        price=pricing.card(item), custom_price=parsed(item["custom_price"] or "null"))
        people = rows(c.db, """SELECT u.id,u.name,u.role,u.active,COALESCE(g.allow,1) AS granted
            FROM users u LEFT JOIN grants g ON g.uid=u.id AND g.tool='compute.use'
            ORDER BY u.role='admin' DESC,u.name,u.id""")
        t = budget.now()
        member_usage = {r["uid"]: r for r in rows(c.db, """SELECT uid,COALESCE(SUM(cost_nano),0) month_nano,
            COUNT(*) FILTER (WHERE started>=? AND state!='failed') day_requests
            FROM compute_calls WHERE started>=? GROUP BY uid""", (budget.windows(t)[0],budget.windows(t)[2]))}
        for user in people:
            user["policy"] = budget.policy(c.db, user["id"])
            user["used"] = member_usage.get(user["id"], dict(month_nano=0, day_requests=0))
        return dict(models=models, members=people, scopes=scopes, channels=channels, warning=warning,
                    prices={provider+":"+model:card for (provider,model),card in pricing.BOOK.items()},
                    course_bridge=os.getenv("EDONE_COMPUTE_COURSES") == "1",
                    report=budget.report(c.db, as_of=t), keys=credentials(c), protection=budget.guard.summary(c.db,t),
                    used={s:budget.totals(c.db,s,t) for s in budget.SCOPES})


@router.post("/api/compute/admin/policy")
def set_policy(request: Request, data: budget.Policy):
    with console(request, admin=True) as c:
        return budget.save_policy(c, data)


@router.post("/api/compute/admin/model")
def set_model(request: Request, data: budget.ModelEntry):
    with console(request, admin=True) as c:
        require(data.provider in budget.PROVIDERS, "请选择模型厂商", 422)
        if data.enabled:
            gateway.connect(data.channel)
            budget.guard.check_model(c.db, data.channel, data.id)
        budget.save(c.db, "compute_models", data)
        c.db.execute("DELETE FROM compute_direct WHERE id=?", (data.id,))
        audit(c, "compute.model", "enabled" if data.enabled else "disabled", data.id)
        return {"id": data.id, "revision": data.revision+1}


@router.post("/api/compute/admin/catalog")
async def admin_catalog(request: Request, data: Catalog):
    def authorize():
        with console(request, admin=True) as c:
            auth.rate.use("compute:catalog:"+c.uid, 20)
            audit(c, "compute.catalog", target=data.channel)
    await run_in_threadpool(authorize)
    return {"models": await gateway.catalog(data.channel)}


@router.post("/api/compute/admin/direct-model")
def set_direct_model(request: Request, data: direct.DirectEntry):
    with console(request, admin=True) as c:
        direct.save(c.db, data)
        audit(c, "compute.direct.model", "enabled" if data.enabled else "disabled", data.id)
        return {"id": data.id, "revision": data.revision + 1}


@router.post("/api/compute/admin/direct-catalog")
async def direct_catalog(request: Request, data: direct.Catalog):
    def authorize():
        with console(request, admin=True) as c:
            auth.rate.use("compute:catalog:" + c.uid, 20)
            target = direct.resolve(c.db, data)
            audit(c, "compute.direct.catalog", target=data.provider)
            return target
    url, secret = await run_in_threadpool(authorize)
    return {"models": await gateway.direct_catalog(url, secret)}


@router.post("/api/compute/keys")
def create_key(request: Request, data: Issue):
    with console(request) as c:
        models = {m["id"] for m in visible_models(c, "client")}
        require(set(data.models) <= models, "只能选择本人获准使用的模型")
        require(scalar(c.db, """SELECT COUNT(*) FROM compute_keys
            WHERE uid=? AND expires>? AND revoked IS NULL""", (c.uid,now())) < 16,
            "最多保留 16 把有效密钥，请先撤销不再使用的密钥", 409)
        secret = "sk-edc-" + secrets.token_urlsafe(32)
        mid = key("ck_")
        insert(c.db,"compute_keys",dict(id=mid,uid=c.uid,label=data.label,digest=digest(secret),
            prefix=secret[:14],models=dump(sorted(set(data.models))),created=now(),expires=now()+data.days*86400))
        audit(c,"compute.key.issue",target=mid)
        return dict(id=mid, secret=secret)


@router.post("/api/compute/revoke")
def revoke_key(request: Request, data: Revoke):
    with console(request) as c:
        row = found(one(c.db, "SELECT uid FROM compute_keys WHERE id=? AND revoked IS NULL", (data.id,)))
        require(row["uid"] == c.uid or c.admin)
        update(c.db, "compute_keys", data.id, {"revoked": now()})
        audit(c, "compute.key.revoke", target=data.id)
        return {"ok": True}


def client_auth(db, request):
    require(auth.host(request) == auth.HOSTS["api"], "此入口不可用", 404)
    auth.rate.use("compute:ip:"+auth.remote(request), 900)
    auths = request.headers.getlist("authorization")
    api_keys = request.headers.getlist("x-api-key")
    require(len(auths) + len(api_keys) == 1, "请提供一把个人算力密钥", 401)
    text = auths[0] if auths else "Bearer " + api_keys[0]
    match = re.fullmatch(r"(?i:Bearer) (sk-edc-[\w-]{43})", text, re.ASCII)
    require(match, "请使用算力中心签发的个人密钥", 401)
    user = one(db, """SELECT u.*,k.id AS kid FROM compute_keys k JOIN users u ON u.id=k.uid
        WHERE k.digest=? AND k.expires>? AND k.revoked IS NULL AND u.active=1""",
        (digest(match[1]), now()))
    require(user, "密钥无效、已撤销或账号已停用", 401)
    auth.renew_membership(db, user)
    return Context(db, user), user["kid"]


def error_response(e, endpoint):
    kind = {400:"invalid_request_error",401:"authentication_error",403:"permission_error",
            404:"not_found_error",429:"rate_limit_error"}.get(e.status, "api_error")
    payload = {"error":{"message":e.detail, "type":kind}}
    if isinstance(e, budget.Limit):
        payload["error"]["quota"] = e.quota
    if endpoint == "messages":
        payload["type"] = "error"
    return JSONResponse(payload, status_code=e.status,
                        headers={"WWW-Authenticate":"Bearer"} if e.status == 401 else {})


@router.get("/v1/models")
def models(request: Request):
    try:
        with connection() as db:
            c, token = client_auth(db, request)
            allowed = visible_models(c, "client", token)
            return dict(object="list", data=[dict(id=m["id"],object="model",created=0,
                                               owned_by=m["provider"]) for m in allowed])
    except Problem as e:
        return error_response(e, "models")


COURSE_FEATURES = {
    "test":"课堂 · 连接测试", "quiz":"课堂 · 生成题库", "package":"课堂 · 生成课程",
    "outline":"课堂 · 整理大纲", "answer":"课堂 · 简答评分", "grade":"课堂 · 作业评分",
    "batch":"课堂 · 批量重评",
}


def course_auth(db, request, raw):
    require(os.getenv("EDONE_COMPUTE_COURSES") == "1" and
            auth.host(request) == auth.HOSTS["courses"] and request.client and
            request.client.host in ("127.0.0.1","::1"), "课堂入口不可用", 404)
    stamp = request.headers.get("x-edone-compute", "")
    secret = os.getenv("EDONE_YSCOT_SECRET", "")
    match = re.fullmatch(r"(\d{10})\.([a-f0-9]{32})\.([a-f0-9]{64})", stamp)
    require(match and len(secret) >= 48 and abs(now() - int(match[1])) <= 30, "课堂请求已失效", 401)
    signed = f"course-compute-v1.{match[1]}.{match[2]}.".encode() + raw
    require(hmac.compare_digest(match[3], hmac.digest(secret.encode(), signed, "sha256").hex()),
            "课堂身份校验失败", 401)
    data = gateway.body_json(raw)
    room = data.get("room", "")
    uid = data.get("uid")
    require(isinstance(room, str) and re.fullmatch(r"[A-Z0-9_-]{0,48}", room, re.I | re.ASCII)
            and isinstance(uid, str), "课堂场次或身份无效", 400)
    user = one(db, "SELECT * FROM users WHERE id=? AND active=1", (uid,))
    require(user, "课堂成员已停用", 403)
    auth.renew_membership(db, user)
    body = data.get("body")
    require(isinstance(body, dict), "无效的课堂请求", 400)
    feature = data.get("feature", "")
    require(isinstance(feature, str) and (not feature or feature in COURSE_FEATURES), "课堂功能无效", 400)
    return Context(db, user), body, room, "cr_"+match[2], COURSE_FEATURES.get(feature)


def prepare(request, raw, app, endpoint):
    with connection() as db:
        token = rid = feature = None
        room = ""
        if app == "courses":
            c, body, room, rid, feature = course_auth(db, request, raw)
            course = budget.policy(db, app)
            require(course["enabled"] and len(course["models"]) == 1, "课堂算力尚未启用")
            body["model"] = course["models"][0]
            body["stream"] = False
        elif app == "client":
            c, token = client_auth(db, request)
            body = gateway.body_json(raw)
        else:
            require(auth.host(request) == auth.HOSTS["work"], "请从工作台打开算力中心", 404)
            c = auth.web(db, request, mutate=True)
            data = gateway.body_json(raw)
            text = data.get("text")
            require(isinstance(text, str) and 0 < len(text.strip()) <= 4000, "请输入不超过 4000 字的内容", 422)
            body = {"model":data.get("model"), "messages":[{"role":"user","content":text.strip()}]}
        incoming, requested, field = gateway.validate(body, endpoint, c.uid)
        ident, entry, output = budget.reserve(c, app, body["model"], incoming, requested,
                                    512 if app == "center" else 4096, token=token, room=room, request_id=rid,
                                    explicit_cache=gateway.explicit_cache(body), feature=feature)
        body[field] = output
        return ident, entry, body


async def invoke(request, app, endpoint):
    try:
        require(not request.headers.get("content-encoding") and
                request.headers.get("content-type","").split(";")[0].strip().lower() == "application/json",
                "请使用 application/json", 415)
        require(int(request.headers.get("content-length","0")) <= gateway.MAX_INPUT, "请求过大", 413)
        raw = await request.body()
        ident, entry, body = await run_in_threadpool(prepare, request, raw, app, endpoint)
        return await gateway.Delivery(ident).deliver(entry, endpoint, body)
    except Problem as e:
        if app != "center":
            return error_response(e, endpoint)
        raise


@router.post("/api/compute/play")
async def play(request: Request):
    return await invoke(request, "center", gateway.CHAT)


@router.post("/__compute/course")
async def classroom(request: Request):
    return await invoke(request, "courses", gateway.CHAT)


@router.post("/v1/chat/completions")
@router.post("/v1/messages")
@router.post("/v1/responses")
async def generate(request: Request):
    return await invoke(request, "client", request.url.path.removeprefix("/v1/"))
