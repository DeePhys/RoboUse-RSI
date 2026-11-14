"""Check local Markdown links in owned, tracked and newly added documentation."""

import re
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]


def main():
    result = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    paths = sorted(
        {
            ROOT / name.decode()
            for name in result.stdout.split(b"\0")
            if name
            and name.endswith(b".md")
            and not name.startswith((b"third_party/", b"licenses/"))
        }
    )
    errors, checked = [], 0
    for path in paths:
        if not path.is_file():
            continue
        checked += 1
        text = re.sub(r"```.*?```", "", path.read_text(), flags=re.DOTALL)
        for match in re.finditer(r"\[[^\]\n]*\]\(([^\)\n]+)\)", text):
            target = match.group(1).strip("<>")
            parsed = urlsplit(target)
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            if not (path.parent / unquote(parsed.path)).exists():
                errors.append(f"{path.relative_to(ROOT)}: missing {target}")
    for error in errors:
        print(error)
    print(f"Checked {checked} Markdown files: {len(errors)} missing local links")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
