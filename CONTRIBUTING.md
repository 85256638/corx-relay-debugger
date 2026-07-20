# Contributing

Contributions and reproducible field reports are welcome. This is an
unofficial hardware-control project, so protocol changes need stronger
evidence than ordinary UI changes.

## Before submitting a change

1. Reproduce the behavior with the local simulator whenever possible.
2. Add or update a golden frame, parser or GUI regression test.
3. Run the Python suite:

   ```bash
   PYTHONPATH=src python3 -m unittest discover -s tests -v
   ```

4. On Linux, also run:

   ```bash
   bash tests/test_ubuntu_dependency_scripts.sh
   bash tests/test_deb_packaging.sh
   ```

5. Increase the project version and add the matching top-level CHANGELOG
   entry for every batch of changes intended for delivery. Documentation,
   tests, packaging and CI changes follow the same rule as application code.
6. Do not commit device passwords, public endpoints, production logs or
   screenshots containing confidential site information.

## Release checklist

Every delivered version must include a matching Ubuntu 20.04 `amd64` Debian
package and SHA-256 file. Before tagging a release:

1. Confirm that all version carriers pass:

   ```bash
   python3 tools/project_version.py
   python3 -m unittest tests.test_release_metadata -v
   ```

2. Build the portable directory and reuse it for the Debian package:

   ```bash
   bash scripts/build_linux_portable.sh
   CORX_PORTABLE_DIR="$PWD/dist/corx-relay-debugger" \
     bash scripts/build_deb.sh
   ```

3. Install the package on a clean Ubuntu 20.04 system with
   `apt-get install ./<package>.deb`, then verify that the GUI starts.
4. Use the exact tag `v<project-version>`. Never replace artifacts belonging
   to an existing version; publish a new version for every later change.

The complete artifact contract and automated GitHub release process are in
[RELEASING.md](RELEASING.md). Generated `dist/` files belong in workflow
artifacts or GitHub Releases, not in the repository.

## Protocol evidence

When proposing a new command or mapping, include the device model, firmware
version, transport mode, complete sanitized TX/RX frames and the source of the
mapping. Keep uncertain mappings marked provisional rather than presenting
them as vendor-confirmed behavior.
