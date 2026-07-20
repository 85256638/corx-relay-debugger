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
   ```

5. Do not commit device passwords, public endpoints, production logs or
   screenshots containing confidential site information.

## Protocol evidence

When proposing a new command or mapping, include the device model, firmware
version, transport mode, complete sanitized TX/RX frames and the source of the
mapping. Keep uncertain mappings marked provisional rather than presenting
them as vendor-confirmed behavior.
