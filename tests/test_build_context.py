import json

import pytest
from build import snapshot


def app_source(path):
    for name in ["src", "notebooks", "docs", "scripts", "tests"]:
        (path / name).mkdir(parents=True)
    for name in ["pyproject.toml", "README.md", "requirements-cpu.txt", "requirements-common.lock"]:
        (path / name).write_text("application input")
    return path


def test_snapshot_is_bounded_and_content_addressed(tmp_path):
    source = app_source(tmp_path / "app")
    (source / ".env").write_text("secret")
    (source / "notebooks/data").mkdir()
    (source / "notebooks/data/dataset.bin").write_bytes(b"not source")
    (source / "src/model.py").write_text("model = 1")
    (source / "docs/private.key").write_text("not an image input")
    setup = source / "scripts/setup"
    setup.write_text("#!/bin/sh\nexit 0\n")
    setup.chmod(0o755)
    first = snapshot(source, tmp_path / "first")
    assert (tmp_path / "first/scripts/setup").stat().st_mode & 0o111
    assert "scripts/setup" in first["executable_files"]
    assert not (tmp_path / "first/.env").exists()
    assert not (tmp_path / "first/notebooks/data").exists()
    assert not (tmp_path / "first/docs/private.key").exists()
    assert json.loads((tmp_path / "first/source-manifest.json").read_text()) == first
    assert first["content_sha256"] == snapshot(source, tmp_path / "second")["content_sha256"]
    (source / "src/model.py").write_text("model = 2")
    assert first["content_sha256"] != snapshot(source, tmp_path / "third")["content_sha256"]


@pytest.mark.parametrize("directory", [False, True])
def test_snapshot_rejects_source_symlink(tmp_path, directory):
    source = app_source(tmp_path / "app")
    outside = tmp_path / "outside"
    if directory:
        outside.mkdir()
        (outside / "private.py").write_text("private")
        (source / "src").rmdir()
        (source / "src").symlink_to(outside, target_is_directory=True)
    else:
        outside.write_text("private")
        (source / "src/link.py").symlink_to(outside)
    with pytest.raises(ValueError, match="Symlink"):
        snapshot(source, tmp_path / "snapshot")
