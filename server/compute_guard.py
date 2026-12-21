"""Optional, operator-configured sliding USD protection for private service keys.

Sub2API v0.2.30 starts its 1d and 7d windows at midnight. Check a genuine
look-back as well, inside EDone's existing reservation transaction. All units
here are billionths of a USD. They are never added to the RMB budget.
"""
from __future__ import annotations

from decimal import Decimal
from pydantic import model_validator

from . import compute_pricing as pricing
from .core import Field, Model, one, rows, require, dump

SPAN = (("24h", 86400), ("7d", 7 * 86400))


class Guard(Model):
    channel: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,48}$")
    # Prices in USD per million tokens, including the actual gateway multiplier.
    prices: dict[str, pricing.CustomPrice] = Field(min_length=1, max_length=200)
    day: int = Field(strict=True, gt=0, le=10**15)
    week: int = Field(strict=True, gt=0, le=10**15)
    lifetime: int = Field(strict=True, gt=0, le=10**15)
    # Consumption before cutover: a total plus just the timestamp and amount
    # for each still-relevant request. Never copy prompts, identities or keys.
    brought_forward: int = Field(default=0, ge=0, strict=True)
    recent: list[tuple[int, int]] = Field(default_factory=list, max_length=20000)

    @model_validator(mode="after")
    def positive_prices(self):
        if any(Decimal(v)<=0 for p in self.prices.values() for v in p.model_dump().values()):
            raise ValueError("Gateway prices must be positive")
        return self


def initialize(db, rule: Guard, t):
    require(all(0 < at <= t and cost >= 0 for at,cost in rule.recent) and
            sum(cost for _,cost in rule.recent) <= rule.brought_forward,
            "网关历史用量不符", 422)
    require(not one(db,"SELECT 1 FROM compute_guards WHERE channel=?",(rule.channel,)),
            "此通道已有保护配置",409)
    db.execute("INSERT INTO compute_guards(channel,config) VALUES (?,?)", (rule.channel,dump(rule.model_dump())))


def charge(rate, counts):
    # API key usage fields on the private gateway have eight decimal places.
    return (pricing.charge(rate, counts) + 5) // 10 * 10


def windows(db, rule, t):
    values=one(db, """SELECT COALESCE(SUM(gateway_nano) FILTER(WHERE started>?),0) d,
        COALESCE(SUM(gateway_nano) FILTER(WHERE started>?),0) w,
        COALESCE(SUM(gateway_nano),0) total FROM compute_calls WHERE gateway_channel=?""",
        (t-SPAN[0][1],t-SPAN[1][1],rule.channel))
    day, week = (sum(cost for at,cost in rule.recent if at>t-span) for _,span in SPAN)
    return (("24h","最近 24 小时",values["d"]+day,rule.day),
            ("7d","最近 7 天",values["w"]+week,rule.week),
            ("lifetime","累计",values["total"]+rule.brought_forward,rule.lifetime))


def check_model(db, channel, model):
    row=one(db,"SELECT config FROM compute_guards WHERE channel=?",(channel,))
    if not row:
        return None
    rule=Guard.model_validate_json(row["config"])
    price=rule.prices.get(model)
    require(price and rule.channel==channel,
            "请管理员先核对该模型的私有网关保护单价",503)
    return rule


def project(db, entry, t, incoming, requested, capacity, snapshot):
    rule=check_model(db,entry["channel"],entry["id"])
    if not rule:
        return capacity
    rate=rule.prices[entry["id"]].model_dump()
    snapshot["gateway_rate"]=rate
    for span,label,used,cap in windows(db,rule,t):
        # Round the provision up to the gateway's smallest ledger unit.
        available=pricing.output_capacity(rate,incoming,(cap-used)//10*10)
        if available < (requested or 1):
            advice="请联系管理员复核" if span=="lifetime" else "请稍后重试或联系管理员复核"
            from .compute_budget import Limit
            raise Limit("gateway",span,"私有网关"+label+"保护额度不足，"+advice)
        capacity=min(capacity,available)
    return capacity


def provision(snapshot, entry, incoming, output):
    if "gateway_rate" not in snapshot:
        return {}
    amount=pricing.provision(snapshot["gateway_rate"],incoming,output)
    return dict(gateway_channel=entry["channel"],gateway_nano=(amount+9)//10*10)


def summary(db,t):
    out=[]
    for row in rows(db,"SELECT channel,config FROM compute_guards ORDER BY channel"):
        rule=Guard.model_validate_json(row["config"])
        out.append(dict(channel=rule.channel,windows=[
            dict(id=span,label=label,used_nano=used,limit_nano=limit,review=used*5>=limit*4)
            for span,label,used,limit in windows(db,rule,t)]))
    return out
