# Releasing

Publishing needs the repository owner's accounts. Nothing here can be done from CI or by an agent without them. The release workflow uses PyPI trusted publishing, so no API token is stored anywhere.

## One-time setup (owner)

### PyPI
1. Sign in at [pypi.org](https://pypi.org) (create an account and enable two-factor authentication if needed).
2. Open [Publishing](https://pypi.org/manage/account/publishing/) and add a **pending publisher** (this creates the project on first publish):
   - PyPI project name: `isomorph`
   - Owner: `kunalmalvi`
   - Repository name: `isomorph`
   - Workflow name: `release.yml`
   - Environment name: `pypi`
3. Check first that the name `isomorph` is not taken on PyPI. If it is, change `name` in `pyproject.toml`, the `url` in `.github/workflows/release.yml` and the pending publisher to a free name.

### GitHub
1. Settings, Environments, New environment, named `pypi`. Optionally add yourself as a required reviewer so each publish needs your approval.
2. Settings, Pages, Build and deployment, Source: **GitHub Actions**.
3. The Pages workflow (`.github/workflows/pages.yml`) runs on pushes to `main` that touch `docs/demo/`, or manually from the Actions tab. The page then appears at `https://kunalmalvi.github.io/isomorph/`.

## Each release (owner)

1. Pick the version `X.Y.Z`. Edit `version` in `pyproject.toml` and `__version__` in `backend/isomorph_app/__init__.py` (the two must agree).
2. In `CHANGELOG.md`, rename `[Unreleased]` content into a `[X.Y.Z] - YYYY-MM-DD` section and leave an empty `[Unreleased]` above it. Update the version sentence at the top.
3. Rebuild generated files and check: `make test`, `make check`, `python3 scripts/build_demo_page.py` (commit any change to `docs/demo/index.html`).
4. Check the wheel locally: `python3 -m pip wheel --no-deps --no-build-isolation -w /tmp/wheel .`, then install it into a fresh venv and run `isomorph doctor` from another directory (`backend/tests/platform/test_wheel_install.py` does the same).
5. Commit and merge to `main`.
6. Tag and push the tag:
   ```
   git tag vX.Y.Z
   git push origin vX.Y.Z
   ```
7. Watch the **Release** workflow in the Actions tab. The `build` job fails if the tagged commit is not on main or the tag does not match `pyproject.toml`. The `publish` job uses the `pypi` environment (approve it if you set reviewers) and uploads to PyPI.
8. Verify: `pip install isomorph==X.Y.Z` in a clean venv, then `isomorph doctor`.
9. Optionally create a GitHub release from the tag and paste the CHANGELOG section. Post `docs/launch-post.md` only after re-running the numbers in it.

## If a release fails

A published PyPI version can never be replaced. If the build or smoke test fails, fix and tag the next patch version. Delete the bad tag with `git push origin :refs/tags/vX.Y.Z` only if nothing was uploaded.

## What the wheel contains

`setup.py` copies `domains`, `mechanisms`, `seed_knowledge`, `demo` and `benchmark_problems/benchmarks.json` from `data/` into `knowledge_base/_data/` at build time (the copy is not committed). The held-out and validation files are left out of the wheel and sdist. A checkout or editable install still reads `data/` directly, and `ISOMORPH_DATA_DIR` overrides both.
