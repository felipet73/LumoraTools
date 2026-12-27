"""In-memory permission to retry only the failed mesh groups of one delivery."""
from dataclasses import dataclass
import time

from .link import LinkError
from . import revit_relations as relations

ACTION = "lumora.blender.revitRetriangulate"
_active = None


def clear():
    global _active
    _active = None


@dataclass
class Offer:
    source: str
    document: str
    scope: str
    expires: float
    level: int
    # A geometry fallback represents the original source revision. Do not
    # replace its remote fingerprint with that of a coarser triangulation.
    sources: dict
    groups: dict
    anchors: dict
    history: dict
    site: object
    source_site: object

    def blocked(self, index, entries, stamp):
        blocked = set()
        for key, anchor in self.anchors.items():
            if anchor != stamp(index.resolve(key)) or entries.get(key) != self.history.get(key):
                blocked.add(key)
        return blocked

    def check(self, item):
        key = item["id"]
        if (key not in self.sources or self.sources[key][0] != item.get("revision")
                or item.get("deleted") or item.get("parametersOnly")):
            raise LinkError("REVIT_STALE")
        return self.sources[key][1]


def require(batch, scope, site):
    if (_active is None or _active.document != batch.get("document") or
            _active.source != batch.get("retrySource") or _active.scope != scope or
            _active.site != site or time.monotonic() > _active.expires or
            type(batch.get("detailPass")) is not int or not _active.level < batch["detailPass"] <= 3):
        raise LinkError("REVIT_STALE")
    return _active


def offer(report, document, scope, site, source_site, entries, graph, inputs, index, stamp, previous, level):
    """Keep only failed components with a mesh error and no other blocker."""
    global _active
    clear()
    if not report.path or level >= 3 or not (report.failed or previous):
        return
    groups, anchors, seen = {}, {}, set()
    for key, code in report.failed.items():
        if code != "REVIT_MESH" or key in seen:
            continue
        component = relations.component(graph, key)
        seen.update(component)
        failed = component.intersection(report.failed)
        if any(report.failed[k] not in ("REVIT_MESH", "REVIT_RELATED") or not inputs.get(k, (None,))[0]
               for k in failed):
            continue
        for peer in component:
            anchors[peer] = stamp(index.resolve(peer))
        groups.update(dict.fromkeys(failed, key))
    # Revit may have no geometry at one level while other pieces succeed.
    # Keep untouched groups eligible, without acknowledging absent keys.
    report.mesh_groups = groups.copy()
    history = {k: entries.get(k) for k in anchors}
    if previous:
        sent = {previous.groups[k] for k in inputs}
        for key, leader in previous.groups.items():
            if leader not in sent:
                groups[key] = leader
                inputs[key] = previous.sources[key]
        if len(groups) > len(report.mesh_groups):
            anchors = {**previous.anchors, **anchors}
            history = {**previous.history, **history}
            report.waiting_for_detail = True
    if not groups:
        return
    source = previous.source if previous else report.path.stem.split(".")[-1]
    _active = Offer(source, document, scope, time.monotonic()+3600, level,
                    {k: inputs[k] for k in groups}, groups, anchors, history, site, source_site)
