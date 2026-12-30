"""Lumora Link bridge. The browser checks permission and re-reads both sources before confirmation."""

import csv
from datetime import date
from hashlib import sha256
from uuid import uuid4

import bpy

from . import (
    joint_design,
    joint_market,
    joint_quotes,
    steel_compare,
    frame_panel,
    joint_catalog as catalog,
    rebar_panel,
    resize_panel,
    steel_checks,
)
from .frame_exchange import encode
from .link import LinkError


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


def advance(ctx, message):
    run = resize_panel.COMMERCIAL_RUN
    if (
        not run
        or run["turn"] != message.get("turn")
        or run["scope"]
        != (ctx.scene.as_pointer(), message["projectId"], message["contextId"], message["revision"])
    ):
        raise LinkError("JOINT_STALE")
    run["turn"] = uuid4().hex
    try:
        progress = next(run["iterator"])
        return dict(progress=progress, turn=run["turn"])
    except joint_design.Unavailable as error:
        run.clear()
        return dict(blocked=str(error))
    except StopIteration as done:
        updated, new, stats, report, design = done.value
    except Exception:
        run.clear()
        raise
    frozen = run.copy()
    run.clear()
    model = frame_panel.solved(ctx)
    cages = rebar_panel.collect(ctx.scene, model)
    if frozen["token"] != current(ctx, model, cages) or frozen["gap"] != ctx.scene.lumora_steel.joint_clear:
        raise LinkError("JOINT_STALE")
    if not stats["changed"] and "supply" not in updated["jointLibrary"]:
        return dict(
            blocked="Las dimensiones ya coinciden. Utiliza Verificar conexiones para guardar las fichas."
        )
    stats["signature"] = steel_compare.signature(report, updated, new)
    plan = resize_panel.proposal(ctx, model, cages, updated, new, stats)
    proof = digest([frozen["request"], plan["signature"], plan["jointLibrary"]])
    result = dict(proof=proof, review=report["jointReview"], summary=report["summary"], design=design)
    plan.update(commercial=result)
    ctx.scene.lumora_struct_view = "REBAR"
    ctx.scene.lumora_steel.proposed = True
    resize_panel.review(ctx, plan, True)
    return result


def current(ctx, model, cages):
    return digest(
        [ctx.scene.as_pointer(), steel_checks.fingerprint(model, cages), model.get("jointLibrary")]
    )


def commercial(ctx, operation, token, model, cages, library, proof):
    if ctx.mode != "OBJECT":
        raise LinkError("JOINT_MODE")
    gap = ctx.scene.lumora_steel.joint_clear
    request = digest([token, library, gap])
    if operation == "design":
        locked, _ = resize_panel.restrictions(ctx.scene, cages)
        resize_panel.clear()
        turn = uuid4().hex
        resize_panel.COMMERCIAL_RUN.update(
            turn=turn,
            token=token,
            gap=gap,
            request=request,
            scope=(ctx.scene.as_pointer(), library["projectId"], library["contextId"], token),
            iterator=joint_design.search(model, cages, library, locked, gap),
        )
        return dict(turn=turn, progress=dict(attempt=1, stage="Contrastando productos y ensayos"))
    plan = resize_panel.PLAN
    result = plan.get("commercial")
    if (
        not result
        or result["proof"] != proof
        or proof != digest([request, plan["signature"], plan["jointLibrary"]])
    ):
        raise LinkError("JOINT_STALE")
    if plan["changed"]:
        trace = resize_panel.apply(ctx, model, cages, plan)
        resize_panel.review(ctx, trace)
    else:
        updated = dict(model, jointLibrary=plan["jointLibrary"])
        report = steel_checks.audit(updated, cages)
        if steel_compare.signature(report, updated, cages) != plan["signature"]:
            raise LinkError("JOINT_STALE")
        frame_panel.save(ctx, updated)
        resize_panel.clear()
    # Identity belongs to the approved scene, not its filename, offer or current mesh.
    if result["review"].get("supply") and not ctx.scene.get("lumora_joint_model_id"):
        ctx.scene["lumora_joint_model_id"] = str(uuid4())
    return result


def handle(ctx, message):
    if message["operation"] == "step":
        return advance(ctx, message)
    model = frame_panel.solved(ctx)
    cages = rebar_panel.collect(ctx.scene, model)
    saved = model.get("jointLibrary")
    project = catalog.uid(message["projectId"])
    context = catalog.uid(message["contextId"])
    if saved and (saved["projectId"], saved["contextId"]) != (project, context):
        raise LinkError("JOINT_PROJECT")
    revision = steel_checks.fingerprint(model, cages)
    token = current(ctx, model, cages)
    operation = message["operation"]
    if operation == "read":
        report = steel_checks.audit(model, cages)
        docs = {}
        if saved:
            for kind in (*catalog.HEADERS, "market"):
                for line in saved.get(kind, ()):
                    source = line["source"]
                    if kind == "catalog" and "shelf" in source:
                        continue
                    entry = dict(kind=kind, source=source)
                    if source["location"] == "página":
                        entry.update(
                            page=source["index"],
                            record={
                                k: line[k] if line[k] is not None else "" for k in catalog.HEADERS[kind]
                            },
                        )
                        if "extraction" in line:
                            entry["extraction"] = line["extraction"]
                        docs[len(docs)] = entry
                    else:
                        docs[source["id"]] = entry
        demand = joint_market.requirements(report.get("jointReview"))
        model_id = ctx.scene.get("lumora_joint_model_id")
        return dict(
            procurement=(
                dict(demand, modelId=model_id, revision=digest([revision, demand]))
                if demand and model_id
                else None
            ),
            revision=token,
            marketVersion=1,
            quoteVersion=1,
            terms=saved.get("terms") if saved else None,
            linked=bool(saved),
            sources=list(docs.values()),
            rules=saved["rules"] if saved else None,
            review=report.get("jointReview"),
            count=sum(len(c.get("devices", ())) for c in cages.values()),
        )
    if message.get("revision") != token:
        raise LinkError("JOINT_STALE")
    if operation == "quotes":
        review = steel_checks.audit(model, cages).get("jointReview")
        demand = joint_market.requirements(review)
        if (
            not demand
            or not message.get("modelId")
            or message["modelId"] != ctx.scene.get("lumora_joint_model_id")
            or message.get("modelRevision") != digest([revision, demand])
        ):
            raise LinkError("JOINT_STALE")
        if any(
            t.get("validoHasta") and t["validoHasta"] < demand["need"]
            for g in review["groups"]
            for t in catalog.selected(g)["tests"]
        ):
            raise LinkError("JOINT_EXPIRY")
        return joint_quotes.optimize(demand, message["book"], message["priority"], message["order"])
    if operation == "remove" and saved:
        updated = model.copy()
        updated.pop("jointLibrary")
        frame_panel.save(ctx, updated)
        resize_panel.clear()
        return dict(removed=True)
    if operation not in ("preview", "apply", "design", "confirmDesign"):
        raise LinkError("JOINT_INPUT")
    library = catalog.parse(project, context, message["files"], message["rules"])
    library.update(revision=revision, asOf=date.today().isoformat(), chosen=message.get("chosen", {}))
    catalog.require(
        isinstance(library["chosen"], dict) and all(isinstance(v, str) for v in library["chosen"].values())
    )
    if operation in ("design", "confirmDesign"):
        if "market" in library:
            library["terms"] = joint_market.terms(message.get("terms"), date.today())
        return commercial(ctx, operation, token, model, cages, library, message.get("proof"))
    updated = dict(model, jointLibrary=library)
    report = steel_checks.audit(updated, cages)
    review = report["jointReview"]
    if not review["groups"]:
        raise LinkError("JOINT_EMPTY")
    proof = digest([token, library, review])
    if operation == "apply":
        if proof != message.get("proof"):
            raise LinkError("JOINT_STALE")
        if not any(g["selected"] for g in review["groups"]):
            raise LinkError("JOINT_CHOICE")
        # Store exactly the reviewed choices. Never write to meshes, bars or geometry recipes.
        library["chosen"] = {g["group"]: g["selected"] or "" for g in review["groups"]}
        frame_panel.save(ctx, updated)
        resize_panel.clear()
    return dict(proof=proof, review=review, summary=report["summary"])


def review(message):
    try:
        return handle(bpy.context, message)
    except (
        ValueError,
        KeyError,
        TypeError,
        OverflowError,
        AttributeError,
        csv.Error,
        RecursionError,
    ) as exc:
        raise LinkError("JOINT_INPUT") from exc
