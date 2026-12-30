"""Delivered USD offers for headed bars and couplers. Never reserve stock or place orders."""

from datetime import date, timedelta
import re
from . import joint_catalog as catalog

COLUMNS = (
    *catalog.HEADERS["catalog"],
    "proveedor",
    "oferta",
    "precioUSD",
    "disponibles",
    "plazoDias",
    "desde",
    "hasta",
)
SHELVES = ("personal", "work", "received", "company")


def quote(record):
    """No rounding of supplier prices or implicit conversions of units/currency."""
    catalog.require(set(record) == set(COLUMNS))
    p = catalog.row({k: record[k] for k in catalog.HEADERS["catalog"]}, "catalog")
    price = catalog.label(record["precioUSD"]).replace(",", ".")
    catalog.require(re.fullmatch(r"[0-9]{1,7}(?:\.[0-9]{1,2})?", price))
    whole, _, frac = price.partition(".")
    cents = int(whole) * 100 + int(frac.ljust(2, "0"))

    def integer(k, limit):
        raw = catalog.label(record[k])
        catalog.require(re.fullmatch(r"[0-9]{1,8}", raw) and int(raw) <= limit)
        return int(raw)

    start = date.fromisoformat(catalog.label(record["desde"]))
    end = date.fromisoformat(catalog.label(record["hasta"]))
    catalog.require(cents > 0 and start <= end)
    return dict(
        p,
        vendor=catalog.label(record["proveedor"]),
        offer=catalog.label(record["oferta"]),
        cents=cents,
        available=integer("disponibles", 99999999),
        days=integer("plazoDias", 3650),
        start=start.isoformat(),
        end=end.isoformat(),
    )


def merge(library):
    """Technical identity includes lot and grade. A supplier may quote the same stock only once."""
    products = {catalog.identity(p): p for p in library["catalog"]}
    stock = set()
    for q in library["market"]:
        key = catalog.identity(q)
        seller = " ".join(q["vendor"].casefold().split())
        catalog.require((seller, key) not in stock)
        stock.add((seller, key))
        spec = {k: q[k] for k in catalog.HEADERS["catalog"]}
        if key in products:
            catalog.require(all(products[key][k] == v for k, v in spec.items()))
        else:
            products[key] = dict(spec, source=q["source"])
            library["catalog"].append(products[key])
    catalog.require(len(library["catalog"]) <= 200)


def terms(raw, today):
    catalog.require(isinstance(raw, dict) and raw["priority"] in ("cost", "speed"))
    order = date.fromisoformat(raw["order"])
    need = date.fromisoformat(raw["need"])
    catalog.require(today <= order <= need)
    return dict(priority=raw["priority"], order=order.isoformat(), need=need.isoformat())


def allocate(library, option, quantity):
    """Cheapest (or earliest) feasible units within one SKU/lot. Prices include freight per unit."""
    terms = library["terms"]
    order = date.fromisoformat(terms["order"])
    product = option["product"]
    fast = terms["priority"] == "speed"
    rows = []
    for offer in library["market"]:
        if catalog.identity(offer) != catalog.identity(product):
            continue
        eta = (order + timedelta(days=offer["days"])).isoformat()
        reason = ""
        if not offer["start"] <= terms["order"] <= offer["end"]:
            reason = "Oferta sin vigencia al pedir"
        elif eta > terms["need"]:
            reason = "Llegaría tarde"
        elif not offer["available"]:
            reason = "Sin existencias"
        rows.append(
            dict(
                vendor=offer["vendor"],
                offer=offer["offer"],
                available=offer["available"],
                cents=offer["cents"],
                days=offer["days"],
                arrival=eta,
                reason=reason,
                units=0,
                source=offer["source"],
            )
        )

    def priority(row):
        price = row["cents"]
        days = row["days"]
        return (days, price) if fast else (price, days)

    rows.sort(key=lambda r: (priority(r), -r["available"], r["vendor"], r["offer"]))
    remaining = quantity
    for row in rows:
        if not row["reason"]:
            row["units"] = min(remaining, row["available"])
            remaining -= row["units"]
    total = sum(r["cents"] * r["units"] for r in rows)
    unit_days = sum(r["days"] * r["units"] for r in rows)
    available = sum(r["available"] for r in rows if not r["reason"])
    catalog.require(total <= 2**53 - 1)
    return dict(
        id=option["id"],
        item=product["referencia"],
        lot=product["lote"],
        manufacturer=product["fabricante"],
        role=product["tipo"],
        bar=product["barraMM"],
        quantity=quantity,
        available=available,
        shortage=remaining,
        cents=total,
        unitDays=unit_days,
        arrival=max((r["arrival"] for r in rows if r["units"]), default=None),
        offers=rows,
    )


def score(line, terms):
    cost, days = line["cents"], line["unitDays"]
    pair = (days, cost) if terms["priority"] == "speed" else (cost, days)
    return (*pair, -line["available"])


def summary(terms, lines):
    cents = sum(line["cents"] for line in lines)
    catalog.require(cents <= 2**53 - 1 and lines and all(not line["shortage"] for line in lines))
    return dict(
        terms=terms,
        cents=cents,
        arrival=max(line["arrival"] for line in lines),
        quantity=sum(line["quantity"] for line in lines),
        lines=lines,
    )


def requirements(review):
    """Reconcile the saved bill with the current design, without exporting bids or reports."""
    if not review or review.get("stale") or not review.get("supply"):
        return None
    supply = review["supply"]
    lines = {}
    for group in review["groups"]:
        option = catalog.selected(group)
        if not option or group["state"] != "OK":
            return None
        p = option["product"]
        code = option["id"]
        if code not in lines:
            lines[code] = dict(
                role=p["tipo"],
                bar=p["barraMM"],
                manufacturer=p["fabricante"],
                item=p["referencia"],
                lot=p["lote"],
                grade=p["grado"],
                outer=p["exteriorMM"],
                length=p["largoMM"],
                quantity=0,
            )
        lines[code]["quantity"] += group["count"]
    if not lines or len(lines) != len(supply["lines"]):
        return None
    if {row["id"]: row["quantity"] for row in supply["lines"]} != {
        k: v["quantity"] for k, v in lines.items()
    }:
        return None
    return dict(need=supply["terms"]["need"], lines=[lines[k] for k in sorted(lines)])
