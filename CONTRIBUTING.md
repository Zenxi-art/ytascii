# Contributing

```bash
git clone https://github.com/Zenxi-art/ytascii.git && cd ytascii
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest
```

CI runs the tests on Linux, macOS and Windows (Python 3.9, 3.12, 3.13) for every push and pull request.

## Releasing

1. Bump `version` in `pyproject.toml` and commit.
2. Tag and publish a release:
   ```bash
   git tag v0.2.2 && git push origin v0.2.2
   gh release create v0.2.2 --generate-notes
   ```
3. Publishing the release triggers `.github/workflows/publish.yml`, which builds the package and
   uploads it to PyPI.

### One-time PyPI setup (trusted publishing, no API token needed)

1. Create an account on [pypi.org](https://pypi.org) and enable 2FA.
2. Open <https://pypi.org/manage/account/publishing/> and add a **pending publisher**:
   - PyPI project name: `yt-ascii`
   - Owner: `Zenxi-art`, repository: `ytascii`
   - Workflow name: `publish.yml`, environment: `pypi`
3. In the GitHub repo, go to Settings → Environments and create an environment named `pypi`.
