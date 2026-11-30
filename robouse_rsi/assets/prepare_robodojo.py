"""Prepare only the assets referenced by a pinned RoboDojo evaluation layout."""

from pathlib import Path, PurePosixPath


def layout_visual_assets(scene):
    """Include selected USD/MDL materials and their sibling texture bundles.

    Material layers may be binary USD and reference adjacent texture directories.
    Keep the containing bundle instead of guessing dependency names from filenames.
    """
    prefixes, exact = set(), set()

    def visit(value):
        if isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            for key, item in value.items():
                if key in {"visual_usd_path", "visual_mdl_path"} and item:
                    marker = "$Robodojo_ASSETS/"
                    if not isinstance(item, str) or not item.startswith(marker):
                        raise ValueError(f"Expected pinned RoboDojo asset reference: {item!r}")
                    relative = PurePosixPath(item[len(marker) :])
                    if relative.is_absolute() or ".." in relative.parts or len(relative.parts) < 2:
                        raise ValueError(f"Invalid visual asset reference: {item!r}")
                    path = PurePosixPath("Assets") / relative
                    exact.add(path.as_posix())
                    prefixes.add(path.parent.as_posix() + "/")
                else:
                    visit(item)

    visit(scene)
    return sorted(prefixes), sorted(exact)


def validate_layout_visual_assets(data_root, scene):
    """Reject missing selected materials before starting an expensive simulator."""
    _, paths = layout_visual_assets(scene)
    root = Path(data_root).resolve()
    for relative in paths:
        path = (root / relative).resolve()
        if not path.is_relative_to(root):
            raise ValueError(f"Visual asset escapes data root: {relative}")
        if not path.is_file() or not path.stat().st_size:
            raise FileNotFoundError(
                f"Missing RoboDojo visual material: {path}; prepare the task assets again"
            )
        with path.open("rb") as stream:
            if stream.read(80).startswith(b"version https://git-lfs.github.com/spec/v1"):
                raise ValueError(f"Visual material is an unresolved Git LFS pointer: {path}")
    return paths


def layout_assets(scene):
    """Map native layout instances to source-tree prefixes (including clutter)."""
    prefixes = [
        "Assets/Robots/x5/",
        "Assets/Sensor/",
        f"Assets/Room/{scene['Room']['default']}/",
        f"Assets/Material/{scene['Table']['default']}/",
        f"Assets/Material/{scene['Ground']['materials']['default']}/",
    ]
    exact = [f"Assets/Background/{scene['Background']['category_name']}"]
    for kind in ("Rigid", "Dynamic", "Geometry", "Articulation", "Garment", "Fluid"):
        for category, instances in scene.get(kind, {}).items():
            for instance in instances:
                family = "Clutter" if instance.get("type") == "cluttered" else kind
                index = int(instance["category_idx"])
                prefixes.append(f"Assets/Object/RoboDojo/{family}/{category}/{index:05d}/")
                if instance.get("yaml_path"):
                    exact.append("Assets/Object/RoboDojo/" + instance["yaml_path"])
    visual_prefixes, visual_exact = layout_visual_assets(scene)
    return sorted(set(prefixes + visual_prefixes)), sorted(set(exact + visual_exact))


def prepare(task="align_blocks", seed=0, layout=0):
    import concurrent.futures
    import hashlib
    import http.client
    import json
    import os
    import shutil
    import subprocess
    import time
    import urllib.parse
    import urllib.request
    from pathlib import Path

    ROOT = Path(__file__).resolve().parents[2]
    CACHE = ROOT / "data/robodojo-assets-cache"
    OLD = ROOT / "third_party/RoboDojo/.cache/robodojo_assets_repo"
    DEST = ROOT / "data/robodojo"
    REV = "0a709fe7863f6c869a8d141676585a883fce4270"
    if not task.isidentifier() or seed < 0 or layout < 0:
        raise ValueError("Invalid task, seed or layout")
    layout_path = f"Assets/Eval_Layout/RoboDojo/arx_x5/{seed}/{task}_{layout}.json"

    class Conn(http.client.HTTPSConnection):
        def __init__(self, *a, **kw):
            address = os.environ.get("ROBOUSE_RSI_SOURCE_ADDRESS")
            if address:
                kw["source_address"] = (address, 0)
            super().__init__(*a, **kw)

    class Handler(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(Conn, req, context=self._context)

    def digest(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()

    def get(path):
        raw = subprocess.check_output(["git", "-C", str(CACHE), "show", f"{REV}:{path}"])
        target = DEST / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if raw.startswith(b"version https://git-lfs.github.com/spec/v1"):
            lines = raw.decode().splitlines()
            sha = lines[1].split("sha256:")[1]
            size = int(lines[2].split()[1])

            def valid(p):
                return p.is_file() and p.stat().st_size == size and digest(p) == sha

            if not valid(target):
                for cache in (
                    OLD / path,
                    CACHE / path,
                    OLD / ".git/lfs/objects" / sha[:2] / sha[2:4] / sha,
                ):
                    if valid(cache):
                        shutil.copyfile(cache, target)
                        break
                else:
                    url = (
                        "https://hf-mirror.com/datasets/RoboDojo-Benchmark/RoboDojo/resolve/"
                        + REV
                        + "/"
                        + urllib.parse.quote(path)
                    )
                    partial = target.with_name(target.name + ".part")
                    pinned_url = (
                        "https://huggingface.co/datasets/RoboDojo-Benchmark/RoboDojo/"
                        f"resolve/{REV}/{urllib.parse.quote(path)}"
                    )
                    resume_download = True
                    for attempt in range(8):
                        try:
                            use_origin = attempt % 2 == 1
                            opener = (
                                urllib.request.build_opener()
                                if use_origin
                                else urllib.request.build_opener(
                                    urllib.request.ProxyHandler({}), Handler()
                                )
                            )
                            offset = partial.stat().st_size if partial.exists() else 0
                            if not resume_download or offset >= size:
                                offset = 0
                            req = urllib.request.Request(
                                pinned_url if use_origin else url,
                                headers={
                                    "User-Agent": "Mozilla/5.0",
                                    **({"Range": f"bytes={offset}-"} if offset else {}),
                                },
                            )
                            with opener.open(req, timeout=20) as response:
                                resumed = response.status == 206 and response.headers.get(
                                    "Content-Range", ""
                                ).startswith(f"bytes {offset}-")
                                if response.status == 206 and not resumed:
                                    raise ValueError("unexpected content range")
                                with partial.open("ab" if resumed else "wb") as output:
                                    while True:
                                        block = response.read(65536)
                                        if not block:
                                            break
                                        output.write(block)

                            if not valid(partial):
                                resume_download = False
                                raise ValueError("hash mismatch " + path)
                            partial.replace(target)
                            break
                        except Exception:
                            if attempt == 7:
                                raise
                            time.sleep(2)
            print("VERIFIED", path, flush=True)
        else:
            target.write_bytes(raw)
        return {"path": path, "size": target.stat().st_size, "sha256": digest(target)}

    DEST.mkdir(parents=True, exist_ok=True)
    get(layout_path)
    scene = json.loads((DEST / layout_path).read_text())
    prefixes, exact = layout_assets(scene)
    exact.append(layout_path)
    all_paths = subprocess.check_output(
        ["git", "-C", str(CACHE), "ls-tree", "-r", "--name-only", REV, "Assets"], text=True
    ).splitlines()
    for path in exact:
        if path not in all_paths:
            raise FileNotFoundError(f"Pinned asset tree has no {path}")
    for prefix in prefixes:
        if not any(p.startswith(prefix) for p in all_paths):
            raise FileNotFoundError(f"Pinned asset tree has no {prefix}")
    paths = [
        p
        for p in all_paths
        if (p in exact or any(p.startswith(x) for x in prefixes)) and "/.thumbs/" not in p
    ]
    print(
        "Selected",
        len(paths),
        "files; source pinned; downloads use mirror without proxy",
        flush=True,
    )
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        rows = list(executor.map(get, paths))
    for template in (DEST / "Assets/Robots").glob("*/curobo_tmp.yml"):
        output = template.with_name("curobo.yml")
        output.write_text(template.read_text().replace("${ASSETS_PATH}", str(DEST)))
        relative = output.relative_to(DEST).as_posix()
        rows = [r for r in rows if r["path"] != relative]
        rows.append({"path": relative, "size": output.stat().st_size, "sha256": digest(output)})
    manifest = {
        "schema": "robouse_rsi.assets.install.v1",
        "repo_id": "RoboDojo-Benchmark/RoboDojo",
        "revision": REV,
        "scope": "explicit-files",
        "files": rows,
        "task": task,
        "seed": seed,
        "layout": layout,
        "note": "Official layout subset including its selected objects and clutter; not complete-tree",
    }
    manifests = DEST / "manifests"
    manifests.mkdir(exist_ok=True)
    (manifests / f"{task}-s{seed}-l{layout}.json").write_text(json.dumps(manifest, indent=2))
    index_path = DEST / ".robouse-rsi-assets.json"
    previous = json.loads(index_path.read_text()) if index_path.exists() else {}
    if previous and previous.get("revision") != REV:
        raise ValueError("Existing asset manifest uses a different revision")
    merged = {r["path"]: r for r in previous.get("files", [])}
    merged.update({r["path"]: r for r in rows})
    index_path.write_text(
        json.dumps(
            {
                **manifest,
                "files": list(merged.values()),
                "note": "Union of prepared layout asset subsets; see manifests/",
            },
            indent=2,
        )
    )
    print("PREPARED", str(DEST), "bytes", sum(r["size"] for r in rows), flush=True)
