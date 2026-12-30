"""Compare live MRP bids for the exact certified devices in the current cages."""

from datetime import date, timedelta
from .joint_catalog import require, uid


def integer(value, minimum=0):
    require(type(value) is int and minimum <= value <= 2**53 - 1)
    return value


def optimize(demand, book, priority, order):
    """Linear delivered unit prices, one capacity per supplier and requirement."""
    require(priority in ("cost", "speed"))
    start = date.fromisoformat(order)
    need = date.fromisoformat(demand["need"])
    require(date.fromisoformat(book["today"]) <= start and book["need"] == demand["need"])
    require(len(book["rows"]) == len(demand["lines"]))
    picks = []
    rows = []
    seen = set()
    for part, row in zip(demand["lines"], book["rows"]):
        require(row["part"] == part)
        gap = integer(row["gap"])
        require(gap <= part["quantity"])
        alternatives = []
        suppliers = set()
        for bid in row["bids"]:
            key = uid(bid["quoteId"])
            supplier = uid(bid["supplierId"])
            require(key not in seen and supplier not in suppliers)
            seen.add(key)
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
            rank = (price, days) if priority == "cost" else (days, price)
            alternatives.append(
                (
                    bool(reason),
                    rank,
                    -capacity,
                    key,
                    dict(bid, arrival=arrival.isoformat(), reason=reason, units=0),
                )
            )
        offers = [x[-1] for x in sorted(alternatives)]
        remaining = gap
        for offer in offers:
            if offer["reason"] or not remaining:
                break
            offer["units"] = min(remaining, offer["capacity"])
            remaining -= offer["units"]
        # Leave incomplete lines open for more responses. Do not seal partial quantities.
        if not remaining:
            picks.extend(
                dict(quoteId=x["quoteId"], version=x["version"], units=x["units"])
                for x in offers
                if x["units"]
            )
        rows.append(
            dict(
                offers=offers,
                missing=remaining,
                cents=integer(sum(x["units"] * x["cents"] for x in offers)),
            )
        )
    return dict(
        rows=rows,
        picks=picks,
        cents=integer(sum(r["cents"] for r in rows if not r["missing"])),
        units=sum(p["units"] for p in picks),
        missing=sum(r["missing"] for r in rows),
    )
