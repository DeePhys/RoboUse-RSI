"""Resolve and validate visual materials referenced by RoboDojo layouts."""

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
