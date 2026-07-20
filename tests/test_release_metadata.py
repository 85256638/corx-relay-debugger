from __future__ import annotations

import ast
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.project_version import read_project_version  # noqa: E402


STABLE_VERSION_PATTERN = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"


def _runtime_version(path: Path) -> str:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    values = []
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(
            isinstance(target, ast.Name) and target.id == "__version__"
            for target in node.targets
        ):
            continue
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            values.append(node.value.value)
        else:
            raise AssertionError("__version__ must be assigned a string literal")
    if len(values) != 1:
        raise AssertionError(f"expected one __version__ assignment, found {len(values)}")
    return values[0]


class ProjectVersionToolTests(unittest.TestCase):
    def test_cli_works_outside_the_repository_directory(self) -> None:
        tool = ROOT / "tools" / "project_version.py"
        with tempfile.TemporaryDirectory() as other_directory:
            result = subprocess.run(
                [sys.executable, str(tool)],
                cwd=other_directory,
                check=True,
                capture_output=True,
                text=True,
            )
        self.assertEqual(result.stdout.strip(), read_project_version())
        self.assertEqual(result.stderr, "")

    def test_reader_accepts_only_one_static_stable_project_version(self) -> None:
        valid_documents = (
            '[project]\nversion = "0.1.0"\n',
            (
                "[build-system]\nrequires=[]\n\n[project] # project metadata\n"
                "version='12.3.45' # release\n"
            ),
        )
        invalid_documents = (
            '[project]\nversion = "1.2.3rc1"\n',
            '[project]\nversion = "01.2.3"\n',
            '[project]\ndynamic = ["version"]\n',
            '[project]\nversion = "1.2.3"\nversion = "1.2.4"\n',
            '[project]\n[[project.authors]]\nversion = "1.2.3"\n',
            '[project]\n[project.entry-points."example"]\nversion = "1.2.3"\n',
            '[tool.example]\nversion = "1.2.3"\n',
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pyproject.toml"
            for document in valid_documents:
                with self.subTest(document=document):
                    path.write_text(document, encoding="utf-8")
                    self.assertRegex(read_project_version(path), rf"^{STABLE_VERSION_PATTERN}$")
            for document in invalid_documents:
                with self.subTest(document=document):
                    path.write_text(document, encoding="utf-8")
                    with self.assertRaises(ValueError):
                        read_project_version(path)


class ReleaseMetadataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.version = read_project_version(ROOT / "pyproject.toml")

    def test_runtime_readme_and_changelog_match_project_version(self) -> None:
        runtime = _runtime_version(ROOT / "src" / "corx_relay_tool" / "version.py")
        self.assertEqual(runtime, self.version)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        badge_versions = re.findall(
            rf"!\[Version\]\(https://img\.shields\.io/badge/version-"
            rf"({STABLE_VERSION_PATTERN})-[^)]+\)",
            readme,
        )
        current_versions = re.findall(
            rf"^当前版本：\*\*({STABLE_VERSION_PATTERN})\*\*。",
            readme,
            flags=re.MULTILINE,
        )
        self.assertEqual(badge_versions, [self.version])
        self.assertEqual(current_versions, [self.version])

        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        headings = re.findall(
            rf"^##\s+({STABLE_VERSION_PATTERN})\s*$", changelog, flags=re.MULTILINE
        )
        self.assertTrue(headings, "CHANGELOG.md has no stable release heading")
        self.assertEqual(headings[0], self.version)

    def test_deb_build_script_uses_the_canonical_version_contract(self) -> None:
        script_path = ROOT / "scripts" / "build_deb.sh"
        self.assertTrue(script_path.is_file(), f"missing {script_path.relative_to(ROOT)}")
        script = script_path.read_text(encoding="utf-8")
        for required in (
            "tools/project_version.py",
            "CORX_DEB_REVISION",
            "CORX_PORTABLE_DIR",
            "dpkg-deb",
            "--root-owner-group",
            "-Zxz",
            "sha256sum",
        ):
            with self.subTest(required=required):
                self.assertIn(required, script)
        self.assertIn('[[ "$ARCH" == "amd64" ]]', script)
        self.assertIn(
            'DEB_NAME="corx-relay-debugger_${VERSION}-${REVISION}_${ARCH}.deb"',
            script,
        )

        portable_script = (ROOT / "scripts" / "build_linux_portable.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn("tools/project_version.py", portable_script)
        self.assertIn("stage_binary_licenses.sh", portable_script)
        self.assertIn(
            'ARCHIVE="CORX-Relay-Debugger-linux-${ARCH}-v${VERSION}.tar.gz"',
            portable_script,
        )

    def test_package_workflow_enforces_tag_and_artifact_names(self) -> None:
        workflow_path = ROOT / ".github" / "workflows" / "package.yml"
        self.assertTrue(workflow_path.is_file(), f"missing {workflow_path.relative_to(ROOT)}")
        workflow = workflow_path.read_text(encoding="utf-8")
        for required in (
            "tools/project_version.py",
            "scripts/build_deb.sh",
            "github.ref_name",
            "dpkg --compare-versions",
            "refs/tags/",
            "corx-relay-debugger_${VERSION}-1_amd64.deb",
            "CORX-Relay-Debugger-linux-x86_64-v${VERSION}.tar.gz",
            "PyInstaller-COPYING.txt",
            "sha256",
        ):
            with self.subTest(required=required):
                self.assertIn(required, workflow)
        self.assertGreaterEqual(workflow.count("image: ubuntu:20.04"), 2)
        self.assertRegex(workflow, r"v\$\{?VERSION\}?")
        self.assertRegex(workflow, r"upload-artifact|action-gh-release|gh\s+release")


if __name__ == "__main__":
    unittest.main()
