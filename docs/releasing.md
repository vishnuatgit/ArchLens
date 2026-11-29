# Releasing

Owner-only steps for the first release (v1.1.0), which publishes the PyPI package `archlens-cli` and lists the Action on the GitHub Marketplace. Releases after that need only step 3.

The workflow `.github/workflows/release.yml` does the rest when a release is published: it checks that the tag matches the version in `pyproject.toml`, builds the package, publishes it to PyPI with Trusted Publishing (no token is stored) and moves the `v1` tag to the released commit.

1. **PyPI, once.** On pypi.org, sign in, then Your projects > Publishing > "Add a new pending publisher": project name `archlens-cli`, owner `vishnuatgit`, repository `ArchLens`, workflow `release.yml`, environment `pypi`.
2. **GitHub, once.** Repository Settings > Environments > New environment, named `pypi` (optionally require yourself as a reviewer).
3. **Release.** Releases > Draft a new release: new tag `v1.1.0` on `main` (the tag must equal `v` plus the version in `pyproject.toml`). Tick "Publish this Action to the GitHub Marketplace" (the first time this needs two-factor authentication and accepting the Marketplace Developer Agreement), choose a primary category (for example Code quality) and optionally a second, then Publish release.
4. **Verify.** The Release workflow run is green; https://pypi.org/project/archlens-cli/ shows 1.1.0; `pipx install archlens-cli && archlens --version` prints `archlens 1.1.0`; the Marketplace page appears at github.com/marketplace/actions/ (search "ArchLens"); `git ls-remote --tags origin v1` shows the `v1` tag at the release commit.

If Marketplace says the name is taken, rename the Action in `action.yml` (for example "ArchLens repository health") and release again. If the `v1` tag step fails, move it by hand: `git tag -f v1 v1.1.0 && git push -f origin v1`.
