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
    return bid["supplierId"], bid["arrival"]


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
    for other in future[:30]:
        points.update((left - other["minimum"], left - other["capacity"]))
        points.update(left - t["from"] for t in other["tiers"])
    candidates = sorted((n for n in points if low <= n <= high), reverse=True)
    if len(candidates) > limit:
        candidates = candidates[: limit // 2] + candidates[-(limit - limit // 2) :]
    return candidates, True


def storage_calendar(lines, book):
    """Only arrival, issue and capacity-change dates can change occupancy."""
    depot = book.get("storage")
    if not depot:
        return [{} for _ in lines], 0
    daily = integer(depot["daily"] if depot["daily"] is not None else 0)
    limits = depot["limits"]
    require(limits and limits[0]["date"] == book["today"])
    dates = {p["date"] for p in limits}
    require(len(dates) == len(limits))
    capacity = {p["date"]: None if p["free"] is None else integer(p["free"]) for p in limits}
    for (gap, bids), row in zip(lines, book["rows"]):
        require(not gap or row.get("windows"))
        dates.update(w["date"] for w in row.get("windows", []))
        dates.update(b["arrival"] for b in bids)
    days = sorted(dates)
    result = []
    for (_, bids), row in zip(lines, book["rows"]):
        needed = row.get("windows", [])
        cursor = through = 0
        intervals = []
        free = None
        for day, next_day in zip(days, days[1:]):
            free = capacity.get(day, free)
            while cursor < len(needed) and needed[cursor]["date"] <= day:
                through += needed[cursor]["units"]
                cursor += 1
            intervals.append(
                (day, through, free, (date.fromisoformat(next_day) - date.fromisoformat(day)).days)
            )
        spans = {}
        for b in bids:
            arrival = b["arrival"]
            if arrival not in spans:
                spans[arrival] = [x for x in intervals if x[0] >= arrival and x[1] < b["ceiling"]]
        result.append(spans)
    return result, daily


def store_units(spans, covered, units, occupied, daily):
    # FIFO. Units used on arrival go straight to the site. Charge one line
    # once, rounding ten-thousandths of currency to cents after summation.
    days = 0
    updated = dict(occupied)
    for day, through, free, length in spans:
        held = units - max(0, through - covered)
        if held <= 0:
            break
        days += held * length
        if free is not None:
            updated[day] = updated.get(day, 0) + held
    return tuple(sorted(updated.items())), days, (days * daily + 50) // 100


def solve(lines, priority, book):
    """DP over whole units and outstanding supplier deliveries.

    A state only remembers the largest freight, binding minimum and net value
    up to the largest possible threshold for deliveries still shared by rows.
    A skipped SKU never contributes to another SKU's freight or minimum.
    """
    spans, daily = storage_calendar(lines, book)
    constrained_space = False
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
    plans = {((), ()): (0, 0, 0, ())}
    for i, (gap, bids) in enumerate(lines):
        active = {(gap, groups, (), stock): v for (groups, stock), v in plans.items()}
        tail = sum(b["capacity"] for b in bids)
        for j, b in enumerate(bids):
            tail -= b["capacity"]
            k = key(b)
            nxt = {}
            limit = min(width, max(6, 500000 // (edges * max(1, len(active)))))
            for (left, groups, usage, stock), v in active.items():
                covered = gap - left
                if covered < b.get("before", 0):
                    continue
                required_now = b.get("through", 0) - covered
                if left <= tail and required_now <= 0:
                    keep(nxt, (left, groups, usage, stock), v)
                if not left:
                    continue
                deliveries = dict(groups)
                fee, minimum, net = deliveries.get(k, (0, 0, 0))
                used = dict(usage)
                q = b["quoteId"]
                cap = min(b["capacity"] - used.get(q, 0), b.get("ceiling", gap) - covered)
                periods = spans[i].get(b["arrival"], ())
                occupied = dict(stock)
                for day, through, free, _ in periods:
                    if free is not None:
                        room = free - occupied.get(day, 0) + max(0, through - covered)
                        if room < cap:
                            constrained_space = True
                            cap = room
                constrained = dict(b, capacity=cap, minimum=max(required_now, b["minimum"]))
                choices, limited = quantities(constrained, left, tail, bids[j + 1 : j + 31], net, limit)
                bounded |= limited
                for units in choices:
                    gross, discount, tax, _ = amounts(b, units)
                    after = net + gross - discount
                    required = max(minimum, b["orderMin"])
                    charge = max(fee, b["freight"])
                    if last[k] == i and after < required:
                        continue
                    stored, unit_days, holding = store_units(periods, covered, units, stock, daily)
                    cost = gross - discount + tax + charge - fee + holding
                    days = (
                        unit_days
                        if book.get("storage") and priority == "cost"
                        else units * b.get("elapsed", b["days"])
                    )
                    a, z = (cost, days) if priority == "cost" else (days, cost)
                    state = groups
                    if last[k] > i and (threshold[k] or charge):
                        deliveries[k] = (charge, required, min(threshold[k], after))
                        state = tuple(sorted(deliveries.items()))
                    elif k in deliveries:
                        # This supplier has only one offer per SKU.
                        state = tuple(x for x in groups if x[0] != k)
                    ledger = usage
                    if b.get("slot") and b["capacity"] < gap:
                        ledger = tuple(sorted({**used, q: used.get(q, 0) + units}.items()))
                    keep(
                        nxt,
                        (left - units, state, ledger, stored),
                        (v[0], v[1] + a, v[2] + z, v[3] + ((b.get("slot", q), units, unit_days, holding),)),
                    )
            active = trim(nxt)
        # Settle any prior shared deliveries even if this SKU is not ordered.
        finished = {}
        for (groups, stock), v in plans.items():
            keep(active, (0, groups, (), stock), (v[0] + gap, *v[1:]))
        for (left, groups, _, stock), v in active.items():
            if left or any(last[k] == i and net < minimum for k, (_, minimum, net) in groups):
                continue
            keep(finished, (tuple(x for x in groups if last[x[0]] > i), stock), v)
        plans = trim(finished)
    chosen = min(plans.values(), key=lambda v: v[:3], default=(0, 0, 0, ()))[3]
    return {q: n for q, n, _, _ in chosen}, bounded, {q: (d, c) for q, _, d, c in chosen}, constrained_space


def scheduled(lines, book, start, advance):
    """FIFO feasibility bounds at every possible delivery date, shared across SKUs."""
    dates = {w["date"] for row in book["rows"] for w in row.get("windows", [])}
    # Include a truck already arriving for another line, even on a non-demand date.
    fixed = {}
    for (_, bids), row in zip(lines, book["rows"]):
        for b in bids:
            if not b.get("staged") or not row.get("windows"):
                fixed.setdefault(b["supplierId"], set()).add(b["arrival"])
    result = []
    for (gap, bids), row in zip(lines, book["rows"]):
        windows = row.get("windows")
        if not windows:
            result.append((gap, bids))
            continue
        require(sum(integer(w["units"], 1) for w in windows) == gap)
        require(all(book["today"] <= w["date"] <= book["need"] for w in windows))
        require(all(a["date"] < b["date"] for a, b in zip(windows, windows[1:])))
        slots = []
        potential = dates.union(*(fixed.get(b["supplierId"], ()) for b in bids))
        lo = hi = before = ceiling = 0
        for day in sorted(potential):
            arrival = date.fromisoformat(day)
            bound = (arrival + timedelta(days=advance)).isoformat()
            while lo < len(windows) and windows[lo]["date"] < day:
                before += windows[lo]["units"]
                lo += 1
            while hi < len(windows) and windows[hi]["date"] <= bound:
                ceiling += windows[hi]["units"]
                hi += 1
            if before == ceiling:
                continue
            for b in bids:
                if b["arrival"] > day or (not b.get("staged") and b["arrival"] != day):
                    continue
                slots.append(
                    dict(
                        b,
                        arrival=day,
                        elapsed=(arrival - start).days,
                        slot=b["quoteId"] + "@" + day,
                        before=before,
                        ceiling=ceiling,
                        solo=None,
                    )
                )
        for j, b in enumerate(slots):
            b["through"] = slots[j + 1]["before"] if j + 1 < len(slots) else gap
        result.append((gap, slots))
    return result


def optimize(demand, book, priority, order):
    require(priority in ("cost", "speed") and book.get("pricing") in (2, 3, 4))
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
    advance = integer(book.get("advance", 0))
    require(advance <= 90)
    timed = scheduled(lines, book, start, advance)
    allocation, bounded, costs, space_limited = solve(timed, priority, book)
    freight = {}
    picks = []
    totals = dict(base=0, discount=0, vat=0, shipping=0, unitDays=0, storageCents=0)
    for i, row in enumerate(rows):
        if book["rows"][i].get("windows"):
            selected = [x for x in timed[i][1] if x["slot"] in allocation]
            ids = {x["quoteId"] for x in selected}
            candidates = {x["quoteId"] for x in timed[i][1]}
            row["offers"] = selected + [
                dict(
                    x,
                    solo=None,
                    reason=x["reason"] or ("window" if x["quoteId"] not in candidates else None),
                )
                for x in row["offers"]
                if x["quoteId"] not in ids
            ]
        for x in row["offers"]:
            n = allocation.get(x.get("slot", x["quoteId"]), 0)
            if not n:
                continue
            picks.append(dict(quoteId=x["quoteId"], version=x["version"], units=n))
            if "slot" in x:
                picks[-1]["arrival"] = x["arrival"]
            base, off, vat, bp = amounts(x, n)
            x["unitDays"], x["storageCents"] = costs[x.get("slot", x["quoteId"])]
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
                x["total"] = x["base"] - x["discount"] + x["vat"] + x["shipping"] + x["storageCents"]
                row["cents"] += x["total"]
    baseline = None
    # Savings are meaningful only for identical, fully covered demand.
    if (
        advance
        and picks
        and not any(r["missing"] for r in rows)
        and any(r.get("windows") for r in book["rows"])
    ):
        exact = scheduled(lines, book, start, 0)
        fixed, limited, fixed_costs, _ = solve(exact, priority, book)
        if sum(fixed.values()) == sum(p["units"] for p in picks):
            charges = {}
            goods = sum(c for _, c in fixed_costs.values())
            for _, offers in exact:
                for b in offers:
                    units = fixed.get(b.get("slot", b["quoteId"]), 0)
                    if units:
                        base, off, vat, _ = amounts(b, units)
                        goods += base - off + vat
                        charges[key(b)] = max(charges.get(key(b), 0), b["freight"])
            shipping = sum(charges.values())
            if goods + shipping <= 2**53 - 1:
                baseline = dict(
                    cents=goods + shipping, shipping=shipping, deliveries=len(charges), bounded=limited
                )
    return dict(
        baseline=baseline,
        spaceLimited=space_limited,
        purchaseCents=integer(sum(r["cents"] for r in rows) - totals["storageCents"]),
        rows=rows,
        picks=picks,
        cents=integer(sum(r["cents"] for r in rows)),
        units=sum(p["units"] for p in picks),
        missing=sum(r["missing"] for r in rows),
        bounded=bounded,
        **totals
    )
