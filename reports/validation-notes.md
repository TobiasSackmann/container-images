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
  the local GitOps values use the same published digest. The missing runtime Secret
  still prevents full JupyterLab startup. The subsequent repository-publication step commits and pushes this prepared state.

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
