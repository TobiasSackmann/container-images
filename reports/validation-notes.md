# Validation of repository separation and publication

- Separate image repository: 5 tests pass (source boundaries, file/directory
  symlinks, executable permissions, workspace preservation, real Jupyter login).
- Remaining application repository: 16 tests pass; Ruff and formatting pass.
- Final image build: 18 tests and all 5 notebooks pass as UID 1000. Build logs and
  source snapshot are under ignored `.build/training-lab/`; the publication
  record contains their source hashes and the final manifest digest.
- Harbor publication: all 26 OCI blobs verified; remote manifest matches exactly.
  The existing private `homelab` project had enough room under its 20 GiB quota.
  Publishing used a temporary project-scoped pull/push robot, deleted afterward.
- Existing MLflow image: its registry digest was rechecked, and its Dockerfile,
  dependency lock and README were moved unchanged from Argo. No MLflow rollout.
- Kubernetes: an ephemeral pod with imagePullPolicy Always actually pulled the
  private image, passed CPU inference, initial workspace and provenance checks,
  and both runtime tests. The pod was deleted. Its logs/events are recorded in
  `training-lab-pull.json`.
- Helm lint, chart assertions and all 8 resource server dry-runs pass. The existing
  JupyterLab Deployment's image reference was updated after explicit user approval;
  the local GitOps values use the same published digest. The initial runtime-Secret blocker
  was resolved by the subsequent idempotent bootstrap; live readiness and kernel
  validation are now recorded in `jupyterlab-live.json`. The subsequent repository-publication step commits and pushes this prepared state.

## Findings corrected before publication

The first source snapshot lost executable permissions on `scripts/setup`; the
snapshot now preserves and records them. Source-file and source-directory symlinks
are rejected; regression checks pass. That intermediate build was not published.

The first temporary robot creation attempt received HTTP 403 because a browser
session cookie had been retained across API calls. Publication uses ordinary
stateless Basic-auth API calls instead. Harbor's CSRF/security configuration was
not changed. No robot was created by the rejected request.

Automatic approval review initially rejected a live Deployment image change
because the retained plan required consultation. After explicit user approval,
only that image reference was changed. Credentials, certificates, host services,
node registry configuration and the MLflow deployment were not modified.

Upstream TorchLens/MLflow warnings remain visible in test/build logs; the inherited
13 warnings did not cause test failures. Historical GPU/MIOpen limitations remain
in the application repository's diagnostics documentation.

## Runtime bootstrap and recovery

The application now has a non-admin MLflow account and a generated Jupyter token
stored in OpenBao. The role has only its own KV path; a foreign Harbor-path read
was denied with HTTP 403. Repeated live bootstrap runs did not rotate passwords.
Nine offline state/recovery tests pass. Deleting the generated Kubernetes Secret
was tested: ESO recreated identical values without force-sync in about two seconds,
and authenticated Jupyter access remained available. No OpenBao/PVC data was deleted.

The first readiness check observed the old Deployment progress-deadline failure
from the missing-Secret period. Once the Secret existed, only the never-ready
pending Jupyter pod was recreated to clear its kubelet mount backoff. The new pod
is Ready. Real browser/API auth, WebSocket kernel, CPU training, MLflow export and
model inference passed. Jupyter's inherited `show_banner` option warning remains
non-blocking; authentication and TLS were verified.

A full encrypted OpenBao snapshot export was initially held by automatic review
pending explicit user consent to its scope and destination. After that consent,
snapshots were saved mode 0600 to the existing Git-ignored private recovery folder
on the Tower, including a snapshot after the new KV record was created. No snapshot,
unseal key or credential value is committed. A destructive full-cluster restore
was not performed on the production cluster.
