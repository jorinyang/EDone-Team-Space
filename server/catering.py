"""Read-only store, brand and procurement calculations. No external actions."""
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from statistics import median
from typing import Annotated

from pydantic import Field

from .core import Model, require, tool

Item = Annotated[str, Field(min_length=1, max_length=80)]
Quantity = Annotated[float, Field(ge=0, le=1_000_000_000)]
Positive = Annotated[float, Field(ge=0.000001, le=1_000_000_000)]


def amount(value):
    number = Decimal(str(value))
    require(number == number.quantize(Decimal("0.000001")), "数值最多支持六位小数", 422)
    return number


def rounded(value):
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


class Stock(Model):
    sku: Item
    unit: Item
    usable: Quantity
    incoming: Quantity
    safety: Quantity
    demand: Quantity
    pack: Positive
    capacity: Quantity | None = None


@tool("catering.order", "按同一周期、同一单位的可用库存、有效在途、安全库存、预测消耗、每件规格计算建议订货件数。先确认库存，再确认预测，最后人工确认件数。", loop=True)
def order(c, items: Annotated[list[Stock], Field(min_length=1, max_length=300)],
          stock_checked: bool = False, forecast_checked: bool = False):
    require(len({r.sku for r in items}) == len(items), "请按商品编码汇总，勿重复订货", 422)
    require(stock_checked or not forecast_checked, "请先复核库存与在途", 422)
    if not stock_checked or not forecast_checked:
        return dict(next="forecast" if stock_checked else "stock", items=[], submitted=False,
                    notice="请核对预测覆盖周期和需求" if stock_checked else "请先确认盘点库存、单位与可用在途")
    result = []
    for row in items:
        available = amount(row.usable) + amount(row.incoming)
        net = max(Decimal(0), amount(row.demand) + amount(row.safety) - available)
        pack = amount(row.pack)
        count = int((net / pack).to_integral_value(rounding=ROUND_CEILING))
        quantity = pack * count
        over = row.capacity is not None and available + quantity > amount(row.capacity)
        result.append(dict(sku=row.sku, unit=row.unit, net=float(net), packs=count, quantity=float(quantity),
                           excess=float(quantity - net), capacity_alert=over))
    return dict(items=result, next="capacity" if any(x["capacity_alert"] for x in result) else "confirm_quantity",
                submitted=False, notice="请核对到货时间、库容、保质期与建议件数。仅为草稿，未向供应商下单。")


@tool("catering.quote", "同款同规格同税费口径的报价比较。history 传最近三次成交单价，单位与新报价一致。返回中位数、差异率和复核建议。", loop=True)
def quote(c, sku: Item, unit: Item, price: Positive,
          history: Annotated[list[Positive], Field(max_length=3)]):
    actual = amount(price)
    if len(history) < 3:
        return dict(sku=sku, unit=unit, baseline=None, change_pct=None, status="人工核价",
                    note="无历史价" if not history else "同口径历史成交不足三次")
    baseline = median(amount(n) for n in history)
    change = (actual - baseline) * 100 / baseline
    if change > 15 or change <= -20:
        status, note = "退回复核", "检查异常涨幅、单位差异或报价漏项"
    elif change > 5:
        status, note = "需确认", "向采购负责人核对涨价依据"
    else:
        status, note = "正常", "按同口径记录本次比价"
    return dict(sku=sku, unit=unit, price=price, baseline=float(baseline), change_pct=rounded(change),
                status=status, note=note)


@tool("catering.cost", "核对报价行总额与成本。quantity、price 为数量和单价，其余金额均为整行金额。差异超过 0.5% 提醒复核。", loop=True)
def cost(c, sku: Item, quantity: Positive, price: Positive, total: Positive, material: Quantity,
         processing: Quantity, freight: Quantity, taxes_other: Quantity):
    quoted = amount(price) * amount(quantity)
    stated = amount(total)
    base = sum(amount(v) for v in (material, processing, freight, taxes_other))
    gross = stated - base
    ratio = gross * 100 / stated
    delta = (quoted - stated) * 100 / stated
    mismatch = abs(delta) > Decimal("0.5")
    level = "偏低" if ratio < 15 else "偏高" if ratio > 35 else "参考区间内"
    return dict(sku=sku, quoted=rounded(quoted), total=total, delta_pct=rounded(delta),
                cost=rounded(base), gross=rounded(gross), gross_pct=rounded(ratio),
                status="总价不符，待核" if mismatch else level,
                notice="仅为成本拆解和区间提示。需核对税费与其他成本，交由采购负责人判断。")


class Dish(Model):
    name: Item
    quantity: Annotated[int, Field(ge=0, le=1000000)]
    received: Quantity
    food: Quantity
    packing: Quantity
    extra: Quantity


@tool("catering.menu", "核算堂食、外卖或套餐贡献。各项使用单份实收、食材、包装、尚未扣除的其他变动成本与实际销量，不能重复扣费。", loop=True)
def menu(c, dishes: Annotated[list[Dish], Field(min_length=1, max_length=200)]):
    output = []
    revenue = contribution = Decimal(0)
    for dish in dishes:
        received = amount(dish.received)
        unit = received - amount(dish.food) - amount(dish.packing) - amount(dish.extra)
        contribution += unit * dish.quantity
        revenue += received * dish.quantity
        output.append(dict(name=dish.name, unit=rounded(unit), total=rounded(unit * dish.quantity),
                           margin_pct=rounded(unit * 100 / received) if received else None, loss=unit < 0))
    return dict(items=output, revenue=rounded(revenue), contribution=rounded(contribution),
                margin_pct=rounded(contribution * 100 / revenue) if revenue else None,
                notice="贡献为实收扣除本次列出的变动成本，未扣固定成本。")


class Post(Model):
    role: Item
    required: Annotated[int, Field(ge=1, le=500)]
    assigned: Annotated[list[Item], Field(max_length=500)]


@tool("catering.roster", "检查同一班次的岗位缺口与重复占用。assigned 填已核验技能与可用时间的员工代号，同一人不能重复计入。", loop=True)
def roster(c, shift: Item, posts: Annotated[list[Post], Field(min_length=1, max_length=50)]):
    require(len({p.role for p in posts}) == len(posts), "同班次同岗位请合并", 422)
    occupied = set()
    result = []
    for post in posts:
        for worker in post.assigned:
            require(worker not in occupied, "同一班次出现重复人员，请先调整", 422)
            occupied.add(worker)
        delta = post.required - len(post.assigned)
        result.append(dict(role=post.role, required=post.required, staffed=len(post.assigned),
                           gap=max(0, delta), surplus=max(0, -delta)))
    return dict(shift=shift, people=len(occupied), items=result, gap=sum(p["gap"] for p in result))


Count = Annotated[int, Field(ge=0, le=1_000_000_000)]


@tool("catering.campaign", "按同一批次的团购订单、退款单、核销单、单笔实收与变动成本、推广费用，核对品牌活动核销率与实际贡献。", loop=True)
def campaign(c, channel: Item, orders: Count, refunded: Count, redeemed: Count,
             net_received: Quantity, unit_cost: Quantity, promotion: Quantity):
    require(redeemed + refunded <= orders, "核销和退款必须互斥且总数不超过下单量", 422)
    valid = orders - refunded
    total = (amount(net_received) - amount(unit_cost)) * redeemed - amount(promotion)
    return dict(channel=channel, valid=valid, pending=valid - redeemed,
                redeemed_pct=rounded(Decimal(redeemed) * 100 / valid) if valid else None,
                contribution=rounded(total), notice="核销率以剔除退款后的订单为分母。只计已核销贡献，不推断未来收益。")
