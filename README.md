# Homelab container images

Image definitions, runtime configuration, build tooling and publishing records for
private Harbor images. Application source stays in its own repository; Kubernetes
resources stay in `argocd-app`.

| Image | Source | Purpose |
|---|---|---|
| `harbor.sackmann.local/homelab/mlflow` | `images/mlflow/` | Existing MLflow server runtime, source migrated unchanged |
| `harbor.sackmann.local/homelab/training-lab` | `../pytorch-tests` | CPU JupyterLab, PyTorch notebooks and MLflow analysis |

`homelab` is an existing private Harbor project. It has a 20 GiB quota and is not a
proxy-cache project. The training image is intended for `linux/amd64`, UID/GID 1000.
GPU/ROCm training remains in the Tower environment, outside this image.

## Layout

```text
images/training-lab/Dockerfile       image definition
images/training-lab/runtime/         Jupyter configuration and PVC initialization
images/training-lab/tests/           actual Jupyter login and PVC preservation tests
scripts/build.py                    temporary rootless BuildKit builder
scripts/publish.py                  publish OCI layout and verify registry digest
tests/                              application-snapshot boundary tests
reports/training-lab.json            current build and publication record
reports/training-lab-pull.json       Kubernetes pull verification record
reports/training-lab-consumer.json   approved live Deployment image update
operations/verify_kubernetes.py      ephemeral registry/runtime verification
reports/history/                    earlier image evidence
```

Python package code, notebooks, dataset handling and pinned Python dependency
lists belong to `pytorch-tests`. They are **not duplicated or vendored in Git here**.
The build creates a bounded snapshot under ignored `.build/training-lab/source`.
It records per-file SHA256 hashes, an aggregate hash and the application's Git
commit/dirty flag in `/opt/image/source-manifest.json` inside the image. A dirty
working tree is recorded explicitly; its base Git commit alone cannot reproduce it.
The source files themselves are also present in `/opt/training-lab` in the image.

Only declared source directories and metadata files enter the build. Git internals,
venvs, `.env`, downloaded datasets, runs, caches and key files are excluded. The
Dockerfile uses a separate named BuildKit context for this snapshot.

## Build and validate

Use Python 3.13 or newer. The existing sibling project venv supplies pytest and
Ruff locally; they are development tools, not copied from the host into the image.

```bash
../pytorch-tests/.venv/bin/python -m pytest -q
../pytorch-tests/.venv/bin/ruff check scripts tests images operations
../pytorch-tests/.venv/bin/ruff format --check scripts tests images operations
python3 scripts/build.py --source ../pytorch-tests
```

The builder requires `rootlesskit`, `buildkitd`, `buildctl`, `buildkit-runc`,
`newuidmap` and `newgidmap` on PATH. The already verified local tools are under
`/tmp/training-lab-build-tools`; those temporary paths are not permanent installs:

```bash
export PATH="/tmp/training-lab-build-tools/buildkit/bin:/tmp/training-lab-build-tools/rootlesskit:$PATH"
python3 scripts/build.py --source ../pytorch-tests
```

It launches a temporary unprivileged builder with normal OCI process isolation,
reuses ignored `.buildkit/state`, exports `.build/training-lab/training-lab.oci.tar`
and stops the builder. No Docker daemon, system service or host configuration is
installed or changed. The Dockerfile runs `pip check`, imports, the application and runtime test suites,
and all five notebooks as UID 1000. Build test runs and datasets
are removed or held in a BuildKit cache mount, never shipped as user workspace data.
Pinned Python/base-image versions are retained; Debian apt packages are not pinned
to a historical snapshot, so deployments use the final **manifest digest**.

## Publish to Harbor

Publishing is a separate, explicit command. Supply credentials using Crane's
standard Docker configuration outside this repository. Prefer a project-scoped
robot with `pull` and `push` for ongoing automation; K3s keeps its separate existing
read-only account. Do not put credentials in Git, command arguments or build args.

```bash
# `crane auth login` supports --password-stdin; use your normal secret workflow.
python3 scripts/publish.py --tag 0.1.0-1
```

The script verifies every OCI blob, refuses an existing release tag with a different
digest, pushes the OCI layout, checks Harbor's manifest digest against the tested
archive and checks its non-root/CPU configuration. It updates the publication
record only after verification. Use a new release tag for a new build; no `latest`
tag is used. TLS verification stays enabled, using the existing trusted homelab CA.
For Crane, `SSL_CERT_FILE` may point to the existing combined CA bundle; this does
not change host trust or certificates.

## Kubernetes consumer

`argocd-app/workloads/jupyterlab/values.yaml` references the published image as
`harbor.sackmann.local/homelab/training-lab@sha256:...`. The K3s node already has
verified Harbor CA trust and the `robot$k3s-cache-pull` identity, which can pull from
`homelab`. No push/admin credential belongs in the Jupyter pod. No K3s restart is
required for another image in the already-authorized project.

An ephemeral pod with `imagePullPolicy: Always` verifies the registry pull and CPU
forward pass independently of a full Jupyter deployment. The main Jupyter rollout
continues to require its runtime MLflow/Jupyter secret and the manual Argo sync.
Existing PVC notebooks are never overwritten by an image upgrade.

The existing MLflow Dockerfile and hash-pinned runtime dependencies were moved
unchanged from `argocd-app/images/mlflow` into `images/mlflow` here. Its already
published digest remains pinned for both the MLflow server and its DB migration
container. The existing server does not need a rollout for this source-file move.
See `images/mlflow/README.md` and `reports/mlflow.json` for its separate recipe and
registry verification.

## Current publication and consumer state

`training-lab:0.1.0-1` is published privately in Harbor `homelab`; its manifest
matches the tested OCI archive. An actual K3s `Always` pull on `selfhosting-server`
succeeded, followed by CPU inference, provenance/workspace checks and both runtime
tests (including a real authenticated Jupyter server). The temporary pod was deleted.
The project-scoped publishing robot was revoked; node pull permissions are unchanged.

The existing `mlflow/jupyterlab` Deployment uses this published digest and is now
Ready. Its runtime Secret is created by the idempotent, narrowly scoped bootstrap
in `argocd-app/workloads/jupyterlab` and synchronized by ESO. The initial creation,
repeated no-op runs, real Secret deletion/recreation, HTTPS login and actual
WebSocket-kernel CPU training/model export have been verified. See
`reports/jupyterlab-live.json`, `jupyterlab-recovery.json` and
`jupyterlab-bootstrap-security.json`.

```bash
../pytorch-tests/.venv/bin/python operations/verify_jupyterlab.py
```

This explicit live verification creates one small MNIST run in MLflow and closes
its test kernel afterward. It requires operator access to the runtime Kubernetes
Secret; credentials are held in memory and never logged. It is not a periodic
production training job.

The bootstrap generation and recovery logic belongs to `argocd-app`; off-cluster
role setup/snapshots belong to `proxmox-k3s/setup/openbao/configure-jupyterlab.py`.
Existing credential values and the current PKI are retained. Full cluster/secret-
store loss still requires external backups and the original unseal material.

## Harbor vulnerability reports

Trivy scan-on-push is enabled for all Harbor projects, with a daily global rescan.
The currently published training-lab and MLflow digests have successful Trivy
reports. The first report flags 4 Critical / 122 High findings in training-lab and
69 High findings in MLflow. The scanning policy and exact digest/report summary
are maintained in `argocd-app/docs/harbor-scanning.md` and
`harbor-scanning-validation.json`. These findings have not been remediated by
merely activating the scanner; a subsequent image update needs its own validation.
