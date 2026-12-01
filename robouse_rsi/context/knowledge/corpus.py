"""Import validated corpus snapshots."""

import shutil
from pathlib import Path

from robouse_rsi.context.memory.storage.corpus import ExperienceCorpus


def import_corpus(source, destination):
    source = ExperienceCorpus(source)
    snapshot = source.snapshot()
    destination = Path(destination).resolve()
    if destination.exists() or destination.is_relative_to(source.root):
        raise ValueError("Import requires a new directory outside the source corpus")
    # Validate input documents before copying; preserve all published bytes.
    source.entries()
    destination.mkdir(parents=True)
    for relative in snapshot["files"]:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source.path(relative), target)
    ExperienceCorpus(destination).verify(snapshot)
    return snapshot
