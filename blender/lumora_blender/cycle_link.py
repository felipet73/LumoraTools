"""Explicit review, preview and atomic recomputation of documented anchor checks."""

from copy import deepcopy
import json
import bpy
from . import metal_cyclic as cycles, metal_cycle_sources as sources
from . import metal_space_ui as ui, metal_cycle_compare as vendors, metal_redesign as redesign
from .frame_exchange import encode
from .frame_geometry import identity
from .link import LinkError


def review(msg):
    try:
        return _review(bpy.context.scene, msg)
    except ui.ERRORS + (RecursionError,) as exc:
        if isinstance(exc, LinkError):
            raise
        raise LinkError("CYCLE_INPUT") from exc


def _review(scene, msg):
    layout = msg.get("operation") in ("layoutRead", "layoutCloud", "layoutProof", "layoutStudy", "layoutView", "layoutSave", "layoutRebar", "layoutOptimize")
    if bpy.context.mode != "OBJECT" or scene.get("lumora_space_view") or (not layout and ui.KEY not in scene):
        raise LinkError("CYCLE_STUDY")
    project = scene.lumora_space.cycleProject.strip()
    if not project:
        raise LinkError("CYCLE_PROJECT")
    pid = sources.uid(msg["projectId"])
    if layout:
        from . import metal_layout_ui

        bound = sources.project_id(cycles.parse(scene.get(cycles.storage(project)), project))
        if bound and pid != bound:
            raise LinkError("CYCLE_PROJECT")
        return metal_layout_ui.review(scene, msg, project, pid)
    try:
        summary = ui.inspect(scene)
    except ui.ERRORS as exc:
        raise LinkError("CYCLE_STUDY") from exc
    key = cycles.storage(project)
    raw = scene.get(key)
    records = cycles.parse(raw, project)
    bound = sources.project_id(records)
    if bound and pid != bound:
        raise LinkError("CYCLE_PROJECT")
    bases = {b["name"]: b for b in summary["bases"] if "transfer" in b}
    if not bases:
        raise LinkError("CYCLE_STUDY")
    rev = summary["revision"]
    out = []
    for name, b in bases.items():
        audit = b["transfer"]["audit"]
        c = audit["cycles"]
        out.append(
            dict(
                name=name,
                detail=c["detail"],
                expected=cycles.detail(b),
                peak=c["boltPeak"],
                minimum=audit["minimumKN"],
                anchorage=dict(
                    required=audit["required"],
                    available=audit.get("available"),
                    hasStudy=bool(records.get(name, {}).get("pedestal")),
                    joint=max(
                        (row["ratio"] for row in audit["rows"] if row["group"] == "Junta"), default=0
                    ),
                ),
                stale=c["stale"],
                present=[k for k in ("bolt", "sleeve") if records.get(name, {}).get(k)],
                bolt=c["bolt"],
                sleeve=c["sleeve"],
            )
        )
    op = msg["operation"]
    if op == "read":
        shared = summary.get("shared")
        choice = (
            shared["alternatives"][shared["selected"]] if shared and shared["selected"] is not None else {}
        )
        cap = None
        if choice.get("key") == "PILE":
            group = choice["groups"][0]
            from .metal_cap_design import profiles

            props = scene.lumora_space
            entries = ui.pile_options(props, project)
            base = dict(pileD=round(props.pileD, 5), pileOptions=entries)
            if entries:
                from .metal_collective import DEFAULTS

                base.update({k: getattr(props, k) for k in DEFAULTS})
            cap = dict(
                routing=dict(
                    base=base["pileD"],
                    diameters=[spec["pileD"] for spec, _ in profiles(base)],
                    documented=bool(entries),
                ),
                nodal=True,
                routed=any(r.get("route") for r in records.values()),
                supports=len(group["names"]),
                piles=group["count"],
                thickness=round(choice["h"] * 1000),
                limit=scene.lumora_space.footMaxH,
                edge=scene.lumora_space.sharedEdge,
                peak=choice.get("pileSTM", {}).get("peak"),
                saved=any(r.get("cap") for r in records.values()),
            )
        cage = dict(
            strength=scene.lumora_space.fc,
            limit=scene.lumora_space.pedestalLimit,
            saved=any(r.get("cage") for r in records.values()),
        )
        return dict(project=project, revision=rev, bound=bool(bound), supports=out, cap=cap, cage=cage)
    designing = op in ("savedDesign", "planDesign", "trialDesign", "viewDesign", "applyDesign")
    if (
        (not designing and op not in ("compare", "preview", "apply"))
        or msg.get("revision") != rev
        or msg.get("project") != project
    ):
        raise LinkError("CYCLE_STALE")
    if op == "savedDesign":
        names = msg.get("supports")
        if (
            not bound
            or not isinstance(names, list)
            or not 1 <= len(names) <= 48
            or len(set(names)) != len(names)
        ):
            raise LinkError("DESIGN_RECORDS")
        grouped = {}
        for name in names:
            row = records.get(name)
            if (
                not row
                or name not in bases
                or row["detail"] != bases[name]["transfer"]["audit"]["cycles"]["detail"]
            ):
                raise LinkError("DESIGN_RECORDS")
            for part in redesign.PARTS:
                item = row[part]
                if not item or item.get("evidence", {}).get("projectId") != pid:
                    raise LinkError("DESIGN_RECORDS")
                rec = deepcopy(item)
                patch = dict(
                    component=part,
                    record=rec,
                    requiredProtocol=row["protocol"][part],
                    demandSource=rec.pop("demandSource", row["demandSource"]),
                )
                grouped.setdefault(encode(patch), dict(patch, supports=[]))["supports"].append(
                    dict(name=name, detail=row["detail"])
                )
        if len(grouped) > 24:
            raise LinkError("CYCLE_SIZE")
        return dict(changes=list(grouped.values()))
    changes = msg["changes"]
    if not isinstance(changes, list) or not 1 <= len(changes) <= 96:
        raise LinkError("CYCLE_INPUT")
    compare = designing or op == "compare" or "picks" in msg
    if compare and (len(changes) > 24 or len(encode(changes).encode()) > 1024 * 1024):
        raise LinkError("CYCLE_SIZE")
    for patch in changes:
        part = patch["component"]
        data = patch["record"]
        if part not in ("bolt", "sleeve") or data["evidence"]["projectId"] != pid:
            raise LinkError("CYCLE_PROJECT")
        if not isinstance(patch["supports"], list) or not 1 <= len(patch["supports"]) <= 48:
            raise LinkError("CYCLE_INPUT")
        for dest in patch["supports"]:
            name = dest["name"]
            if name not in bases:
                raise LinkError("CYCLE_INPUT")
            detail = bases[name]["transfer"]["audit"]["cycles"]["detail"]
            if dest["detail"] != detail:
                raise LinkError("CYCLE_STALE")
        if len({d["name"] for d in patch["supports"]}) != len(patch["supports"]):
            raise LinkError("CYCLE_INPUT")
    if designing:
        saved = json.loads(scene[ui.KEY])
        bars, options = ui.read(scene, saved["names"])
        if not options.get("optimizeClosures") or not options.get("resizeAnchors"):
            raise LinkError("DESIGN_OPTIONS")
        plan = redesign.plan(bases, project, records, changes, options)
        if op == "planDesign":
            return plan
        if op == "applyDesign" and msg.get("confirmed") is not True:
            raise LinkError("CYCLE_STALE")
        index = msg["index"]
        mix = msg.get("mix")
        pairs = redesign.resolve(plan["runs"], index, mix)
        strategy = msg["strategy"]
        if mix is not None and strategy != "MARGIN":
            raise LinkError("CYCLE_INPUT")
        pedestal = msg.get("pedestal")
        if not pedestal and any(records.get(pair["name"], {}).get("pedestal") for pair in pairs):
            raise LinkError("DESIGN_PEDESTAL")
        cap = msg.get("cap")
        if cap is not None and (
            not pedestal
            or cap not in ("MARGIN", "VOLUME", "STEEL")
            or {p["name"] for p in pairs} != {b["name"] for b in summary["bases"]}
        ):
            raise LinkError("DESIGN_CAP")
        if cap is None and any(r.get("cap") for r in records.values()):
            raise LinkError("DESIGN_CAP")
        route = msg.get("route")
        if (route is not None and (not cap or route not in ("CLEARANCE", "COMPACT", "NODAL"))) or (
            route is None and any(r.get("route") for r in records.values())
        ):
            raise LinkError("DESIGN_CAP")
        cage = msg.get("cage")
        explore = msg.get("explore", False)
        if (
            type(explore) is not bool
            or (explore and not cage)
            or (
                cage is not None
                and (
                    not pedestal
                    or cage not in ("ECONOMY", "RESERVE", "FAN")
                    or {p["name"] for p in pairs} != {b["name"] for b in summary["bases"]}
                )
            )
        ):
            raise LinkError("DESIGN_CAGE")
        fan = cage == "FAN"
        strength = msg.get("fanStrength")
        if fan:
            if (
                explore
                or not cap
                or type(strength) not in (float, int)
                or not options["fc"] <= strength <= 55
            ):
                raise LinkError("DESIGN_CAGE")
        elif strength is not None:
            raise LinkError("DESIGN_CAGE")
        if (fan or explore) and op == "applyDesign":
            raise LinkError("DESIGN_LIMIT")
        data = redesign.prepare(options, project, changes, pairs, strategy, pedestal, cap, route, cage)
        if fan:
            data["keyStudy"] = dict(original=options["fc"], strength=strength)
            data["fc"] = strength
        if explore:
            data["pedestalLimit"] = 3000
            data["studyLimit"] = options["pedestalLimit"]
        # No mutable shared study cache. Every candidate is solved from the original members.
        result = ui.space.calculate(bars, data)
        check = redesign.evaluate(result, summary, pairs)
        after = ui.report.summary(result)
        proof = identity(
            "cycles/redesign",
            rev,
            pid,
            raw,
            encode(changes),
            index,
            encode(mix),
            encode(pedestal),
            encode(cap),
            encode(route),
            encode(cage),
            encode(explore),
            encode(strength),
            strategy,
            after["revision"],
        )
        if op == "trialDesign":
            return dict(
                check,
                proof=proof,
                index=index,
                strategy=strategy,
                **(dict(pedestal=pedestal) if pedestal else {}),
                **(dict(cap=cap) if cap else {}),
                **(dict(route=route) if route else {}),
                **(dict(fanStrength=strength, originalStrength=options["fc"]) if fan else {}),
                **(dict(cage=cage, explore=explore, sideLimit=options["pedestalLimit"]) if cage else {}),
            )
        if msg.get("proof") != proof:
            raise LinkError("CYCLE_STALE")
        # A failed fan may only be inspected. It can never be written back.
        diagnostic = (
            fan
            and op == "viewDesign"
            and all(d["after"] and (d["after"]["pedestalSTM"] or {}).get("fan") for d in check["details"])
        )
        if check["issues"] and not diagnostic:
            raise LinkError("DESIGN_FAILED")
        if op == "viewDesign":
            ui.preview(bpy.context, result)
            return dict(view=after["revision"])
        updated = encode(dict(schema=cycles.SCHEMA, project=project, supports=data["cycleRecords"]))
        if len(updated.encode()) > 1024 * 1024 or cycles.parse(updated, project) != data["cycleRecords"]:
            raise LinkError("CYCLE_SIZE")
        saved.update(source=identity("space/11", encode(bars), encode(data)), summary=after)
        return _save(scene, key, raw, updated, saved)
    if compare:
        groups = vendors.compare(bases, project, records, changes)
        if op == "compare":
            return dict(groups=groups)
        changes = vendors.select(groups, changes, msg["picks"])
    seen = set()
    for patch in changes:
        part, data = patch["component"], patch["record"]
        for dest in patch["supports"]:
            name, detail = dest["name"], dest["detail"]
            if (name, part) in seen:
                raise LinkError("CYCLE_INPUT")
            seen.add((name, part))
            if records.get(name, {}).get("redesign"):
                raise LinkError("DESIGN_REQUIRED")
            if name not in records or records[name]["detail"] != detail:
                records[name] = dict(
                    detail=detail, protocol=dict(bolt="", sleeve=""), bolt=None, sleeve=None
                )
            row = records[name]
            other = "bolt" if part == "sleeve" else "sleeve"
            if row[other]:
                row[other].setdefault("demandSource", row["demandSource"])
            row["protocol"][part] = patch["requiredProtocol"]
            row[part] = dict(data, demandSource=patch["demandSource"])
            row["demandSource"] = patch["demandSource"]
            if row[other] and row[other]["demandSource"] != row["demandSource"]:
                row["demandSource"] = "Fuentes independientes por componente"
    updated = encode(dict(schema=cycles.SCHEMA, project=project, supports=records))
    if len(updated.encode()) > 1024 * 1024:
        raise LinkError("CYCLE_SIZE")
    records = cycles.parse(updated, project)
    updated = encode(dict(schema=cycles.SCHEMA, project=project, supports=records))
    proof = identity("cycles/preview", rev, pid, raw, updated)
    if op == "preview":
        checks = []
        for name, b in bases.items():
            if any((name, k) in seen for k in ("bolt", "sleeve")):
                c = cycles.review(deepcopy(b), records, project)
                checks.append(dict(name=name, bolt=c["bolt"], sleeve=c["sleeve"]))
        return dict(proof=proof, checks=checks)
    if msg.get("proof") != proof or msg.get("confirmed") is not True:
        raise LinkError("CYCLE_STALE")
    # Compute before mutating either property. Reuse the exact original member list.
    saved = json.loads(scene[ui.KEY])
    bars, options = ui.read(scene, saved["names"])
    options["cycleRecords"] = records
    bars, options = encode(bars), encode(options)
    result = ui.report.summary(ui._study(bars, options))
    saved.update(source=identity("space/11", bars, options), summary=result)
    return _save(scene, key, raw, updated, saved)


def _save(scene, key, raw, updated, saved):
    new_study = encode(saved)
    try:
        scene[key] = updated
        scene[ui.KEY] = new_study
    except Exception:
        if raw is None:
            scene.pop(key, None)
        else:
            scene[key] = raw
        raise
    return dict(space=saved["summary"])
