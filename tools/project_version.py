#!/usr/bin/env python3
"""Print the stable project version declared in ``pyproject.toml``.

The release scripts run on Ubuntu 20.04's Python 3.8, where ``tomllib`` is not
available.  This deliberately small reader accepts the canonical, static
``version = "X.Y.Z"`` declaration in the ``[project]`` table and rejects
dynamic, duplicated, or pre-release versions.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Optional, Sequence, Union


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PYPROJECT = PROJECT_ROOT / "pyproject.toml"

_TABLE_RE = re.compile(
    r"^\s*(?P<open>\[\[?)\s*"
    r"(?P<name>[A-Za-z0-9_-]+(?:\s*\.\s*[A-Za-z0-9_-]+)*)\s*"
    r"(?P<close>\]\]?)\s*(?:#.*)?$"
)
_HEADER_LIKE_RE = re.compile(r"^\s*\[\[?.*\]\]?\s*(?:#.*)?$")
_VERSION_ASSIGNMENT_RE = re.compile(
    r"^\s*version\s*=\s*(?:\"(?P<double>[^\"\\]*)\"|'(?P<single>[^']*)')"
    r"\s*(?:#.*)?$"
)
_STABLE_VERSION_RE = re.compile(
    r"^(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)$"
)


def read_project_version(path: Union[str, Path] = DEFAULT_PYPROJECT) -> str:
    """Return the static stable version from the given ``pyproject.toml``.

    ``ValueError`` is raised for a missing/duplicate declaration or for any
    value that is not a stable three-part version.  File decoding and I/O
    errors intentionally retain their native exception types and paths.
    """

    pyproject = Path(path)
    text = pyproject.read_text(encoding="utf-8")
    in_project_table = False
    project_table_count = 0
    versions = []

    for line_number, line in enumerate(text.splitlines(), start=1):
        table_match = _TABLE_RE.match(line)
        if table_match:
            balanced = len(table_match.group("open")) == len(table_match.group("close"))
            table_name = re.sub(r"\s+", "", table_match.group("name"))
            in_project_table = (
                balanced and table_match.group("open") == "[" and table_name == "project"
            )
            if in_project_table:
                project_table_count += 1
            continue
        if _HEADER_LIKE_RE.match(line):
            # A quoted or otherwise unsupported TOML table must end the
            # [project] scope.  Failing closed prevents reading a similarly
            # named key from a nested table as the package version.
            in_project_table = False
            continue

        if not in_project_table:
            continue

        assignment_match = _VERSION_ASSIGNMENT_RE.match(line)
        if assignment_match:
            value = assignment_match.group("double")
            if value is None:
                value = assignment_match.group("single")
            versions.append((line_number, value))
            continue

        if re.match(r"^\s*version\s*=", line):
            raise ValueError(
                f"{pyproject}:{line_number}: [project].version must be a static "
                'quoted stable version such as "1.2.3"'
            )

    if project_table_count != 1:
        raise ValueError(
            f"{pyproject}: expected exactly one [project] table, "
            f"found {project_table_count}"
        )
    if len(versions) != 1:
        raise ValueError(
            f"{pyproject}: expected exactly one static [project].version, "
            f"found {len(versions)}"
        )

    line_number, version = versions[0]
    if not _STABLE_VERSION_RE.fullmatch(version):
        raise ValueError(
            f"{pyproject}:{line_number}: version {version!r} is not stable X.Y.Z"
        )
    return version


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Print the stable [project].version from pyproject.toml."
    )
    parser.add_argument(
        "pyproject",
        nargs="?",
        type=Path,
        default=DEFAULT_PYPROJECT,
        help="pyproject.toml path (defaults to this repository)",
    )
    args = parser.parse_args(argv)
    print(read_project_version(args.pyproject))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
