"""Lumora Link bridge. The browser checks permission and re-reads both sources before confirmation."""

import csv
from datetime import date
from hashlib import sha256

import bpy

from . import frame_panel, joint_catalog as catalog, rebar_panel, resize_panel, steel_checks
from .frame_exchange import encode
from .link import LinkError


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


def handle(ctx, message):
    model = frame_panel.solved(ctx)
    cages = rebar_panel.collect(ctx.scene, model)
    saved = model.get("jointLibrary")
    project = catalog.uid(message["projectId"])
    context = catalog.uid(message["contextId"])
    if saved and (saved["projectId"], saved["contextId"]) != (project, context):
        raise LinkError("JOINT_PROJECT")
    revision = steel_checks.fingerprint(model, cages)
    token = digest([ctx.scene.as_pointer(), revision, saved])
    operation = message["operation"]
    if operation == "read":
        report = steel_checks.audit(model, cages)
        docs = {}
        if saved:
            for kind in catalog.HEADERS:
                for line in saved[kind]:
                    source = line["source"]
                    entry = dict(kind=kind, source=source)
                    if source["location"] == "página":
                        entry.update(
                            page=source["index"],
                            record={
                                k: line[k] if line[k] is not None else "" for k in catalog.HEADERS[kind]
                            },
                        )
                    docs[source["id"]] = entry
        return dict(
            revision=token,
            linked=bool(saved),
            sources=list(docs.values()),
            rules=saved["rules"] if saved else None,
            review=report.get("jointReview"),
            count=sum(len(c.get("devices", ())) for c in cages.values()),
        )
    if message.get("revision") != token:
        raise LinkError("JOINT_STALE")
    if operation == "remove" and saved:
        updated = model.copy()
        updated.pop("jointLibrary")
        frame_panel.save(ctx, updated)
        resize_panel.clear()
        return dict(removed=True)
    if operation not in ("preview", "apply"):
        raise LinkError("JOINT_INPUT")
    library = catalog.parse(project, context, message["files"], message["rules"])
    library.update(revision=revision, asOf=date.today().isoformat(), chosen=message.get("chosen", {}))
    catalog.require(
        isinstance(library["chosen"], dict) and all(isinstance(v, str) for v in library["chosen"].values())
    )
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
