# Third-party notices

This repository contains or depends on the following third-party components.
Their licenses apply to those components independently of the project-level
license, if one is added.

## CPython

PyInstaller binary builds bundle the CPython runtime and parts of its standard
library. Debian packages include the matching Ubuntu CPython copyright and
license notice under `/usr/share/doc/corx-relay-debugger/licenses/`.

## PySide6 Essentials, Shiboken6 and Qt

The desktop application uses PySide6 Essentials and Shiboken6. Qt for Python
is offered under the LGPLv3, GPLv3 and commercial licensing options. The
Python packages are installed as dependencies and are not committed to this
source repository.

- Project: <https://doc.qt.io/qtforpython-6/>
- Licensing: <https://www.qt.io/licensing/open-source-lgpl-obligations>

A portable binary build may bundle Qt libraries. Distributors of such builds
are responsible for including the applicable license texts and satisfying the
corresponding LGPL/GPL obligations.

## Noto Sans CJK SC

The bundled Chinese font is distributed under the SIL Open Font License 1.1.
The full license text is retained at:

`src/corx_relay_tool/assets/fonts/OFL-Noto-CJK.txt`

## Design reference

The project was informed by product ideas visible in
[iamcc30/tcp-debug-tool](https://github.com/iamcc30/tcp-debug-tool). No source
code from that project is included here.
