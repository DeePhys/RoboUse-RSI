import concurrent.futures
import http.client
import json
import os
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
from functools import partial

from robouse_rsi.config.paths import data_root
from robouse_rsi.integrations.benchmarks.robodojo import ASSET_LOCK
from robouse_rsi.integrations.benchmarks.robodojo.materials import layout_visual_assets
from robouse_rsi.utils.hashing import file_sha256
from robouse_rsi.utils.paths import PROJECT_ROOT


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


def ensure_asset_tree(cache, revision):
    """Fetch layout metadata and LFS pointers without checking out the full dataset."""
    if not (cache / ".git").exists() and not (cache / "HEAD").is_file():
        if cache.exists() and any(cache.iterdir()):
            raise ValueError(f"Expected an empty directory or a Git asset cache at {cache}")
        subprocess.run(["git", "init", "--bare", str(cache)], check=True)
    git = ["git", "-C", str(cache)]
    commit = subprocess.run(
        [*git, "cat-file", "-e", f"{revision}^{{commit}}"], stderr=subprocess.DEVNULL
    )
    if commit.returncode:
        endpoint = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
        url = f"{endpoint}/datasets/RoboDojo-Benchmark/RoboDojo"
        subprocess.run([*git, "fetch", "--no-tags", "--depth=1", url, revision], check=True)


def prepare(task="align_blocks", seed=0, layout=0):
    import fcntl

    if not task.isidentifier() or seed < 0 or layout < 0:
        raise ValueError("Invalid task, seed or layout")
    dest = data_root()
    dest.mkdir(parents=True, exist_ok=True)
    # Layouts share downloaded files, partial downloads and one manifest.
    with (dest.parent / ".robodojo-prepare.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        _prepare_layout(dest, task, seed, layout)


def _download_lfs_asset(path, target, size, revision, valid, mirror_handler):
    """Resume a pinned LFS download and publish it after digest verification."""

    url = (
        "https://hf-mirror.com/datasets/RoboDojo-Benchmark/RoboDojo/resolve/"
        + revision
        + "/"
        + urllib.parse.quote(path)
    )
    partial = target.with_name(target.name + ".part")
    pinned_url = (
        "https://huggingface.co/datasets/RoboDojo-Benchmark/RoboDojo/"
        f"resolve/{revision}/{urllib.parse.quote(path)}"
    )
    resume_download = True
    for attempt in range(8):
        try:
            use_origin = attempt % 2 == 1
            opener = (
                urllib.request.build_opener()
                if use_origin
                else urllib.request.build_opener(urllib.request.ProxyHandler({}), mirror_handler())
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


class _SourceAddressConnection(http.client.HTTPSConnection):
    def __init__(self, *args, **kwargs):
        address = os.environ.get("ROBOUSE_RSI_SOURCE_ADDRESS")
        if address:
            kwargs["source_address"] = (address, 0)
        super().__init__(*args, **kwargs)


class _SourceAddressHandler(urllib.request.HTTPSHandler):
    def https_open(self, request):
        return self.do_open(_SourceAddressConnection, request, context=self._context)


def _prepare_asset(path, *, destination, cache, legacy_cache, revision):
    raw = subprocess.check_output(["git", "-C", str(cache), "show", f"{revision}:{path}"])
    target = destination / path
    target.parent.mkdir(parents=True, exist_ok=True)
    if raw.startswith(b"version https://git-lfs.github.com/spec/v1"):
        lines = raw.decode().splitlines()
        expected_digest = lines[1].split("sha256:")[1]
        size = int(lines[2].split()[1])

        def valid(candidate):
            return (
                candidate.is_file()
                and candidate.stat().st_size == size
                and file_sha256(candidate) == expected_digest
            )

        if not valid(target):
            lfs_object = (
                legacy_cache
                / ".git/lfs/objects"
                / expected_digest[:2]
                / expected_digest[2:4]
                / expected_digest
            )
            for candidate in (legacy_cache / path, cache / path, lfs_object):
                if valid(candidate):
                    shutil.copyfile(candidate, target)
                    break
            else:
                _download_lfs_asset(path, target, size, revision, valid, _SourceAddressHandler)
        print("VERIFIED", path, flush=True)
    else:
        target.write_bytes(raw)
    return {"path": path, "size": target.stat().st_size, "sha256": file_sha256(target)}


def _prepare_layout(dest, task, seed, layout):
    cache = dest.parent / "robodojo-assets-cache"
    legacy_cache = PROJECT_ROOT / "third_party/RoboDojo/.cache/robodojo_assets_repo"
    lock = json.loads(ASSET_LOCK.read_text())
    revision = lock["revision"]
    layout_path = f"Assets/Eval_Layout/RoboDojo/arx_x5/{seed}/{task}_{layout}.json"
    prepare_asset = partial(
        _prepare_asset, destination=dest, cache=cache, legacy_cache=legacy_cache, revision=revision
    )
    ensure_asset_tree(cache, revision)
    prepare_asset(layout_path)
    scene = json.loads((dest / layout_path).read_text())
    prefixes, exact = layout_assets(scene)
    exact.append(layout_path)
    all_paths = subprocess.check_output(
        ["git", "-C", str(cache), "ls-tree", "-r", "--name-only", revision, "Assets"], text=True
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
        rows = list(executor.map(prepare_asset, paths))
    for template in (dest / "Assets/Robots").glob("*/curobo_tmp.yml"):
        output = template.with_name("curobo.yml")
        output.write_text(template.read_text().replace("${ASSETS_PATH}", str(dest)))
        relative = output.relative_to(dest).as_posix()
        rows = [r for r in rows if r["path"] != relative]
        rows.append(
            {"path": relative, "size": output.stat().st_size, "sha256": file_sha256(output)}
        )
    manifest = {
        "schema": "robouse_rsi.assets.install.v1",
        "repo_id": lock["repo_id"],
        "revision": revision,
        "scope": "explicit-files",
        "files": rows,
        "task": task,
        "seed": seed,
        "layout": layout,
        "note": "Official layout subset including its selected objects and clutter; not complete-tree",
    }
    manifests = dest / "manifests"
    manifests.mkdir(exist_ok=True)
    (manifests / f"{task}-s{seed}-l{layout}.json").write_text(json.dumps(manifest, indent=2))
    index_path = dest / ".robouse-rsi-assets.json"
    previous = json.loads(index_path.read_text()) if index_path.exists() else {}
    if previous and previous.get("revision") != revision:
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
    print("PREPARED", str(dest), "bytes", sum(r["size"] for r in rows), flush=True)
