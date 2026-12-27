"""Verify live HTTPS, token authentication, WebSocket kernel and MLflow CPU training.

Reads the token in memory from the runtime Secret; never prints its values.
"""

import base64
import json
import ssl
import subprocess
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import requests
import websocket


def main():
    root = Path(__file__).resolve().parents[1]
    secret = json.loads(
        subprocess.check_output(
            ["kubectl", "get", "secret", "jupyterlab-runtime", "-n", "mlflow", "-o", "json"]
        )
    )
    values = {k: base64.b64decode(v).decode() for k, v in secret["data"].items()}
    base = "https://jupyterlab.sackmann.local"
    s = requests.Session()
    s.verify = "/etc/ssl/certs/ca-certificates.crt"
    r = s.get(base + "/api/status", timeout=20)
    assert r.status_code in (401, 403), r.status_code
    unauth = r.status_code
    s.headers["Authorization"] = "token " + values["JUPYTER_TOKEN"]
    r = s.get(base + "/api/status", timeout=20)
    r.raise_for_status()
    r = s.get(base + "/lab", timeout=20)
    r.raise_for_status()
    r = s.post(base + "/api/kernels", json={"name": "python3"}, timeout=30)
    r.raise_for_status()
    kernel = r.json()["id"]
    ctx = ssl.create_default_context(cafile="/etc/ssl/certs/ca-certificates.crt")
    session = uuid.uuid4().hex
    msgid = uuid.uuid4().hex
    ws = None
    code = """import json, os, torch, mlflow
    from training_lab.experiment import RunConfig, run_experiment
    assert not torch.cuda.is_available()
    experiments = mlflow.MlflowClient().search_experiments(max_results=20)
    result = run_experiment(RunConfig(variant="residual_mlp", epochs=1, train_samples=128,
        val_samples=32, probe_samples=16, optimizer="adamw", weight_decay=0.01,
        scheduler="cosine", gradient_clip_norm=1.0, representations=False,
        experiment="jupyterlab-runtime-validation"))
    assert result["checkpoint_roundtrip"] and result["cpu_mlflow_inference_match"]
    print("JUPYTER_VALIDATION=" + json.dumps({"device":"cpu", "mlflow_user":os.environ["MLFLOW_TRACKING_USERNAME"],
        "visible_experiments":len(experiments), "run_id":result["run_id"],
        "mlflow_model_uri":result["mlflow_model_uri"], "checkpoint_roundtrip":True,
        "native_mlflow_inference":True, "validation_accuracy":result["history"][-1]["accuracy"]}))
    """
    try:
        ws = websocket.create_connection(
            base.replace("https://", "wss://")
            + f"/api/kernels/{kernel}/channels?session_id={session}",
            header=["Authorization: token " + values["JUPYTER_TOKEN"]],
            origin=base,
            sslopt={"context": ctx},
            timeout=300,
        )
        ws.send(
            json.dumps(
                {
                    "header": {
                        "msg_id": msgid,
                        "username": "validation",
                        "session": session,
                        "date": datetime.now(UTC).isoformat(),
                        "msg_type": "execute_request",
                        "version": "5.3",
                    },
                    "parent_header": {},
                    "metadata": {},
                    "content": {
                        "code": code,
                        "silent": False,
                        "store_history": False,
                        "user_expressions": {},
                        "allow_stdin": False,
                        "stop_on_error": True,
                    },
                    "channel": "shell",
                    "buffers": [],
                }
            )
        )
        lines = []
        errors = []
        started = time.monotonic()
        while time.monotonic() - started < 300:
            message = json.loads(ws.recv())
            if message.get("parent_header", {}).get("msg_id") != msgid:
                continue
            kind = message["header"]["msg_type"]
            content = message["content"]
            if kind == "stream":
                lines.extend(content.get("text", "").splitlines())
            if kind == "error":
                errors.append({"name": content.get("ename"), "message": content.get("evalue")})
            if kind == "status" and content.get("execution_state") == "idle":
                break
        if errors:
            raise RuntimeError("Kernel validation failed: " + json.dumps(errors))
        result = json.loads(
            next(line.split("=", 1)[1] for line in lines if line.startswith("JUPYTER_VALIDATION="))
        )
        report = {
            "checked_at_utc": datetime.now(UTC).isoformat(),
            "url": base,
            "unauthenticated_status": unauth,
            "authenticated_status": 200,
            "lab_page_status": 200,
            "websocket_kernel_execution": True,
            "tls_verified": True,
            "token_logged": False,
            "kernel_result": result,
        }
        (root / "reports/jupyterlab-live.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report), flush=True)
    finally:
        if ws:
            ws.close()
        r = s.delete(base + "/api/kernels/" + kernel, timeout=20)
        r.raise_for_status()


if __name__ == "__main__":
    main()
