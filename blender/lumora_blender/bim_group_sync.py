"""Three-way merge of model-level selections, independent of the current preview subset."""
from uuid import uuid4
import re

from . import bim_draft
from .link import LinkError


def fingerprints(groups):
    # A new source version can reorder rows without changing membership.
    return {name: bim_draft._digest(sorted(members)) for name, members in groups.items()}


def validate_checkpoint(state):
    if not isinstance(state, dict):
        raise ValueError
    for item in (state, state.get("pending", {})):
        if not isinstance(item, dict) or not isinstance(item.get("base", {}), dict):
            raise ValueError
        rev = item.get("revision")
        if rev is not None and (not isinstance(rev, str) or not re.fullmatch("[a-f0-9]{32}", rev)):
            raise ValueError
        if any(not isinstance(key, str) or not re.fullmatch("[a-f0-9]{64}", key)
               for key in item.get("base", {}).values()):
            raise ValueError


def _copy_name(name, used):
    i = 1
    while True:
        suffix = " (copia)" if i == 1 else f" (copia {i})"
        candidate = name[:64-len(suffix)].rstrip() + suffix
        if candidate.casefold() not in used:
            used.add(candidate.casefold())
            return candidate
        i += 1


def _merge(base, local, remote):
    """Unchanged groups follow remote removals. Never union divergent restore sets."""
    result = dict(remote)
    local_keys, remote_keys = fingerprints(local), fingerprints(remote)
    used = {name.casefold() for name in local.keys() | remote.keys()}
    remote_names = {name.casefold(): name for name in remote}
    conflicts = 0
    for name in sorted(base.keys() | local.keys()):
        here, there = local_keys.get(name), remote_keys.get(name)
        if here == base.get(name) or here == there:
            continue
        if there != base.get(name) or remote_names.get(name.casefold(), name) != name:
            # A simultaneous update beats a deletion. Preserve competing
            # memberships under different names for explicit user review.
            conflicts += 1
            if here is not None:
                result[_copy_name(name, used)] = local[name]
        elif here is None:
            result.pop(name, None)
        else:
            result[name] = local[name]
    return result, conflicts


def exchange(groups, state, message, decode):
    """Persist the exact pending membership before writing, so lost acknowledgments are safe."""
    action = message.get("action")
    revision = message.get("revision")
    current = state.get("revision")
    pending = state.get("pending")
    if action == "ack":
        if not pending or not revision or revision != pending["revision"]:
            raise LinkError("BLEND_GROUP_STALE")
        return groups, pending, {"dirty": fingerprints(groups) != pending["base"]}
    if action != "merge" or (revision is not None and
                             (not isinstance(revision, str) or not re.fullmatch("[a-f0-9]{32}", revision))):
        raise LinkError("BLEND_GROUP_STALE")
    conflicts = 0
    base = state.get("base", {})
    if message.get("unchanged") is True:
        if not revision or current != revision:
            raise LinkError("BLEND_GROUP_STALE")
    else:
        remote = decode(message.get("groups"))
        # Even an intentional deletion of the last group has a revision.
        # A missing document after a successful sync is not a deletion.
        if not revision and (remote or current):
            raise LinkError("BLEND_GROUP_STALE")
        if pending and revision == pending["revision"]:
            base = pending["base"]
        groups, conflicts = _merge(base, groups, remote)
        base = fingerprints(remote)
    state = {"revision": revision, "base": base}
    local = fingerprints(groups)
    response = {"conflicts": conflicts}
    if local != base:
        if len(groups) > 2048 or sum(map(len, groups.values())) > 400000:
            raise LinkError("BLEND_GROUP_LIMIT")
        if not pending or pending["base"] != local or current != revision:
            pending = {"revision": uuid4().hex, "base": local}
        state["pending"] = pending
        response["upload"] = {
            "expected": revision, "revision": pending["revision"],
            "groups": [{"name": name, "members": ids} for name, ids in groups.items()],
        }
    return groups, state, response
