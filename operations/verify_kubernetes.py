"""Verify a real authenticated image pull and runtime in an ephemeral lab pod."""

import argparse
import json
import secrets
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--namespace", default="mlflow")
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    build = json.loads((ROOT / "reports/training-lab.json").read_text())
    if not build.get("published") or build["registry_digest"] != build["manifest_digest"]:
        raise RuntimeError("Publish and verify the image before testing Kubernetes pulls")
    image = build["image"] + "@" + build["registry_digest"]
    name = "training-lab-registry-check-" + secrets.token_hex(4)
    check = """python /opt/image/runtime/seed_workspace.py
python - <<'CHECK'
import json, os, torch
from pathlib import Path
from training_lab.models import VARIANTS, build_model
assert not torch.cuda.is_available()
with torch.inference_mode():
    assert build_model(VARIANTS['residual_cnn'])(torch.zeros(2, 1, 28, 28)).shape == (2, 10)
manifest = json.loads(Path('/opt/image/source-manifest.json').read_text())
assert manifest['content_sha256'] == os.environ['EXPECTED_SOURCE_SHA256']
assert Path('/home/jovyan/work/pytorch-tests/notebooks/05-character-language-models.ipynb').is_file()
print('PASS: CPU forward, source provenance and initial workspace', flush=True)
CHECK
python -m pytest -q -o cache_dir=/tmp/pytest-cache /opt/image/tests
"""
    manifest = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {
            "name": name,
            "namespace": args.namespace,
            "labels": {"app": "training-lab-image-check"},
        },
        "spec": {
            "restartPolicy": "Never",
            "activeDeadlineSeconds": args.timeout,
            "automountServiceAccountToken": False,
            "nodeSelector": {"kubernetes.io/arch": "amd64"},
            "securityContext": {
                "runAsNonRoot": True,
                "runAsUser": 1000,
                "runAsGroup": 1000,
                "fsGroup": 1000,
                "seccompProfile": {"type": "RuntimeDefault"},
            },
            "containers": [
                {
                    "name": "verify",
                    "image": image,
                    "imagePullPolicy": "Always",
                    "command": ["sh", "-ec", check],
                    "securityContext": {
                        "readOnlyRootFilesystem": True,
                        "allowPrivilegeEscalation": False,
                        "capabilities": {"drop": ["ALL"]},
                    },
                    "env": [
                        {"name": "PYTHONPATH", "value": "/opt/image/runtime"},
                        {
                            "name": "EXPECTED_SOURCE_SHA256",
                            "value": build["training_source_sha256"],
                        },
                    ],
                    "resources": {
                        "requests": {"cpu": "100m", "memory": "256Mi"},
                        "limits": {"cpu": "1", "memory": "1Gi"},
                    },
                    "volumeMounts": [
                        {"name": "work", "mountPath": "/home/jovyan/work"},
                        {"name": "home", "mountPath": "/home/jovyan"},
                        {"name": "tmp", "mountPath": "/tmp"},
                    ],
                }
            ],
            "volumes": [
                {"name": "work", "emptyDir": {}},
                {"name": "home", "emptyDir": {}},
                {"name": "tmp", "emptyDir": {}},
            ],
        },
    }
    base = ["kubectl", "--namespace", args.namespace]
    created = False
    try:
        subprocess.run(
            base + ["create", "-f", "-"], input=json.dumps(manifest), text=True, check=True
        )
        created = True
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            pod = json.loads(
                subprocess.check_output(base + ["get", "pod", name, "-o", "json"], text=True)
            )
            if pod["status"]["phase"] in {"Succeeded", "Failed"}:
                break
            time.sleep(2)
        else:
            raise TimeoutError("Image pull/runtime verification timed out")
        logs = subprocess.run(base + ["logs", name], capture_output=True, text=True, check=False)
        events = json.loads(
            subprocess.check_output(
                base
                + [
                    "get",
                    "events",
                    "--field-selector",
                    f"involvedObject.name={name}",
                    "-o",
                    "json",
                ],
                text=True,
            )
        )
        statuses = pod["status"].get("containerStatuses", [])
        report = {
            "image": image,
            "namespace": args.namespace,
            "pod": name,
            "node": pod["spec"].get("nodeName"),
            "phase": pod["status"]["phase"],
            "image_pull_policy": "Always",
            "uses_existing_node_registry_credentials": True,
            "image_ids": [s.get("imageID") for s in statuses],
            "exit_codes": [
                s.get("state", {}).get("terminated", {}).get("exitCode") for s in statuses
            ],
            "logs": logs.stdout,
            "events": [
                {"reason": e.get("reason"), "message": e.get("message")}
                for e in events.get("items", [])
            ],
            "production_workload_changed": False,
            "temporary_pod_deleted": False,
        }
        (ROOT / "reports/training-lab-pull.json").write_text(json.dumps(report, indent=2) + "\n")
        if report["phase"] != "Succeeded":
            raise RuntimeError(
                "Image verification pod failed; inspect reports/training-lab-pull.json"
            )
        print(
            json.dumps({"phase": report["phase"], "image": image, "node": report["node"]}),
            flush=True,
        )
    finally:
        if created:
            subprocess.run(
                base + ["delete", "pod", name, "--wait=true", "--timeout=30s"], check=True
            )
            path = ROOT / "reports/training-lab-pull.json"
            if path.exists():
                report = json.loads(path.read_text())
                if report["pod"] == name:
                    report["temporary_pod_deleted"] = True
                    path.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
