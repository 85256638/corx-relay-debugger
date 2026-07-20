# Repository delivery rules

These instructions apply to every file in this repository.

## Required versioned delivery

- Every batch of changes intended for delivery must increase the project
  version. Source, UI, tests, documentation, packaging and CI changes all
  count as delivery changes.
- Every delivered version must include a matching Ubuntu 20.04 `amd64`
  `.deb` package. Do not report a delivery as complete until the package and
  its SHA-256 file have been generated and verified.
- Never rebuild or replace assets under an already published version. Make a
  new patch, minor or major release instead.
- The Git tag must be exactly `v<project-version>`. The application version,
  About dialog, README version, first CHANGELOG section, portable archive,
  source archive and Debian package metadata must all describe that same
  project version. The Debian revision suffix (currently `-1`) is packaging
  metadata and is not part of the application version.
- Build Linux release binaries inside an Ubuntu 20.04 userland so they retain
  the glibc 2.31 compatibility baseline. A newer GitHub-hosted runner is
  acceptable only when the build job itself runs in an `ubuntu:20.04`
  container.

## Required checks

Before handing off a delivery, run the relevant regression tests plus:

```bash
python3 tools/project_version.py
python3 -m unittest tests.test_release_metadata -v
bash tests/test_ubuntu_dependency_scripts.sh
bash scripts/build_linux_portable.sh
CORX_PORTABLE_DIR="$PWD/dist/corx-relay-debugger" bash scripts/build_deb.sh
```

On a Linux development host, also run `bash tests/test_deb_packaging.sh`.
Inspect the package metadata and verify every generated `.sha256` file.
Release tags additionally require the clean Ubuntu 20.04 installation and
XCB/Xvfb smoke test in `.github/workflows/package.yml`.

## Repository safety

- Do not commit generated `dist/` artifacts. Publish them as GitHub Actions
  artifacts or GitHub Release assets.
- Keep the public repository anonymized. Never add site names, production IP
  addresses, credentials, private logs or screenshots containing field data.
- Use the official Python Package Index for release builds. Keep third-party
  license texts and notices in binary distributions.

The complete release procedure is documented in `RELEASING.md`.
