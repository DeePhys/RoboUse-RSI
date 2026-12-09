"""Build sidebar thumbnails from recorded observations and episode media."""

import base64
import hashlib
import itertools
import json
import re
import shutil
import subprocess

from robouse_rsi.core.recording.format import is_interaction_layout
from robouse_rsi.evaluation.records.live import MAX_LINE, contained
from robouse_rsi.evaluation.records.live_interactions import display_files, read_display_rows
from robouse_rsi.evaluation.records.training_records import dataset_cell
from robouse_rsi.ui.views.presentation import EventPresentation


def episode_thumbnail(root, manifest, episode=None):
    """Return the first available episode preview as image bytes and a MIME type."""
    identifiers = manifest.get("episodes", [])
    if episode and episode not in identifiers:
        raise ValueError("Unknown episode")
    target_ep = episode or (identifiers[0] if identifiers else None)
    if target_ep and (not re.fullmatch(r"[A-Za-z0-9_.-]+", target_ep) or target_ep in {".", ".."}):
        raise ValueError("Invalid episode identifier")

    def sniff(raw):
        if not isinstance(raw, bytes) or len(raw) > 16 * 1024 * 1024:
            return None
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        if raw.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
            return "image/webp"
        return None

    def load_entry(entry):
        ref = entry.get("reference") if isinstance(entry, dict) else None
        if not isinstance(ref, dict):
            return None
        if "robot_ref" in ref:
            if not str(ref.get("feature", "")).startswith("observation.images."):
                return None
            val = dataset_cell(root, ref)
            raw = val.get("bytes") if isinstance(val, dict) else None
            mime = sniff(raw)
            return (raw, mime) if mime else None
        art = ref.get("artifact_ref")
        if not isinstance(art, str):
            return None
        path = contained(root, art)
        if not path.is_relative_to(root / "artifacts") or path.is_symlink() or not path.is_file():
            return None
        with path.open("rb") as stream:
            raw = stream.read(16 * 1024 * 1024 + 1)
        if len(raw) > 16 * 1024 * 1024:
            return None
        if ref.get("sha256") and hashlib.sha256(raw).hexdigest() != ref["sha256"]:
            return None
        if entry.get("encoding") == "base64":
            raw = base64.b64decode(raw, validate=True)
        mime = sniff(raw)
        return (raw, mime) if mime else None

    def pick_from_images(images):
        if not images:
            return None
        ordered = sorted(
            images,
            key=lambda item: (
                0 if re.search(r"head|overview|front", str(item.get("label", "")), re.I) else 1
            ),
        )
        for item in ordered:
            try:
                loaded = load_entry(item)
            except (ImportError, OSError, ValueError, TypeError, KeyError):
                loaded = None
            if loaded:
                return loaded
        return None

    presenter = EventPresentation(root)
    if target_ep:
        if is_interaction_layout(manifest):
            for category, max_files in (("benchmark", 3), ("llm", 2)):
                files = display_files(root, [target_ep], [category])
                for _, _, path in itertools.islice(files, max_files):
                    try:
                        rows = read_display_rows(path, target_ep, category)
                    except (OSError, ValueError, TypeError, KeyError):
                        continue
                    for row in rows:
                        try:
                            view = presenter.describe(row)
                        except (OSError, ValueError, TypeError, KeyError):
                            continue
                        candidates = []
                        for obs in view.get("observations") or []:
                            candidates.extend(obs.get("images") or [])
                        candidates.extend(view.get("images") or [])
                        found = pick_from_images(candidates)
                        if found:
                            return found
        else:
            for category, max_lines in (("benchmark", 8), ("llm", 5)):
                jsonl = contained(root, f"episodes/{target_ep}/{category}.jsonl")
                if not jsonl.is_file():
                    continue
                try:
                    with jsonl.open("rb") as stream:
                        for _ in range(max_lines):
                            line = stream.readline(MAX_LINE + 1)
                            if not line or not line.endswith(b"\n") or len(line) > MAX_LINE:
                                break
                            row = json.loads(line)
                            if not isinstance(row, dict) or not isinstance(row.get("data"), dict):
                                continue
                            view = presenter.describe(row)
                            candidates = []
                            for obs in view.get("observations") or []:
                                candidates.extend(obs.get("images") or [])
                            candidates.extend(view.get("images") or [])
                            found = pick_from_images(candidates)
                            if found:
                                return found
                except (OSError, ValueError, TypeError, KeyError):
                    continue

    # Fallback 1: first raster image in artifacts/images for single-episode runs.
    if not target_ep or len(identifiers) <= 1:
        img_dir = root / "artifacts" / "images"
        if img_dir.is_dir() and not img_dir.is_symlink():
            for candidate in sorted(img_dir.iterdir()):
                if (
                    candidate.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
                    and candidate.is_file()
                    and not candidate.is_symlink()
                ):
                    try:
                        resolved = contained(root, candidate.relative_to(root))
                        if resolved.is_relative_to(root / "artifacts"):
                            with resolved.open("rb") as stream:
                                raw = stream.read(16 * 1024 * 1024 + 1)
                            mime = sniff(raw)
                            if mime:
                                return raw, mime
                    except (OSError, ValueError):
                        continue

    # Fallback 2: extract frame 0 from episode preview mp4 via ffmpeg if available.
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg and target_ep:
        for name in (
            f"media/{target_ep}/trajectory.mp4",
            f"media/{target_ep}/native-preview.mp4",
        ):
            video = contained(root, name)
            if video.is_relative_to(root / "media") and video.is_file():
                try:
                    proc = subprocess.run(
                        [
                            ffmpeg,
                            "-v",
                            "error",
                            "-protocol_whitelist",
                            "file,pipe",
                            "-f",
                            "mov",
                            "-i",
                            str(video),
                            "-vf",
                            "scale=160:120:force_original_aspect_ratio=decrease",
                            "-frames:v",
                            "1",
                            "-f",
                            "image2pipe",
                            "-vcodec",
                            "mjpeg",
                            "-",
                        ],
                        capture_output=True,
                        timeout=3,
                        check=False,
                    )
                    mime = sniff(proc.stdout)
                    if proc.returncode == 0 and mime:
                        return proc.stdout, mime
                except (OSError, subprocess.SubprocessError):
                    pass

    raise FileNotFoundError("Thumbnail not available")
