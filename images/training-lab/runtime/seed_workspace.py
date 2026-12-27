"""Seed a new PVC once without replacing edited notebooks on subsequent starts."""

import os
import shutil
from pathlib import Path


def seed(source, destination):
    source, destination = Path(source), Path(destination)
    if destination.exists():
        return False
    temporary = destination.with_name(destination.name + ".initializing")
    if temporary.exists():
        shutil.rmtree(temporary)
    shutil.copytree(
        source,
        temporary,
        ignore=shutil.ignore_patterns(
            ".git", ".venv*", "runs", "data", "__pycache__", "*.egg-info", "build", "dist"
        ),
    )
    temporary.rename(destination)
    return True


if __name__ == "__main__":
    root = Path(os.environ.get("JUPYTER_WORK_DIR", "/home/jovyan/work"))
    root.mkdir(parents=True, exist_ok=True)
    seed("/opt/training-lab", root / "pytorch-tests")
