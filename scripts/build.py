"""Build the training-lab OCI image from a bounded, recorded application snapshot."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
IMAGE = REPOSITORY / "images/training-lab"
IGNORED = {
    ".git",
    "__pycache__",
    ".ipynb_checkpoints",
    ".pytest_cache",
    ".ruff_cache",
    "data",
    "runs",
    "mlruns",
    "build",
    "dist",
    "container-build.json",
}


def content_digest(files):
    return hashlib.sha256(
        "".join(f"{name}\0{digest}\n" for name, digest in sorted(files.items())).encode()
    ).hexdigest()


def snapshot(source, destination):
    source, destination = Path(source).resolve(), Path(destination)
    required = ["pyproject.toml", "README.md", "requirements-cpu.txt", "requirements-common.lock"]
    directories = ["src", "notebooks", "docs", "scripts", "tests"]
    for name in required + directories:
        if (source / name).is_symlink():
            raise ValueError(f"Symlink not allowed in application snapshot: {name}")
        if not (source / name).exists():
            raise ValueError(f"Missing application input: {name}")
    destination.mkdir(parents=True, exist_ok=False)
    paths = [source / name for name in required]
    paths += list(source.glob("requirements*.txt")) + list(source.glob("requirements*.lock"))
    paths += [p for name in directories for p in (source / name).rglob("*")]
    files, executable_files = {}, []
    for path in sorted(set(paths)):
        relative = path.relative_to(source)
        if any(
            part in IGNORED or part.startswith((".venv", ".env")) or part.endswith(".egg-info")
            for part in relative.parts
        ):
            continue
        if path.is_symlink():
            raise ValueError(f"Symlink not allowed in application snapshot: {relative}")
        if not path.is_file() or path.suffix in {".pyc", ".pt", ".pth", ".db", ".pem", ".key"}:
            continue
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        if target.stat().st_mode & 0o111:
            executable_files.append(relative.as_posix())
        files[relative.as_posix()] = hashlib.sha256(target.read_bytes()).hexdigest()
    commit = subprocess.run(
        ["git", "-C", str(source), "rev-parse", "HEAD"], check=False, capture_output=True, text=True
    )
    dirty = subprocess.run(
        ["git", "-C", str(source), "status", "--porcelain"],
        check=False,
        capture_output=True,
        text=True,
    )
    manifest = {
        "repository": "https://github.com/TobiasSackmann/pytorch-tests",
        "files": files,
        "content_sha256": content_digest(
            {
                name: digest + (":x" if name in executable_files else ":-")
                for name, digest in files.items()
            }
        ),
        "executable_files": sorted(executable_files),
        "git_commit": commit.stdout.strip() if commit.returncode == 0 else None,
        "git_dirty": bool(dirty.stdout.strip()) if dirty.returncode == 0 else None,
    }
    (destination / "source-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def build(source, output):
    for name in ["rootlesskit", "buildkitd", "buildctl", "newuidmap", "newgidmap"]:
        if not shutil.which(name):
            raise RuntimeError(f"Required tool missing from PATH: {name}")
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    source_path = output / "source"
    if source_path.exists():
        shutil.rmtree(source_path)
    manifest = snapshot(source, source_path)
    build_inputs = [p for p in IMAGE.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    build_inputs += sorted((REPOSITORY / "scripts").glob("*.py"))
    image_sha = content_digest(
        {
            str(p.relative_to(REPOSITORY)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in build_inputs
        }
    )
    state = REPOSITORY / ".buildkit/state"
    state.parent.mkdir(exist_ok=True, mode=0o700)
    archive = output / "training-lab.oci.tar"
    with tempfile.TemporaryDirectory(prefix="homelab-image-builder-") as temporary:
        session = Path(temporary)
        address = f"unix://{session / 'buildkit.sock'}"
        env = {**os.environ, "XDG_RUNTIME_DIR": str(session)}
        with (output / "daemon.log").open("w") as log:
            daemon = subprocess.Popen(
                [
                    "rootlesskit",
                    "--state-dir",
                    str(session / "rootlesskit"),
                    "--copy-up=/etc",
                    "--copy-up=/run",
                    "buildkitd",
                    "--root",
                    str(state),
                    "--addr",
                    address,
                    "--oci-worker-snapshotter",
                    "overlayfs",
                ],
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                for _ in range(60):
                    if daemon.poll() is not None:
                        raise RuntimeError(f"Builder stopped: see {output / 'daemon.log'}")
                    ready = subprocess.run(
                        ["buildctl", "--addr", address, "debug", "workers"],
                        check=False,
                        env=env,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    if ready.returncode == 0:
                        break
                    time.sleep(0.5)
                else:
                    raise RuntimeError("Builder readiness timeout")
                with (output / "build.log").open("w") as build_log:
                    subprocess.run(
                        [
                            "buildctl",
                            "--addr",
                            address,
                            "build",
                            "--progress=plain",
                            "--frontend=dockerfile.v0",
                            "--local",
                            f"context={IMAGE}",
                            "--local",
                            f"dockerfile={IMAGE}",
                            "--local",
                            f"training_source={source_path}",
                            "--opt",
                            "context:training_source=local:training_source",
                            "--opt",
                            "platform=linux/amd64",
                            "--opt",
                            f"build-arg:TRAINING_SOURCE_SHA256={manifest['content_sha256']}",
                            "--opt",
                            f"build-arg:IMAGE_SOURCE_SHA256={image_sha}",
                            "--output",
                            f"type=oci,dest={archive}",
                            "--metadata-file",
                            str(output / "metadata.json"),
                        ],
                        env=env,
                        stdout=build_log,
                        stderr=subprocess.STDOUT,
                        check=True,
                    )
            finally:
                daemon.terminate()
                try:
                    daemon.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    daemon.kill()
                    daemon.wait()
    os.chmod(archive, 0o600)
    metadata = json.loads((output / "metadata.json").read_text())
    build_log = (output / "build.log").read_text()
    test_result = re.search(r"(\d+) passed,", build_log)
    if test_result is None:
        raise RuntimeError("Successful build did not record pytest results")
    notebooks = re.findall(r"PASS ([\w.-]+\.ipynb)", build_log)
    report = {
        "image": "harbor.sackmann.local/homelab/training-lab",
        "manifest_digest": metadata["containerimage.digest"],
        "config_digest": metadata["containerimage.config.digest"],
        "archive": str(archive.relative_to(REPOSITORY)),
        "archive_bytes": archive.stat().st_size,
        "platform": "linux/amd64",
        "user": "1000:1000",
        "normal_oci_process_isolation": True,
        "source_manifest": str((source_path / "source-manifest.json").relative_to(REPOSITORY)),
        "training_source_sha256": manifest["content_sha256"],
        "image_source_sha256": image_sha,
        "application_git_commit": manifest["git_commit"],
        "application_git_dirty": manifest["git_dirty"],
        "container_tests_passed": int(test_result.group(1)),
        "notebooks_passed": len(notebooks),
        "notebooks": notebooks,
        "published": False,
    }
    (REPOSITORY / "reports/training-lab.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=REPOSITORY.parent / "pytorch-tests")
    parser.add_argument("--output", type=Path, default=REPOSITORY / ".build/training-lab")
    args = parser.parse_args()
    build(args.source, args.output)


if __name__ == "__main__":
    main()
