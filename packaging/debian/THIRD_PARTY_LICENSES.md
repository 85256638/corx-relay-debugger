# Third-party software in the Linux binary distributions

The `.deb` and portable archive contain a PyInstaller `onedir` application.
Python, PySide6, Shiboken6, Qt shared libraries, the PyInstaller bootloader and
the Noto Sans CJK SC font are therefore present even though generated binaries
are not committed to the source repository.

## CPython 3.8

The Ubuntu 20.04 build bundles the CPython 3.8 runtime and portions of its
standard library. The complete copyright file shipped by Ubuntu's matching
Python package, including the Python Software Foundation License and
component-specific terms, is installed beside this notice as
`licenses/Python-copyright.txt`.

## PySide6, Shiboken6 and Qt 6.6.3

The Ubuntu 20.04 build uses PySide6 Essentials and Shiboken6 6.6.3.1 with Qt
6.6.3. These components are available under LGPLv3, GPLv3 and commercial
licensing options. This package uses the dynamically loaded Qt shared-library
form; recipients may inspect or replace those shared libraries in
`/usr/lib/corx-relay-debugger/_internal`.

Copies of LGPLv3 and GPLv3 are installed beside this notice. Corresponding Qt
and Qt for Python source releases are available from:

- <https://download.qt.io/archive/qt/6.6/6.6.3/>
- <https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.6.3.1-src/>
- <https://code.qt.io/cgit/pyside/pyside-setup.git/tag/?h=v6.6.3.1>

License guidance: <https://doc.qt.io/qtforpython-6/licenses.html>

## PyInstaller

PyInstaller is licensed under GPLv2-or-later with an exception that permits
distribution of applications created with its bootloader. The authoritative
license and complete Bootloader Exception accompany this notice as
`PyInstaller-COPYING.txt` and are also available at:

<https://github.com/pyinstaller/pyinstaller/blob/v6.8.0/COPYING.txt>

## Noto Sans CJK SC

The bundled font is licensed under the SIL Open Font License 1.1. A full copy
of the OFL is installed beside this notice.

## Project-level terms

No project-level open-source license has been granted. This statement does not
restrict the rights provided by any third-party license listed above.
