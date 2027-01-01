"""LGLB v1 wraps self-contained Blender glTF members in one resumable snapshot."""
from collections import defaultdict
import math
import shutil
import struct
import tempfile

import bpy

from . import bim, glb_transfer, ifc_identity
from .link import LinkError

TARGET = 384 * 1024**2
MAX_JSON = 32 * 1024**2
MAX_INDEX = 256 * 1024**2
MAX_MEMBERS = 16384
GEOMETRY = {"MESH", "CURVE", "SURFACE", "FONT", "META", "CURVES", "POINTCLOUD"}


def _place(obj, tool):
    """Prefer actual spatial containment, including IfcSpace within a storey."""
    room_id, room = "", ""
    for key in ("lumoraRoom", "ifc_room", "Room", "Room Name", "Habitación", "Habitacion", "Ambiente", "Espacio"):
        if isinstance(obj.get(key), str) and obj[key].strip():
            room = obj[key].strip()
            break
    entity = None
    if tool:
        try:
            entity = tool.Ifc.get_entity(obj)
            if entity:
                from ifcopenshell.util.element import get_container, get_aggregate
                space = entity if entity.is_a("IfcSpace") else get_container(entity)
                if space and space.is_a("IfcSpace"):
                    room_id = space.GlobalId
                    room = space.LongName or space.Name or room_id
                    parent = get_aggregate(space)
                    while parent and parent.is_a("IfcSpace"):
                        parent = get_aggregate(parent)
                    if parent and parent.is_a("IfcBuildingStorey"):
                        return (parent.Name or parent.GlobalId, room, room_id)
        except (ImportError, RuntimeError, AttributeError, TypeError, ValueError, KeyError):
            entity = None
    cls, level = bim.metadata(obj, entity)
    if not room and cls == "IfcSpace":
        room = obj.name
    if not room:
        for collection in obj.users_collection:
            if collection.name.casefold().startswith(("room ", "habitación ", "habitacion ", "ifcspace/", "ambiente ")):
                room = collection.name
                break
    # Shared and unscheduled pieces have one owner, never a copy per room.
    return (level, room, room_id)


def _estimate(obj):
    data = obj.data
    cost = 2048 + 64 * len(getattr(data, "loops", ())) + 24 * len(getattr(data, "vertices", ()))
    images = set()
    for slot in obj.material_slots:
        tree = getattr(slot.material, "node_tree", None)
        for node in tree.nodes if tree else ():
            image = getattr(node, "image", None)
            if image and image not in images:
                images.add(image)
    return cost, images


def _pixels(images):
    return sum(math.prod(image.size) * 4 for image in images)


def _batches(objects, tool):
    groups = defaultdict(list)
    for obj, size in objects:
        groups[_place(obj, tool)].append((obj, size))
    for place, items in sorted(groups.items()):
        # Keep nearby pieces together even when a room needs multiple members.
        items.sort(key=lambda pair: (*pair[0].matrix_world.translation, pair[0].name_full))
        batch, total, maps = [], 0, set()
        for obj, (size, images) in items:
            if batch and total + size + _pixels(images - maps) > TARGET:
                yield place, batch
                batch, total, maps = [], 0, set()
            batch.append(obj)
            total += size + _pixels(images - maps)
            maps.update(images)
        if batch:
            yield place, batch


def _write(output, headers, bodies, sizes):
    index = 24 + len(sizes)*8 + headers.tell()
    size = index + bodies.tell()
    if not sizes or len(sizes) > MAX_MEMBERS or index > MAX_INDEX or size > glb_transfer.PACKAGE_LIMIT:
        raise LinkError("GLB_PACKAGE_LIMIT")
    output.write(struct.pack("<4sIQII", b"LGLB", 1, size, len(sizes), 0))
    for entry in sizes:
        output.write(struct.pack("<II", *entry))
    for stream in (headers, bodies):
        stream.seek(0)
        shutil.copyfileobj(stream, output, glb_transfer.BLOCK)


def _partition(output, objects, tool, source, export):
    project, ids = ifc_identity.blender_ids(bpy.context.scene, source if tool else None)
    selected = [obj for obj in bpy.context.view_layer.objects if obj.select_get()]
    active = bpy.context.view_layer.objects.active
    sizes = []
    with tempfile.TemporaryFile() as headers, tempfile.TemporaryFile() as bodies:
        def emit(place, batch):
            if len(sizes) >= MAX_MEMBERS:
                raise LinkError("GLB_PACKAGE_LIMIT")
            with tempfile.TemporaryFile() as part:
                try:
                    for obj in batch:
                        obj.select_set(True)
                        if not obj.select_get():
                            raise LinkError("GLB_PART_SELECTION")
                    export(output=part, spatial=(tool, project, ids, place, batch))
                    length = part.tell()
                    part.seek(12)
                    count = int.from_bytes(part.read(4), "little")
                    if length <= 28 + count or not count:
                        raise LinkError("INVALID_GLB")
                    if count > MAX_JSON or (length > TARGET*2 and len(batch) > 1):
                        raise LinkError("INTERIOR_CHUNK_LIMIT")
                    part.seek(20)
                    headers.write(part.read(count))
                    part.seek(28 + count)
                    shutil.copyfileobj(part, bodies, glb_transfer.BLOCK)
                    sizes.append((count, length - 28 - count))
                    if headers.tell() > MAX_INDEX or bodies.tell() > glb_transfer.PACKAGE_LIMIT:
                        raise LinkError("GLB_PACKAGE_LIMIT")
                    return
                except (struct.error, OverflowError, MemoryError, RuntimeError, LinkError) as error:
                    if isinstance(error, LinkError) and error.code != "INTERIOR_CHUNK_LIMIT":
                        raise
                    if len(batch) == 1:
                        raise LinkError("GLB_MEMBER_LIMIT") from error
                finally:
                    for obj in batch:
                        obj.select_set(False)
            half = len(batch)//2
            emit(place, batch[:half])
            emit(place, batch[half:])

        try:
            for obj in selected:
                obj.select_set(False)
            for place, batch in _batches(objects, tool):
                emit(place, batch)
        finally:
            for obj in selected:
                obj.select_set(True)
            bpy.context.view_layer.objects.active = active
        _write(output, headers, bodies, sizes)
    return {"zones": len(sizes)}


def snapshot(output, export, bonsai):
    # Preflight before calling the 32-bit GLB writer, including packed maps.
    objects = [(obj, _estimate(obj)) for obj in bpy.context.visible_objects
               if obj.type in GEOMETRY or obj.instance_collection]
    if not objects:
        raise LinkError("NO_ELEMENTS")
    maps = {image for _, (_, images) in objects for image in images}
    if sum(size for _, (size, _) in objects) + _pixels(maps) <= TARGET:
        try:
            export(output=output)
            if output.tell() <= TARGET or len(objects) == 1:
                return
        except (struct.error, OverflowError, MemoryError, RuntimeError, LinkError) as error:
            if isinstance(error, LinkError) and error.code != "INTERIOR_CHUNK_LIMIT":
                raise
        output.seek(0)
        output.truncate()
    if bpy.context.mode != 'OBJECT':
        raise LinkError("GLB_PART_SELECTION")
    tool, source = bonsai()
    result = _partition(output, objects, tool, source, export)
    if output.tell() <= glb_transfer.BLOCK:
        # The transfer protocol uses ordinary direct GLB for very small files.
        output.seek(0)
        output.truncate()
        export(output=output)
        return
    return result
