"""Durable 360 queue. The standalone Cycles process owns the spool after dispatch."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time
from urllib.parse import urlsplit
import uuid

_process = None
_current = None
web_url = "http://127.0.0.1:4305/tools/"


def api_base(api):
    # No arbitrary callback URL, redirects, browser cookies or user access tokens.
    web = urlsplit(web_url)
    allowed = {f"{web.scheme}://{web.netloc}/api"}
    if web.hostname in ("localhost", "127.0.0.1"):
        allowed.update(("http://localhost:3001/api", "http://127.0.0.1:3001/api"))
    custom = os.environ.get("LUMORA_API_URL")
    if custom:
        allowed.add(custom.rstrip("/"))
    if api not in allowed:
        raise ValueError("PANORAMA_API")
    dest = urlsplit(api)
    if dest.scheme != "https" and not (dest.scheme == "http" and dest.hostname in ("localhost", "127.0.0.1")):
        raise ValueError("PANORAMA_API")
    if dest.username or dest.password or dest.fragment or dest.query:
        raise ValueError("PANORAMA_API")
    return api


def directory(msg):
    import bpy
    for name in ("batch", "key"):
        value = msg.get(name)
        if not isinstance(value, str) or str(uuid.UUID(value, version=4)) != value:
            raise ValueError("BAD_REQUEST")
    digest = hashlib.sha256((msg["batch"] + msg["key"]).encode()).hexdigest()
    path = Path(bpy.utils.user_resource("CONFIG")) / "lumora-360"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path / digest


def write(root, name, value):
    path = root / (name + ".tmp")
    path.write_text(json.dumps(value), encoding="utf8")
    os.replace(path, root / name)


def running():
    return _process and _process.poll() is None


def launch(root):
    import bpy
    global _process, _current
    if running():
        if root != _current:
            raise ValueError("PANORAMA_BUSY")
        return
    threads = max(1, min(8, (os.cpu_count() or 2) // 2))
    _process = subprocess.Popen(
        [bpy.app.binary_path, "--background", "--factory-startup", "--disable-autoexec",
         "--threads", str(threads), "--python-exit-code", "1", "--python", str(Path(__file__).resolve()),
         "--", str(root)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    _current = root


def status(root, action):
    state = root / "state"
    if not state.is_file():
        return {"stage": "missing"}
    data = json.loads(state.read_text(encoding="utf8"))
    if data["stage"] == "done":
        return data
    if action == "discard":
        (root / "discard").touch()
        if _current == root and running():
            _process.terminate()
            _process.wait(timeout=5)
        if _current == root or data["stage"] == "failed":
            shutil.rmtree(root, ignore_errors=True)
        return {"stage": "missing"}
    if action == "pause":
        (root / "pause").touch()
    if action == "resume":
        (root / "pause").unlink(missing_ok=True)
        if not running() or _current != root:
            launch(root)
            data["stage"] = "starting"
    if _current == root and _process and _process.poll() not in (0, None):
        data["stage"] = "failed"
    return {**data, "paused": (root / "pause").exists()}


def post(job, route, data):
    base = urlsplit(job["api"])
    connection = http.client.HTTPSConnection if base.scheme == "https" else http.client.HTTPConnection
    conn = connection(base.hostname, base.port, timeout=300)
    try:
        conn.request("POST", base.path + "/tours/" + route, data, {
            "Authorization": "Render " + job["key"],
            "Content-Type": "application/octet-stream" if data != b"{}" else "application/json",
        })
        response = conn.getresponse()
        if response.status == 200 and json.loads(response.read(1024)).get("ok") is True:
            return
        if response.status in (408, 429) or response.status >= 500:
            raise OSError("Retry")
        raise ValueError("PANORAMA_REJECTED")
    finally:
        conn.close()


def packet(folder):
    paths = [folder / f"{i}.jpg" for i in range(512)]
    sizes = [p.stat().st_size for p in paths]
    if min(sizes) < 1 or max(sizes) > 1024 * 1024 or sum(sizes) + 2056 > 128 * 1024 * 1024:
        raise ValueError("Invalid panorama")
    return b"L360JPG1" + struct.pack(">512I", *sizes) + b"".join(p.read_bytes() for p in paths)


def run(root, render):
    job = json.loads((root / "job").read_text(encoding="utf8"))
    state = json.loads((root / "state").read_text(encoding="utf8"))
    if state["stage"] == "done":
        return
    index = state["index"]

    def mark(stage, count=0):
        write(root, "state", dict(stage=stage, index=index, count=count))

    def wait():
        while (root / "pause").exists() and not (root / "discard").exists():
            time.sleep(0.25)
        if (root / "discard").exists():
            raise InterruptedError("discard")

    def send(route, body):
        delay = 2
        while True:
            wait()
            try:
                post(job, route, body)
                return
            except (OSError, http.client.HTTPException):
                mark("retry", 512)
                time.sleep(delay)
                delay = min(delay * 2, 90)

    while index < len(job["views"]):
        wait()
        meta = job["views"][index]
        folder = root / str(index)
        folder.mkdir(exist_ok=True)
        first = next((i for i in range(512) if not (folder / f"{i}.jpg").is_file()), 512)
        if first < 512:
            if "blend" in meta:
                stat = os.stat(meta["blend"])
                if [stat.st_mtime_ns, stat.st_size] != meta["revision"]:
                    raise ValueError("PANORAMA_CHANGED")
            mark("render", first)
            render(root, dict(meta, first=first), folder, wait, lambda n: mark("render", n))
        mark("upload", 512)
        send("files?batch=" + job["batch"] + "&slot=" + str(index), packet(folder))
        index += 1
        mark("accepted")
        shutil.rmtree(folder, ignore_errors=True)
    mark("saving")
    send("render/" + job["batch"] + "/complete", b"{}")
    mark("done")
    (root / "job").unlink(missing_ok=True)
    (root / "scene.glb").unlink(missing_ok=True)


def main(root):
    # OS lock survives browser/editor shutdown and is released on a worker crash.
    with (root / "worker.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from panorama_worker import render
        try:
            run(root, render)
        except InterruptedError:
            if not (root / "discard").exists():
                raise
            for file in root.iterdir():
                if file.name != "worker.lock":
                    if file.is_dir():
                        shutil.rmtree(file)
                    else:
                        file.unlink(missing_ok=True)
        except Exception:
            data = json.loads((root / "state").read_text(encoding="utf8"))
            if data["stage"] != "done":
                write(root, "state", {**data, "stage": "failed"})
            raise


if __name__ == "__main__":
    main(Path(sys.argv[sys.argv.index("--") + 1]))
