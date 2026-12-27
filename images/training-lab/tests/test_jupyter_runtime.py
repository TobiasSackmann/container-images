import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

import requests


def test_jupyter_requires_token(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    token = secrets.token_urlsafe(32)
    env = {
        **os.environ,
        "JUPYTER_TOKEN": token,
        "JUPYTER_WORK_DIR": str(tmp_path),
        "JUPYTER_RUNTIME_DIR": str(tmp_path / "runtime"),
    }
    config = Path(__file__).resolve().parents[1] / "runtime/jupyter_server_config.py"
    with (tmp_path / "server.log").open("w") as log:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "jupyterlab",
                "--config",
                str(config),
                "--ServerApp.ip=127.0.0.1",
                f"--ServerApp.port={port}",
            ],
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            url = f"http://127.0.0.1:{port}/api/status"
            for _ in range(100):
                if process.poll() is not None:
                    raise AssertionError("Jupyter exited before readiness")
                try:
                    response = requests.get(url, timeout=1)
                    if response.status_code == 403:
                        break
                except requests.ConnectionError:
                    pass
                time.sleep(0.1)
            else:
                raise AssertionError("Jupyter not ready")
            assert response.status_code == 403
            authenticated = requests.get(
                url, headers={"Authorization": f"token {token}"}, timeout=5
            )
            assert authenticated.status_code == 200
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
