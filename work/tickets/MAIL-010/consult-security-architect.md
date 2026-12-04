# Consult: security-architect — MAIL-010 (2026-12-04, read-only)

## Findings
- `ci.yml` uses tag-only `actions/checkout@v4` (x2) and `astral-sh/setup-uv@v5`, with no uv `version:`. CI runs the latest uv, while the image uses `uv:0.5`, so they drift.
- `Dockerfile:1,3` uses floating tags. `useradd appuser` / `USER appuser` is not numeric.
- There is no `.github/dependabot.yml`. `risk-tier.yml` (kit) is unpinned too. It is out of scope, so it needs a `debt` issue against the spaceM kit.

## Recommendations
1. **Get action SHAs reproducibly** (AC1): `git ls-remote https://github.com/actions/checkout 'refs/tags/v4.2.2*'`. Use the peeled `^{}` line when the tag is annotated; otherwise you get the tag-object SHA. Pin the exact release (`@<40-char sha> # v4.2.2`), never the major tag. Record the commands and their output in the impl-log so a reviewer can re-run them.
2. **Get image digests reproducibly** (AC2): `docker buildx imagetools inspect <image:tag>` (or `crane digest`) gives the multi-arch **index** digest. Use that, not a per-platform digest, so arm64 builds still work. Pin full tags: `python:3.12.<x>-slim-bookworm@sha256:…` and `ghcr.io/astral-sh/uv:0.5.<x>@sha256:…`. ghcr.io is blocked locally, so take the digests from a CI step or from Ming's machine. Do not guess them.
3. **Keep uv aligned** (scope bullet 2): set the same patch version in setup-uv `version: "0.5.<x>"` and in the Dockerfile tag. Dependabot bumps the two in separate PRs (different ecosystems), so add a cheap CI guard. It greps both versions and fails if they differ. Optionally add `[tool.uv] required-version` in `pyproject.toml` as a third tripwire.
4. **Dependabot shape** (AC5): use `version: 2` with three entries:
   - `github-actions` for `/`
   - `docker` for `/`
   - `uv` for `/` (native ecosystem, reads `uv.lock`; do not use `pip`)

   Run each weekly, with `groups` (minor+patch) to cut PR volume and `cooldown: default-days: 7` so a freshly compromised release has time to be caught.
5. **UID** (AC4): `useradd --create-home --no-log-init --uid 10001 --user-group appuser` and `USER 10001:10001`. Leave `/app` root-owned, so the app cannot write it. In the `docker` job, assert `docker run --rm --entrypoint id mail-service:ci -u` = `10001`.
6. Add `persist-credentials: false` to both checkouts. Keep `permissions: contents: read`.

## Risks
- Every Dependabot PR touches a High path (workflows/Dockerfile), so each one needs a review from Ming. Grouping limits this, but review fatigue is the real risk.
- A digest pin freezes base-image CVE fixes until the Dependabot PR is merged. Weekly is the floor.
- A wrong SHA (tag object instead of commit) fails loudly. A spoofed fork SHA does not fail, so verify that the SHA belongs to the upstream repo.

## Open questions (defaults)
1. Should uv move off 0.5 (old) now? **Default: no.** Use the latest 0.5.x patch here and open a separate ticket for the uv upgrade, because lockfile compatibility needs testing.
2. Should setup-uv `checksum:` be added? **Default: no.** The SHA-pinned action plus the exact version is enough for P2.
3. Should MAIL-001b use the same rules (SHA + version comment, `persist-credentials: false`, least-privilege `permissions`)? **Default: yes.** The `github-actions` Dependabot entry covers `release.yml` automatically.
