"""Check owned source files and report places that need a readability review."""

import argparse
import ast
import json
import subprocess
import sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTENSIONS = {".py", ".js", ".cjs", ".mjs", ".css", ".html", ".sh"}


def source_files() -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    return sorted(
        {
            ROOT / name.decode()
            for name in result.stdout.split(b"\0")
            if name
            and Path(name.decode()).suffix in EXTENSIONS
            and not name.startswith(b"third_party/")
            and (ROOT / name.decode()).is_file()
        }
    )


def python_findings(path: Path, source: str) -> dict:
    tree = ast.parse(source, filename=str(path))
    functions = [
        node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    return {
        "functions": len(functions),
        "long_functions": [
            {"name": node.name, "line": node.lineno, "lines": node.end_lineno - node.lineno + 1}
            for node in functions
            if node.end_lineno - node.lineno + 1 > 120
        ],
        "broad_exception_handlers": [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.ExceptHandler)
            and (
                node.type is None
                or isinstance(node.type, ast.Name)
                and node.type.id in {"Exception", "BaseException"}
            )
        ],
    }


def format_frontend(path: Path, source: str, *, fix: bool) -> bool:
    if path.suffix in {".js", ".cjs", ".mjs"}:
        import jsbeautifier as formatter
    else:
        import cssbeautifier as formatter
    options = formatter.default_options()
    options.indent_size = 2
    options.end_with_newline = True
    formatted = formatter.beautify(source, options)
    if source == formatted:
        return True
    if fix:
        path.write_text(formatted, encoding="utf-8")
        return True
    print(f"Needs formatting: {path.relative_to(ROOT)}")
    return False


def check(*, fix: bool, report: Path | None) -> int:
    paths = source_files()
    python_paths = [str(path) for path in paths if path.suffix == ".py"]
    commands = [
        [sys.executable, "-m", "ruff", "check", *(["--fix"] if fix else []), *python_paths],
        [sys.executable, "-m", "ruff", "format", *([] if fix else ["--check"]), *python_paths],
    ]
    commands.append(
        [sys.executable, "-m", "ruff", "check", "--select", "B023", str(ROOT / "robouse_rsi")]
    )
    statuses = [subprocess.run(command, cwd=ROOT).returncode for command in commands]
    passed = all(status == 0 for status in statuses)
    records = []
    for path in paths:
        source = path.read_text(encoding="utf-8")
        record = {
            "path": str(path.relative_to(ROOT)),
            "lines": len(source.splitlines()),
            "checks": [],
        }
        try:
            if path.suffix == ".py":
                record.update(python_findings(path, source))
                record["checks"] = ["ast", "ruff lint", "ruff format"]
            elif path.suffix in {".js", ".cjs", ".mjs", ".css"}:
                passed = format_frontend(path, source, fix=fix) and passed
                record["checks"] = ["beautifier format"]
            elif path.suffix == ".sh":
                passed = subprocess.run(["bash", "-n", str(path)]).returncode == 0 and passed
                record["checks"] = ["bash -n"]
            elif path.suffix == ".html":
                HTMLParser().feed(source)
                record["checks"] = ["html.parser"]
        except (SyntaxError, ImportError, ValueError) as exc:
            passed = False
            record["error"] = str(exc)
            print(f"{path.relative_to(ROOT)}: {exc}")
        records.append(record)
    if report is not None:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(
            json.dumps(
                {
                    "scope": "Git-owned source and new unignored source; excludes third_party",
                    "passed": passed,
                    "counts": dict(Counter(path.suffix for path in paths)),
                    "files": records,
                    "limits": "Static checks and formatting; long functions and broad handlers require review. HTML parsing is not browser validation.",
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    print(f"Checked {len(paths)} source files: {'passed' if passed else 'failed'}")
    return 0 if passed else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fix", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    return check(fix=args.fix, report=args.report)


if __name__ == "__main__":
    raise SystemExit(main())
