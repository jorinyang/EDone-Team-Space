"""Versioned text API prices. Money never passes through binary floating point.

Admins enter cents. The call ledger holds nanoyuan, so even one DeepSeek
cache hit is billable. A request carries its own rate card through settlement.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING
from typing import Annotated, NamedTuple

from pydantic import Field
from .core import Model, parsed, require

SHANGHAI = timezone(timedelta(hours=8))
NANO_PER_FEN = 10_000_000
AS_OF = "2026-12-20"
USD = Decimal("6.7060")  # 2026-12-18 CFETS central parity, fixed budget rate
# The official holiday breaks. Weekend make-up days remain weekends per the
# provider's Monday-Friday rule. Review this table before each calendar year.
BREAKS = {
    2026: ((101, 103), (215, 223), (404, 406), (501, 505), (619, 621), (925, 927), (1001, 1007)),
    2027: ((101, 103), (205, 213), (403, 405), (501, 505), (609, 609), (915, 915), (1001, 1007)),
}
SOURCES = {
    "deepseek": "https://api-docs.deepseek.com/zh-cn/quick_start/pricing/",
    "zhipu": "https://bigmodel.cn/pricing",
    "aliyun": "https://help.aliyun.com/zh/model-studio/model-pricing",
    "kimi": "https://platform.kimi.com/docs/pricing/chat",
    "minimax": "https://platform.minimax.cn/docs/pricing/overview",
    "openai": "https://developers.openai.com/api/docs/pricing",
    "anthropic": "https://platform.claude.com/docs/en/about-claude/pricing",
    "gemini": "https://ai.google.dev/gemini-api/docs/pricing",
}

# A manual override is intentional and complete. Missing prices must never
# be interpreted as a free or default-priced route.
Rate = Annotated[str, Field(pattern=r"^(?:0|[1-9][0-9]{0,4})(?:\.[0-9]{1,6})?$")]


class CustomPrice(Model):
    input: Rate
    read: Rate
    output: Rate
    write: Rate
    long_write: Rate


class Usage(NamedTuple):
    # Input includes all cache classes. They are disjoint, not surcharges.
    input: int
    output: int
    read: int = 0
    write: int = 0
    long_write: int = 0


def is_peak(t):
    local = datetime.fromtimestamp(t, SHANGHAI)
    date = local.month * 100 + local.day
    return (local.weekday() < 5 and (9 <= local.hour < 12 or 14 <= local.hour < 18)
            and not any(a <= date <= b for a, b in BREAKS.get(local.year, ())))


def plain(n):
    return format(n.normalize(), "f")


def band(label, inp, read, out, write=None, long_write=None, *, usd=False, upto=None):
    factor = USD if usd else Decimal(1)
    def unit(value):
        return plain(Decimal(value) * factor)
    return dict(label=label, upto=upto, input=unit(inp), read=unit(read), output=unit(out),
                write=unit(write or inp), long_write=unit(long_write or write or inp))


def add(provider, models, rates, *, usd=False, note="", clock=False, source=None):
    card = dict(source=source or SOURCES[provider], as_of=AS_OF, usd=str(USD) if usd else None,
                clock=clock, note=note, rates=rates)
    for name in models.split():
        BOOK[(provider, name.lower())] = card


BOOK = {}
PEAK_NOTE = "北京时间周一至周五 09:00–12:00、14:00–18:00 为高峰，周末和中国法定节假日全天空闲。按请求发起时刻定价。"
add("deepseek", "deepseek-flash deepseek-v4-flash deepseek-v4-flash-vision-exp", [
    band("空闲", "1", "0.02", "4"), band("高峰", "2", "0.04", "8")], clock=True, note=PEAK_NOTE)
add("deepseek", "deepseek-v4-pro", [
    band("空闲", "4.5", "0.15", "13.5"), band("高峰", "9", "0.30", "27")], clock=True, note=PEAK_NOTE)
add("zhipu", "glm-5.4", [band("标准", "8", "2", "28")])
add("zhipu", "glm-5.3-flash", [band("标准", "0.8", "0.23", "2.8")])
add("zhipu", "glm-5.3-flashx", [band("标准", "2", "0.57", "7")])
add("minimax", "MiniMax-M4", [band("标准", "5", "0.30", "20")])
add("minimax", "MiniMax-M4-Highspeed", [band("高速", "10", "0.60", "40")])
add("minimax", "MiniMax-M3.1-Flash", [band("标准", "1", "0.10", "4")])
for model, inp, read, output in (
    ("kimi-k3", "20", "2", "100"), ("kimi-k3.1-pro", "13", "1.3", "68"),
    ("kimi-k3.1-pro-highspeed", "26", "1.3", "136"),
):
    add("kimi", model, [band("标准", inp, read, output, inp, str(int(inp) * 2))],
        note="默认写入缓存 5 分钟，长时写入 1 小时。")
add("aliyun", "qwen3.5-plus qwen3.5-plus-2026-04-20", [
    band("≤128K", "0.8", "0.16", "4.8", "1", upto=128000),
    band("128K–256K", "2", "0.4", "12", "2.5", upto=256000),
    band(">256K", "4", "0.8", "24", "5")],
    note="中国内地实时推理，按整次输入长度分档。隐式缓存读按 20%，显式读按 10%，显式写入按 125%。")
add("aliyun", "qwen3.6-plus", [
    band("≤256K", "2", "0.4", "12", "2.5", upto=256000),
    band(">256K", "8", "1.6", "48", "10")],
    note="中国内地实时推理，按整次输入长度分档。隐式缓存读按 20%，显式读按 10%，显式写入按 125%。")
for model, inp, read, out, write, long_write in (
    ("claude-sonnet-4-6", "3", "0.30", "15", "3.75", "6"),
    ("claude-haiku-4-5 claude-haiku-4-5-20251001", "1", "0.1", "5", "1.25", "2"),
    ("claude-opus-4-8 claude-opus-4-7 claude-opus-4-6", "5", "0.5", "25", "6.25", "10"),
):
    add("anthropic", model, [band("标准", inp, read, out, write, long_write, usd=True)],
        usd=True, note="标准推理。短时写入 5 分钟，长时写入 1 小时。")
add("openai", "gpt-5.4-mini gpt-5.4-mini-2026-03-17", [
    band("标准", "0.75", "0.075", "4.50", usd=True)], usd=True,
    source="https://developers.openai.com/api/docs/models/gpt-5.4-mini")
for model, small, large in (
    ("gpt-6.3-astra", ("8", "0.4", "40", "10", "20"), ("16", "0.8", "60", "20", "40")),
    ("gpt-6.2-sol", ("2", "0.1", "10", "2.5", "5"), ("4", "0.2", "15", "5", "10")),
    ("gpt-6.1-terra", ("1", "0.05", "5", "1.25", "2.5"), ("2", "0.1", "7.5", "2.5", "5")),
    ("gpt-6-luna", ("0.1", "0.01", "0.5", "0.125", "0.25"), ("0.2", "0.02", "0.75", "0.25", "0.5")),
):
    add("openai", model, [band("≤272,000", *small, usd=True, upto=272000),
                          band(">272,000", *large, usd=True)], usd=True,
        note="Standard 按整次输入长度选档。短时写入 30 分钟，长时写入 12 小时。")
add("gemini", "gemini-3.5-flash-lite", [band("标准", "0.3", "0.03", "2.5", usd=True)],
    usd=True, note="标准付费文本推理，输出含思考，不含单独的缓存存储。")


def preset(provider, model):
    return BOOK.get((provider, model.lower()))


def card(entry):
    custom = parsed(entry["custom_price"]) if entry.get("custom_price") else None
    if custom:
        return dict(source=None, as_of=None, usd=None, clock=False, note="管理员自定义人民币固定价格",
                    rates=[dict(label="自定义", upto=None, **custom)])
    return preset(entry["provider"], entry["id"])


def freeze(book, t, *, explicit=False):
    # Persist all length tiers until actual input is known. Lock the time
    # window and the currency conversion at admission, even across midnight.
    rates = [book["rates"][int(is_peak(t))]] if book["clock"] else book["rates"]
    period = rates[0]["label"] if book["clock"] else "不分时"
    if explicit and book["source"] == SOURCES["aliyun"]:
        rates = [dict(r, read=plain(Decimal(r["input"]) / 10)) for r in rates]
    return dict(as_of=book["as_of"], usd=book["usd"], rates=rates, period=period)


def select(snapshot, incoming):
    return next(r for r in snapshot["rates"] if not r["upto"] or incoming <= r["upto"])


def charge(rate, usage: Usage):
    fresh = usage.input - usage.read - usage.write - usage.long_write
    require(min(fresh, *usage) >= 0, "模型用量明细无效", 502)
    cost = sum(Decimal(rate[k]) * n for k, n in zip(
        ("input", "output", "read", "write", "long_write"), (fresh, *usage[1:])))
    # One upward rounding for the entire call, never one rounding per field.
    return int((cost * 1000).to_integral_value(rounding=ROUND_CEILING))


def max_input(rate):
    # A cache miss or a billable cache write can cost more than a hit.
    return max(Decimal(rate[k]) for k in ("input", "read", "write", "long_write"))


def provision(rate, incoming, outgoing):
    return int(((max_input(rate) * incoming + Decimal(rate["output"]) * outgoing) * 1000)
               .to_integral_value(rounding=ROUND_CEILING))


def output_capacity(rate, incoming, remaining):
    if remaining <= 0:
        return 0
    return max(0, int((Decimal(remaining) / 1000 - incoming * max_input(rate)) // Decimal(rate["output"])))
