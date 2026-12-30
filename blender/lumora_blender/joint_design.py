"""Detached commercial joint trials. AI transcriptions never become geometry instructions."""

from collections import Counter, defaultdict
from itertools import islice
from heapq import heappop, heappush
from . import joint_catalog as catalog, joint_market, steel_checks as checks, steel_joints, steel_resize

LIMIT = 12


class Unavailable(ValueError):
    """Incomplete evidence, or no feasible complete assignment within the search budget."""


def ranked(groups, rules, today, library=None, offers=None):
    """Enumerate best-first by additive cost/time across all required role/diameter groups."""
    sourcing = library is not None and "market" in library
    if sourcing and not library.get("terms"):
        raise Unavailable("Indica las fechas y la prioridad comercial.")
    if offers is None:
        offers = {}
    choices = defaultdict(list)
    for group in groups:
        choices[group["role"], group["bar"]].append(group)
    pools = []
    for key, rows in sorted(choices.items()):
        options = []
        shortages = []
        for option in rows[0]["options"]:
            p = option["product"]
            outer, length = p["exteriorMM"], p["largoMM"]
            if (
                not outer
                or not length
                or outer <= key[1]
                or (key[0] == "acoplador" and length < 2 * key[1])
            ):
                continue
            proposed = dict(rows[0], outer=outer, length=length)
            if catalog.compare(proposed, p, option["tests"], rules, today)["state"] != "OK":
                continue
            if any(row["fu"] and row["fu"] != rules["fuMPa"] for row in rows):
                continue
            if any(row.get("pin") and row["pin"] != option["id"] for row in rows):
                continue
            score = sum(
                row["count"] * (abs(row["outer"] - outer) + abs(row["length"] - length)) for row in rows
            )
            rank = (score,)
            if sourcing:
                if any(
                    t.get("validoHasta") and t["validoHasta"] < library["terms"]["need"]
                    for t in option["tests"]
                ):
                    shortages.append(p["referencia"] + " · ensayo vencido a la fecha requerida")
                    continue
                line = joint_market.allocate(library, option, sum(r["count"] for r in rows))
                offers[option["id"]] = line
                if line["shortage"]:
                    shortages.append(f"{p['referencia']} · faltan {line['shortage']} unidades en plazo")
                    continue
                rank = (*joint_market.score(line, library["terms"]), score)
            options.append((rank, option["id"], p))
        if not options:
            if shortages:
                raise Unavailable(f"{key[0]} Ø{key[1]:g} · " + ". ".join(shortages[:4]))
            raise Unavailable(
                f"Sin ficha y ensayo compatibles para {key[0]} Ø{key[1]:g}. Revisa el lote y la selección."
            )
        # References of the same dimensions lead to identical geometric trials.
        best = {}
        for item in sorted(options):
            p = item[2]
            best.setdefault((p["exteriorMM"], p["largoMM"]), item)
        pools.append((key, list(best.values())))
    if not pools:
        raise Unavailable("Primero detalla las cabezas y los acopladores en Blender.")
    start = (0,) * len(pools)

    def total(index):
        scores = [options[i][0] for (_, options), i in zip(pools, index)]
        return tuple(sum(column) for column in zip(*scores))

    seen, heap = {start}, [(total(start), start)]
    while heap:
        _, index = heappop(heap)
        yield {key: options[i][1:] for (key, options), i in zip(pools, index)}
        for k, (_, options) in enumerate(pools):
            i = index[k]
            nxt = index[:k] + (i + 1,) + index[k + 1 :]
            if i + 1 < len(options) and nxt not in seen:
                seen.add(nxt)
                heappush(heap, (total(nxt), nxt))


def distribution(report):
    result = Counter()
    for row in report["rows"]:
        if item := row.get("device"):
            result[row["host"], row.get("support"), item["role"], item["bar"]] += item["count"]
    return result


def search(model, cages, library, locked, clear):
    """Preserve the host system, bar sizes, installed anchorage counts and each stack's stock length."""
    base = model.copy()
    base.pop("jointLibrary", None)
    before = checks.audit(base, cages)
    groups = catalog.evaluate(library, before["rows"], library["chosen"], library["asOf"])
    for group in groups:
        group["pin"] = library["chosen"].get(group["group"])
    active = {n for n, c in cages.items() if c["options"].get("joint")}
    if active.intersection(locked):
        raise Unavailable("Acero vinculado o compartido. Revisa " + sorted(active.intersection(locked))[0])
    stocks = [cages[n]["options"]["stack"]["stock"] for n in active if "stack" in cages[n]["options"]]
    if not stocks:
        raise Unavailable("Faltan columnas con continuidad.")
    gap = max([clear] + [cages[n]["options"].get("joint", {}).get("clear", 0) for n in active])
    rejected = []
    offers = {}
    candidates = ranked(groups, library["rules"], library["asOf"], library, offers)
    for attempt, choice in enumerate(islice(candidates, LIMIT), 1):
        products = {key: p for key, (_, p) in choice.items()}
        assignments = {
            catalog.key(*key, p["exteriorMM"], p["largoMM"]): code for key, (code, p) in choice.items()
        }
        try:
            searcher = steel_joints.search(
                base, cages, min(stocks), False, active, locked, dict(products=products, clear=gap)
            )
            while True:
                try:
                    _, _, stage = next(searcher)
                    yield dict(attempt=attempt, stage=stage)
                except StopIteration as done:
                    _, new, stats = done.value
                    break
            saved = dict(library, chosen=assignments, revision=checks.fingerprint(base, new))
            if offers:
                saved["supply"] = joint_market.summary(
                    library["terms"], [offers[code] for code, _ in choice.values()]
                )
            updated = dict(base, jointLibrary=saved)
            report = checks.audit(updated, new)
            if reason := steel_resize.rejection(before, report, allow_equal=True):
                raise ValueError(reason)
            if distribution(before) != distribution(report):
                raise ValueError("Cambian los dispositivos de un anfitrión.")
            result = report["jointReview"]["groups"]
            if {g["group"] for g in result} != set(assignments) or any(g["state"] != "OK" for g in result):
                raise ValueError("El armado resultante no coincide con las fichas y ensayos.")
            if any(
                r["state"] != "OK" and (r.get("anchorKind") or r["item"] == "Dispositivos · jaula y losa")
                for r in report["rows"]
            ):
                raise ValueError("Persisten interferencias en los nudos.")
            stats["after"] = report["summary"]
            stats["before"] = (
                checks.audit(model, cages)["summary"] if model.get("jointLibrary") else before["summary"]
            )
            stats["unresolved"] = [
                dict(host=s["hosts"][0], reason="Revisar antes de ejecutar", checks=s["issues"])
                for s in report["continuity"]
                if s["issues"]
            ]
            for item in stats["history"]:
                item.update(
                    action="Rediseño con catálogo comercial",
                    continuity=report["continuity"],
                    pending=report["summary"]["pending"],
                    outside=report["summary"]["outside"],
                )
            stats.update(stackPlan=True, jointLibrary=saved)
            design = dict(
                changed=stats["changed"],
                attempt=attempt,
                rejected=rejected,
                gap=gap,
                previous=[dict(group=g["group"], count=g["count"]) for g in groups],
            )
            if offers:
                design["alternatives"] = [
                    v for code, v in offers.items() if code not in assignments.values()
                ]
            return updated, new, stats, report, design
        except ValueError as exc:
            rejected.append(dict(products=[p["referencia"] for p in products.values()], reason=str(exc)))
    raise Unavailable(
        f"Sin solución completa tras {len(rejected)} combinaciones. " + rejected[-1]["reason"]
    )
