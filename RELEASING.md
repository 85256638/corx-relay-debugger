# Release process

Every delivered change to this project is a versioned release candidate and
must produce a corresponding Debian package. This applies to application,
UI, protocol, test, documentation, packaging and workflow changes.

## Version and artifact contract

The application uses stable semantic versions in `X.Y.Z` form. A release tag
is exactly `vX.Y.Z`; tags with a mismatched project version are rejected.
Published assets are immutable. If anything changes after a release, increase
the version and publish a new release instead of replacing an old asset.

For project version `X.Y.Z`, the release contains:

```text
corx-relay-debugger_X.Y.Z-1_amd64.deb
corx-relay-debugger_X.Y.Z-1_amd64.deb.sha256
CORX-Relay-Debugger-linux-x86_64-vX.Y.Z.tar.gz
CORX-Relay-Debugger-linux-x86_64-vX.Y.Z.tar.gz.sha256
CORX-Relay-Debugger-source-vX.Y.Z.zip
CORX-Relay-Debugger-source-vX.Y.Z.zip.sha256
```

`-1` is the Debian packaging revision. It is not shown in the application
version or Git tag. The current package supports Ubuntu 20.04 `amd64`; do not
rename an untested architecture build to `amd64`.

## Prepare a release candidate

1. Start from the latest clean `main` branch.
2. Choose the next semantic version. Every delivery must be greater than the
   version before it; documentation-only and CI-only deliveries are included.
3. Update every version carrier and put the matching version at the top of
   `CHANGELOG.md`. The release metadata test lists any inconsistent carrier.
4. Confirm that public defaults, documentation, screenshots and test fixtures
   contain no field names, production addresses, credentials or private logs.
5. Run the regression and release metadata tests:

   ```bash
   python3 -m pytest -q
   python3 -m unittest tests.test_release_metadata -v
   bash tests/test_ubuntu_dependency_scripts.sh
   bash tests/test_deb_packaging.sh
   ```

6. Build on Ubuntu 20.04 x86-64. Release builds must use the official PyPI
   index:

   ```bash
   export CORX_PIP_INDEX_URL=https://pypi.org/simple
   export PIP_INDEX_URL=https://pypi.org/simple
   bash scripts/build_linux_portable.sh
   CORX_PORTABLE_DIR="$PWD/dist/corx-relay-debugger" \
     bash scripts/build_deb.sh
   ```

7. Verify checksums and Debian metadata before installation:

   ```bash
   cd dist
   sha256sum -c "CORX-Relay-Debugger-linux-x86_64-vX.Y.Z.tar.gz.sha256"
   sha256sum -c "corx-relay-debugger_X.Y.Z-1_amd64.deb.sha256"
   dpkg-deb --field "corx-relay-debugger_X.Y.Z-1_amd64.deb" \
     Package Version Architecture
   ```

8. Test a clean Ubuntu 20.04 installation with APT, then start the installed
   command in an X11 desktop or under Xvfb. Installing with APT is important
   because it validates that the package declares all Qt/XCB dependencies:

   ```bash
   sudo apt-get install ./corx-relay-debugger_X.Y.Z-1_amd64.deb
   corx-relay-debugger
   ```

## GitHub automation

`.github/workflows/package.yml` is the authoritative packaging workflow:

- Every push to `main` must increase the version relative to the previous
  `main` revision. The workflow builds all six files above in an Ubuntu 20.04
  Docker container and retains them as a versioned Actions artifact.
- A manual workflow dispatch builds and validates an artifact. It creates a
  GitHub Release only when the selected ref is a valid matching version tag.
- A push of `vX.Y.Z` repeats the build from that exact commit, verifies that
  the tag matches the project version, installs the `.deb` in a fresh Ubuntu
  20.04 container, checks the Qt XCB plugin with `ldd`, and starts the GUI
  under Xvfb.
- Only after every build and clean-install check succeeds does the workflow
  create the GitHub Release and upload the `.deb`, portable archive, source
  archive and their SHA-256 files.
- The workflow refuses to overwrite an existing GitHub Release.

The outer GitHub-hosted runner may move to a newer Ubuntu version; Linux
binaries are still built and smoke-tested inside `ubuntu:20.04`, preserving
the Ubuntu 20.04/glibc 2.31 compatibility baseline.

## Publish

After the versioned delivery commit has passed the `main` workflows, create
and push an annotated tag on that exact commit:

```bash
git tag -a vX.Y.Z -m "Release vX.Y.Z"
git push origin vX.Y.Z
```

Watch the `package` workflow through its clean-install job. After it succeeds,
verify the public Release page, download each asset, and compare the SHA-256
files. Do not publish a second build under the same tag.

If a release fails before publication, fix the cause, increase the project
version again, and use a new tag. If GitHub contains a partial draft or failed
release, inspect it explicitly; never use an automatic overwrite to hide a
different binary under the same version.
