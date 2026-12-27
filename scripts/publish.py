"""Publish the tested OCI layout and verify Harbor preserves the manifest digest.

Uses Crane and its standard external Docker credential configuration. No passwords
are accepted as command arguments, written into this repository, or logged.
"""

import argparse
import hashlib
import json
import os
import subprocess
import tarfile
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def publish(tag):
    report_path = REPOSITORY / "reports/training-lab.json"
    report = json.loads(report_path.read_text())
    archive = REPOSITORY / report["archive"]
    reference = report["image"] + ":" + tag
    # Refuse to overwrite a different release tag; OCI digests remain the deployment identity.
    existing = subprocess.run(
        ["crane", "digest", reference], check=False, capture_output=True, text=True
    )
    if existing.returncode == 0 and existing.stdout.strip() != report["manifest_digest"]:
        raise RuntimeError("Release tag already points to another digest; choose a new tag")
    if existing.returncode != 0 and not any(
        s in existing.stderr for s in ["MANIFEST_UNKNOWN", "NAME_UNKNOWN", "404"]
    ):
        raise RuntimeError(
            "Cannot verify release tag; check registry connection and authentication"
        )
    with tempfile.TemporaryDirectory(
        prefix="homelab-oci-layout-", dir=REPOSITORY / ".build"
    ) as temporary:
        layout = Path(temporary)
        with tarfile.open(archive) as tar:
            # BuildKit's OCI exporter emits only ordinary directories/files.
            for member in tar.getmembers():
                if member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
                    raise ValueError("Unexpected archive member type")
            tar.extractall(layout, filter="data")
        index = json.loads((layout / "index.json").read_text())
        assert len(index["manifests"]) == 1
        assert index["manifests"][0]["digest"] == report["manifest_digest"]
        verified = 0
        for path in (layout / "blobs/sha256").iterdir():
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != path.name:
                    raise ValueError("OCI blob digest mismatch")
            verified += 1
        subprocess.run(["crane", "push", str(layout), reference], check=True)
    remote = subprocess.check_output(["crane", "digest", reference], text=True).strip()
    if remote != report["manifest_digest"]:
        raise RuntimeError("Registry digest differs from tested image")
    config = json.loads(
        subprocess.check_output(["crane", "config", report["image"] + "@" + remote], text=True)
    )
    assert config["config"]["User"] == "1000:1000"
    assert "TRAINING_DEVICE=cpu" in config["config"]["Env"]
    report.update(
        {
            "published": True,
            "release_tag": tag,
            "registry_digest": remote,
            "verified_oci_blobs": verified,
            "tls_verification": True,
        }
    )
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"published": reference, "digest": remote}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True, help="New immutable release tag, e.g. 0.1.0-1")
    args = parser.parse_args()
    if not args.tag or "/" in args.tag or ":" in args.tag:
        parser.error("Expected a tag without repository or registry components")
    os.umask(0o077)
    publish(args.tag)


if __name__ == "__main__":
    main()
