# MLflow runtime

The Community Charts chart is retained. Its bundled third-party image was behind MLflow 3.18.1; the official image lacks the PostgreSQL driver and basic-auth extras needed by this deployment.

`Dockerfile` uses the official `ghcr.io/mlflow/mlflow:v3.18.1` image pinned by digest and adds only three hash-pinned runtime packages. Dependency validation (`pip check`) and import checks run during the build. The runtime uses UID/GID 1001 to match the chart.

Published image:

```text
harbor.sackmann.local/homelab/mlflow:3.18.1-1
sha256:9f9b16bd6606bcc2ea67252eed2e4ce9c860e7ac5a7662a0bf220b85473165d6
```

The initial build used official checksum-verified BuildKit/rootlesskit binaries as an unprivileged user with normal process isolation. A temporary project-scoped push robot was revoked immediately after publication; it is not the node's pull account. The application pins the resulting digest.

A standard build environment with trusted Harbor CA and a project-scoped push login can reproduce the recipe:

```sh
docker buildx build --platform linux/amd64 \
  --tag harbor.sackmann.local/homelab/mlflow:3.18.1-1 \
  --push images/mlflow
```

Use a new tag for future changes, verify the upstream base and dependency hashes, then update both `image` and `initImages.mlflowDbMigration` in the Application to the same digest. The chart otherwise uses its older bundled application image for migrations, which cannot read schemas upgraded by the newer server. Do not add credentials to Dockerfiles, build arguments or Git. Image publication is a build step; Argo CD deploys the published immutable artifact.
