"""Explicit Lumora Link operations. No code execution or CSI sign-in via the web."""

import base64
import json
import sys

import bpy

from . import (
    cycle_link,
    joint_link,
    member_sync,
    steel_compare,
    frame_benchmark,
    frame_exchange,
    frame_panel,
    frame_review,
    municipal,
    rebar_panel,
    steel_checks,
)
from .frame_csi import TARGETS
from .frame_geometry import identity
from .link import LinkError


def product(message):
    choice = message.get("product")
    if not isinstance(choice, str) or choice not in TARGETS:
        raise LinkError("CSI_PRODUCT")
    return choice


def installed(choice):
    if sys.platform != "win32":
        return "NOT_WINDOWS"
    import winreg

    # Only query the known CSI helper registrations. This cannot verify a license.
    library = TARGETS[choice][0]
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, library + r".Helper\CLSID") as key:
            if winreg.QueryValue(key, ""):
                return "REGISTERED"
    except OSError:
        pass
    return "NOT_FOUND"


def detail_revision(model, cages):
    if "fem" in model:
        return identity("steel", frame_exchange.encode(cages), frame_exchange.encode(model["fem"]))
    return identity("steel", frame_exchange.encode(cages))


def _solid_summary(d):
    if not d:
        return None
    out={**d, "history":[{k:v for k,v in row.items() if k!="loads"} for row in d["history"]]}
    if "cuts" in d:
        out["cuts"]=[_solid_summary(c) for c in d["cuts"]]
    if "sharp" in d:
        out["sharp"]=_solid_summary(d["sharp"])
    return out


def inspect(message):
    choice = product(message)
    info = dict(product=choice, api=installed(choice), frame=None)
    from . import metal_analysis as steel

    from . import metal_space_ui as spatial

    if spatial.KEY in bpy.context.scene:
        try:
            info["space"] = spatial.report.summary(spatial.inspect(bpy.context.scene, True))
        except spatial.ERRORS:
            info["spaceStale"] = True
    if steel.KEY in bpy.context.scene:
        try:
            info["metal"] = steel.report.summary(steel.verified(bpy.context.scene))
        except steel.ERRORS:
            info["metalStale"] = True
    try:
        model = frame_panel.solved(bpy.context)
    except ValueError:
        return info
    info["frame"] = dict(
        revision=frame_exchange.revision(model),
        nodes=len(model["nodes"]),
        bars=len(model["bars"]),
        warnings=len(model["warnings"]),
    )
    if "fem" not in model or "analysis" in model["fem"]:
        result = frame_exchange.reference(model)["result"]
        blocks = result.get("interfaces", [])
        modal = result.get("modal") or {}
        if "percentages" in modal:
            info["frame"]["spectral"] = dict(
                **{k: modal[k] for k in ("target", "method", "percentages", "periods", "coverage", "reached", "residual")},
                levels=[f["z"] for f in result["floors"]],
                spectrum=result.get("spectrum"),
                nec=result.get("nec"),
                pending=result.get("spectrumPending"),
                externalModal=frame_exchange.external_modal(frame_exchange.reference(model)),
            )
        info["frame"].update(
            stationReview=True, periodCount=len((result.get("modal") or {}).get("periods", [])),
            shellSteel=[dict(name=host["name"],plane=host["plane"],pending=host["pending"],
                             groups=[{k: row[k] for k in ("cell","case","face","axis","required",
                                                         "provided","diameter","spacing")} for row in host["groups"]])
                        for host in result.get("surfaceSteel",[])],
            components=dict(shells=len(model.get("shells", [])),
                            combinations=len(frame_benchmark.design_factors(frame_exchange.reference(model))),
                            walls=sum(b["kind"] == "wall" for b in blocks),
                            panels=sum(b["kind"] == "slab" for b in blocks),
                            eccentric=sum(bool(b.get("offset")) for b in model["bars"]),
                            released=sum(bool(b.get("released")) for b in model["bars"])),
        )
        if model.get("bearings"):
            b=model["bearings"]
            info["frame"]["bearings"]=dict(links=b["links"],crowns=b["crowns"],
                faces=[{k:v for k,v in f.items() if k!="cells"} for f in b["faces"]])
        ref = result.get("refinement")
        if ref:
            info["frame"]["refinement"] = {**ref, "zones":[
                dict(name=z["name"], label=z["label"], passes=z["passes"], meanPasses=z.get("meanPasses"), criticalCell=z.get("criticalCell"), detail=z.get("detail",""),
                     solid=_solid_summary(z.get("solid")),
                     control=z["history"][-1] if z["history"] else None,
                     groups=[g for g in z["groups"] if g["count"]]) for z in ref["zones"]]}
        study = model.get("comparison", {})
        if study.get("reports") and study.get("revision") == info["frame"]["revision"]:
            info["frame"]["comparison"] = review_summary(study)
    if "fem" in model:
        info["frame"]["wallFEM"] = model["fem"]["summary"]
    try:
        cages = rebar_panel.collect(bpy.context.scene, model)
        info["frame"].update(detailRevision=detail_revision(model, cages), hosts=len(cages))
        report = steel_checks.audit(model, cages)
        info["frame"]["steelReview"] = report["summary"]
        if "continuity" in report:
            # The generic CSI inspection has no active Lumora project. Keep commercial
            # details in the project-bound jointCatalog action.
            info["frame"]["columnContinuity"] = [
                dict(run, issues=[
                    dict(row, detail="Consulta la evidencia del proyecto en Catálogo de nudos.")
                    if row.get("device") and "evidencia" in row["item"] else row
                    for row in run["issues"]
                ]) for run in report["continuity"]
            ]
        if "resize" in report:
            trace = report["resize"]
            if "spectral" in info["frame"]:
                from .frame_design import correction

                info["frame"]["spectral"]["correction"] = correction(model)
            info["frame"]["resize"] = dict(
                iterations=len(trace["history"]),
                attempts=trace["attempts"],
                initialOutside=trace["before"]["outside"],
                remainingHosts=len(trace["unresolved"]),
                stop=trace["stop"],
            )
    except (ValueError, TypeError, KeyError):
        info["frame"]["steelError"] = True
    return info


def current(message):
    product(message)
    try:
        model = frame_panel.solved(bpy.context)
    except ValueError as exc:
        raise LinkError("CSI_STALE") from exc
    if frame_exchange.revision(model) != message.get("revision"):
        raise LinkError("CSI_STALE")
    return model


def package(message):
    if message.get("format") in ("metal", "space"):
        from . import metal_analysis as steel

        product(message)
        try:
            if message["format"] == "space":
                from . import metal_space_ui as spatial

                study = spatial.inspect(bpy.context.scene, True)
                report = spatial.report
            else:
                study = steel.verified(bpy.context.scene)
                report = steel.report
            revision = report.summary(study)["revision"]
        except steel.ERRORS as exc:
            raise LinkError("CSI_STALE") from exc
        if message.get("revision") != revision:
            raise LinkError("CSI_STALE")
        return dict(
            name=f"Lumora-Acero-{revision[:8]}.pdf",
            mime="application/pdf",
            base64=base64.b64encode(report.document(study)).decode("ascii"),
        )
    model = current(message)
    mode = message.get("format", "zip")
    formats = {"zip": "application/zip", "ifc": "application/x-step", "html": "text/html"}
    if not isinstance(mode, str) or mode not in (*formats, "municipal", "steel"):
        raise LinkError("CSI_PRODUCT")
    cages = None
    if mode != "html":
        try:
            cages = rebar_panel.collect(bpy.context.scene, model)
        except (ValueError, TypeError, KeyError) as exc:
            raise LinkError("CSI_STEEL") from exc
        if (mode in ("municipal", "steel") or "detailRevision" in message) and message.get(
            "detailRevision"
        ) != detail_revision(model, cages):
            raise LinkError("CSI_STALE")
    if mode == "steel":
        report = steel_checks.audit(model, cages)
        meta = dict(
            project="Control local de armado",
            municipality="Modelo de Blender",
            procedure=product(message),
            revision=identity(
                "steel-report",
                message["revision"],
                message["detailRevision"],
                frame_exchange.encode(report),
            ),
            author="",
        )
        raw = municipal.review_pdf(model, report, meta)
        mode = "pdf"
        formats[mode] = "application/pdf"
    elif mode == "municipal":
        try:
            # Only use explicit request fields. Do not read project notes, attachments or local paths.
            raw = municipal.package(
                model,
                cages,
                message.get("profile"),
                message.get("delivery"),
                message.get("project"),
                message.get("author", ""),
            )
        except (ValueError, TypeError, KeyError) as exc:
            raise LinkError("CSI_DOSSIER") from exc
        mode = "zip"
    else:
        raw = frame_exchange.export(model, mode, cages)
    return dict(
        name=f"Lumora-{product(message)}-{message['revision'][:8]}.{mode}",
        mime=formats[mode],
        base64=base64.b64encode(raw).decode("ascii"),
    )


def review_summary(study):
    report = {key: study[key] for key in ("summary", "sources", "stats", "matches", "design", "service", "limits", "seismic") if key in study}
    report["evaluation"] = study.get("evaluation", "legacy")
    report["needsRefresh"] = not study.get("evaluation") or study["limits"] != frame_panel.review_limits(bpy.context)
    active = frame_review.visible(bpy.context)
    if active:
        report["highlight"] = active["result"]
    return report


def differences(message):
    model = current(message)
    study = model.get("comparison", {})
    if (not study.get("reports") or study.get("revision") != message["revision"]
            or message.get("evaluation") != study.get("evaluation", "legacy")):
        raise LinkError("CSI_STALE")
    action = message.get("operation")
    try:
        if action == "refresh":
            study, _ = frame_review.refresh(bpy.context, model)
        elif action == "hide":
            frame_review.hide(bpy.context)
        elif action in ("show", "focus"):
            frame_review.show(bpy.context, model, message.get("case"), message.get("pair"),
                              message.get("kind"), action == "focus")
        else:
            raise ValueError("Operación desconocida")
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise LinkError("CSI_REVIEW") from exc
    return review_summary(study)


def compare(message):
    model = current(message)
    text = message.get("json")
    if not isinstance(text, str) or len(text) > frame_exchange.result_limit(model):
        raise LinkError("CSI_RESULTS")
    try:
        data = json.loads(text.lstrip("\ufeff"))
        expected = product(message)
        if message.get("reference") == "OpenSees":
            expected = "OpenSees"
        if frame_benchmark.owner(data.get("source")) != expected:
            raise LinkError("CSI_PRODUCT")
        comparison = frame_exchange.review(model, data, frame_panel.review_limits(bpy.context))
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError) as exc:
        raise LinkError("CSI_RESULTS") from exc
    frame_review.save(bpy.context, model, comparison)
    return review_summary(comparison)


HANDLERS = {
    **member_sync.HANDLERS,
    **steel_compare.HANDLERS,
    "cycleReview": cycle_link.review,
    "jointCatalog": joint_link.review,
    "csiInspect": inspect,
    "csiPackage": package,
    "csiCompare": compare,
    "csiDifferences": differences,
}
