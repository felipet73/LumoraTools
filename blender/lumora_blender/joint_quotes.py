"""Delivered costs for live MRP bids. Keep integer arithmetic in sync with SRM."""

from datetime import date, timedelta
from .joint_catalog import require, uid


def integer(value, minimum=0):
    require(type(value) is int and minimum <= value <= 2**53 - 1)
    return value


def rate(bp):
    require(integer(bp) <= 10000)
    return bp


def amounts(bid, units):
    """The highest reached tier applies to the whole line, before VAT."""
    gross = bid["cents"] * units
    bp = 0
    for tier in bid["tiers"]:
        if tier["from"] > units:
            break
        bp = tier["bp"]
    discount = (gross * bp + 5000) // 10000
    tax = ((gross - discount) * bid["taxBp"] + 5000) // 10000
    return gross, discount, tax, bp


def key(bid):
    return bid["supplierId"], bid["days"]


def quantities(bid, left, tail, future, net, limit):
    low = max(left - tail, bid["minimum"])
    high = min(left, bid["capacity"])
    if low > high:
        return (), False
    if high - low <= limit:
        return range(high, low - 1, -1), False
    # Bounded search for very large lots. Include tier boundaries and residual
    # quantities that let a later supplier reach its minimum or a price break.
    points = {low, high}
    for start, bp in [(1, 0)] + [(t["from"], t["bp"]) for t in bid["tiers"]]:
        points.update((start, start - 1))
        if bp < 10000:
            divisor = bid["cents"] * (10000 - bp)
            needed = (bid["orderMin"] - net) * 10000
            if needed > 0:
                threshold = (needed + divisor - 1) // divisor
                points.update((threshold - 1, threshold, threshold + 1))
    for other in future:
        points.update((left - other["minimum"], left - other["capacity"]))
        points.update(left - t["from"] for t in other["tiers"])
    candidates = sorted((n for n in points if low <= n <= high), reverse=True)
    if len(candidates) > limit:
        candidates = candidates[: limit // 2] + candidates[-(limit - limit // 2) :]
    return candidates, True


def solve(lines, priority):
    """DP over whole units and outstanding supplier deliveries.

    A state only remembers the largest freight, binding minimum and net value
    up to the largest possible threshold for deliveries still shared by rows.
    A skipped SKU never contributes to another SKU's freight or minimum.
    """
    last, threshold = {}, {}
    edges = sum(len(bids) for _, bids in lines)
    for i, (_, bids) in enumerate(lines):
        for b in bids:
            k = key(b)
            last[k] = i
            threshold[k] = max(threshold.get(k, 0), b["orderMin"])
    bounded = False
    width = max(12, min(3000, 120000 // max(1, edges)))

    def keep(table, state, value):
        if state not in table or value[:3] < table[state][:3]:
            table[state] = value

    def trim(table):
        nonlocal bounded
        if len(table) <= width:
            return table
        bounded = True
        return dict(sorted(table.items(), key=lambda x: x[1][:3])[:width])

    # Order by uncovered quantity, then total cost and unit-days (or vice versa).
    plans = {(): (0, 0, 0, ())}
    for i, (gap, bids) in enumerate(lines):
        active = {(gap, groups): v for groups, v in plans.items()}
        tail = sum(b["capacity"] for b in bids)
        for j, b in enumerate(bids):
            tail -= b["capacity"]
            k = key(b)
            nxt = {}
            limit = min(width, max(6, 500000 // (edges * max(1, len(active)))))
            for (left, groups), v in active.items():
                if left <= tail:
                    keep(nxt, (left, groups), v)
                if not left:
                    continue
                deliveries = dict(groups)
                fee, minimum, net = deliveries.get(k, (0, 0, 0))
                choices, limited = quantities(b, left, tail, bids[j + 1 :], net, limit)
                bounded |= limited
                for units in choices:
                    gross, discount, tax, _ = amounts(b, units)
                    after = net + gross - discount
                    required = max(minimum, b["orderMin"])
                    charge = max(fee, b["freight"])
                    if last[k] == i and after < required:
                        continue
                    cost = gross - discount + tax + charge - fee
                    days = units * b["days"]
                    a, z = (cost, days) if priority == "cost" else (days, cost)
                    state = groups
                    if last[k] > i and (threshold[k] or charge):
                        deliveries[k] = (charge, required, min(threshold[k], after))
                        state = tuple(sorted(deliveries.items()))
                    elif k in deliveries:
                        # This supplier has only one offer per SKU.
                        state = tuple(x for x in groups if x[0] != k)
                    keep(
                        nxt,
                        (left - units, state),
                        (v[0], v[1] + a, v[2] + z, v[3] + ((b["quoteId"], units),)),
                    )
            active = trim(nxt)
        # Settle any prior shared deliveries even if this SKU is not ordered.
        finished = {}
        for groups, v in plans.items():
            keep(active, (0, groups), (v[0] + gap, *v[1:]))
        for (left, groups), v in active.items():
            if left or any(last[k] == i and net < minimum for k, (_, minimum, net) in groups):
                continue
            keep(finished, tuple(x for x in groups if last[x[0]] > i), v)
        plans = trim(finished)
    return dict(plans.get((), (0, 0, 0, ()))[3]), bounded


def optimize(demand, book, priority, order):
    require(priority in ("cost", "speed") and book.get("pricing") == 2)
    start = date.fromisoformat(order)
    need = date.fromisoformat(demand["need"])
    require(date.fromisoformat(book["today"]) <= start and book["need"] == demand["need"])
    require(len(book["rows"]) == len(demand["lines"]) <= 80)
    lines, rows, seen = [], [], set()
    for part, row in zip(demand["lines"], book["rows"]):
        require(row["part"] == part)
        gap = integer(row["gap"])
        require(gap <= part["quantity"] <= 99999999 and len(row["bids"]) <= 30)
        alternatives = []
        suppliers = set()
        for bid in row["bids"]:
            code = uid(bid["quoteId"])
            supplier = uid(bid["supplierId"])
            require(code not in seen and supplier not in suppliers)
            seen.add(code)
            suppliers.add(supplier)
            days = integer(bid["days"])
            price = integer(bid["cents"], 1)
            capacity = integer(bid["capacity"], 1)
            integer(bid["version"], 1)
            arrival = start + timedelta(days=days)
            reason = None
            if start > date.fromisoformat(bid["until"]):
                reason = "expired"
            elif arrival > need:
                reason = "late"
            if "taxBp" not in bid:
                reason = "unknown"
            else:
                rate(bid["taxBp"])
                integer(bid["freight"])
                integer(bid["orderMin"])
                prev, percent = 0, 0
                require(len(bid["tiers"]) <= 10)
                for t in bid["tiers"]:
                    require(prev < integer(t["from"], 1) <= capacity and percent < rate(t["bp"]))
                    prev, percent = t["from"], t["bp"]
                if not reason and integer(bid["minimum"], 1) > min(gap, capacity):
                    reason = "minimum"
            solo = None
            if not reason and capacity >= gap:
                base, off, vat, _ = amounts(bid, gap)
                if base - off >= bid["orderMin"]:
                    solo = integer(base - off + vat + bid["freight"])
            rank = (price, days) if priority == "cost" else (days, price)
            alternatives.append(
                (
                    bool(reason),
                    rank,
                    -capacity,
                    code,
                    dict(bid, arrival=arrival.isoformat(), reason=reason, units=0, solo=solo),
                )
            )
        offers = [x[-1] for x in sorted(alternatives)]
        eligible = [x for x in offers if not x["reason"]]
        lines.append((gap, eligible))
        rows.append(dict(offers=offers, missing=gap, cents=0))
    allocation, bounded = solve(lines, priority)
    freight = {}
    picks = []
    totals = dict(base=0, discount=0, vat=0, shipping=0)
    for i, row in enumerate(rows):
        for x in row["offers"]:
            n = allocation.get(x["quoteId"], 0)
            if not n:
                continue
            picks.append(dict(quoteId=x["quoteId"], version=x["version"], units=n))
            base, off, vat, bp = amounts(x, n)
            x.update(units=n, base=base, discount=off, vat=vat, discountBp=bp, shipping=0)
            k = key(x)
            if k not in freight or freight[k]["freight"] < x["freight"]:
                freight[k] = x
            row["missing"] -= n
    for x in freight.values():
        x["shipping"] = x["freight"]
    for row in rows:
        for x in row["offers"]:
            if x["units"]:
                for name in totals:
                    totals[name] = integer(totals[name] + x[name])
                x["total"] = x["base"] - x["discount"] + x["vat"] + x["shipping"]
                row["cents"] += x["total"]
    return dict(
        rows=rows,
        picks=picks,
        cents=integer(sum(r["cents"] for r in rows)),
        units=sum(p["units"] for p in picks),
        missing=sum(r["missing"] for r in rows),
        bounded=bounded,
        **totals
    )
