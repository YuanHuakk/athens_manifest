# SPDX-License-Identifier: Apache-2.0
"""Tests for release export and multi-project patch application."""

import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))


def load_tool(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


exporter = load_tool("export-candidate")
patcher = load_tool("apply-patches")


class ExportTest(unittest.TestCase):
    def test_export_is_independent_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "PixelOS_athens-17.0-test.zip"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr(
                    exporter.OTA_METADATA,
                    "pre-device=athens\nota-type=AB\n"
                    "post-timestamp=1790614675\npost-build-incremental=1790614675\n",
                )
            original = source.read_bytes()
            result = exporter.export_candidate(source, root / "releases", "r12")
            target = Path(result["artifact"])
            self.assertEqual(
                target.name, "PixelOS_athens-17.0-UNOFFICIAL-20260928-1657UTC-r12.zip"
            )
            self.assertEqual(target.read_bytes(), original)
            with self.assertRaises(FileExistsError):
                exporter.export_candidate(source, root / "releases", "r12")
            source.write_bytes(b"next build")
            self.assertEqual(target.read_bytes(), original)

    def test_export_infinity_uses_release_naming(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = (
                root / "Project_Infinity-X-4.2-athens-27.11.2026-GAPPS-UNOFFICIAL.zip"
            )
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr(
                    exporter.OTA_METADATA,
                    "pre-device=athens\nota-type=AB\n"
                    "post-timestamp=1790614675\npost-build-incremental=1790614675\n",
                )
            result = exporter.export_candidate(source, root / "releases", "r2")
            target = Path(result["artifact"])
            self.assertEqual(
                target.name,
                "InfinityX_athens-4.2-GAPPS-UNOFFICIAL-20260928-1657UTC-r2.zip",
            )

    def test_wrong_device_does_not_create_release(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "PixelOS_athens-17.0-test.zip"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr(
                    exporter.OTA_METADATA, "pre-device=other\nota-type=AB\n"
                )
            with self.assertRaisesRegex(ValueError, "athens A/B"):
                exporter.export_candidate(source, root / "releases", "r12")
            self.assertFalse((root / "releases").exists())


class PatchSeriesTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.series = self.root / "series.json"

    def git(self, project, *args):
        return subprocess.check_output(["git", *args], cwd=project)

    def commit(self, project, message):
        self.git(
            project,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-qm",
            message,
        )

    def create_project(self, name):
        project = self.root / name
        project.mkdir()
        subprocess.run(["git", "init", "-q", str(project)], check=True)
        source = project / "value.txt"
        source.write_text("original\n")
        self.git(project, "add", ".")
        self.commit(project, "Initial version")
        revision = self.git(project, "rev-parse", "HEAD").decode().strip()
        source.write_text("patched\n")
        patch = self.root / f"{name}.patch"
        patch.write_bytes(self.git(project, "diff"))
        source.write_text("original\n")
        return {"project": name, "base_commit": revision, "patch": patch.name}

    def create_ordered_project(self, name):
        first = self.create_project(name)
        project = self.root / name
        source = project / "value.txt"
        source.write_text("patched\n")
        self.git(project, "add", "value.txt")
        source.write_text("final\n")
        second = self.root / f"{name}-next.patch"
        second.write_bytes(self.git(project, "diff"))
        self.git(project, "reset", "-q", "HEAD", "--", "value.txt")
        source.write_text("original\n")
        return {"project": name, "patches": [first["patch"], second.name]}

    def test_check_and_repeated_application(self):
        self.series.write_text(json.dumps([self.create_project("first")]))
        source = self.root / "first/value.txt"
        with contextlib.redirect_stdout(io.StringIO()):
            patcher.apply_patches(self.root, self.series, check_only=True)
            self.assertEqual(source.read_text(), "original\n")
            patcher.apply_patches(self.root, self.series)
            patcher.apply_patches(self.root, self.series)
        self.assertEqual(source.read_text(), "patched\n")

    def test_invalid_later_project_does_not_modify_earlier_project(self):
        first = self.create_project("first")
        second = self.create_project("second")
        second["base_commit"] = "0" * 40
        self.series.write_text(json.dumps([first, second]))
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(ValueError, "Wrong baseline: second"):
                patcher.apply_patches(self.root, self.series)
        self.assertEqual((self.root / "first/value.txt").read_text(), "original\n")

    def test_ordered_same_file_check_apply_and_reverse(self):
        self.series.write_text(json.dumps([self.create_ordered_project("stack")]))
        project = self.root / "stack"
        source = project / "value.txt"
        index = project / ".git/index"
        index_before = index.read_bytes()
        with contextlib.redirect_stdout(io.StringIO()):
            patcher.apply_patches(self.root, self.series, check_only=True)
            self.assertEqual(source.read_text(), "original\n")
            patcher.apply_patches(self.root, self.series)
            self.assertEqual(source.read_text(), "final\n")
            patcher.apply_patches(self.root, self.series)
            patcher.apply_patches(self.root, self.series, check_only=True, reverse=True)
            self.assertEqual(source.read_text(), "final\n")
            patcher.apply_patches(self.root, self.series, reverse=True)
            patcher.apply_patches(self.root, self.series, reverse=True)
        self.assertEqual(source.read_text(), "original\n")
        self.assertEqual(index.read_bytes(), index_before)

    def test_reverse_keeps_ordered_same_file_stack_already_upstream(self):
        entry = self.create_ordered_project("stack")
        self.series.write_text(json.dumps([entry]))
        project = self.root / "stack"
        source = project / "value.txt"
        source.write_text("final\n")
        self.git(project, "add", "value.txt")
        self.commit(project, "Apply both changes upstream")
        untouched = project / "local.txt"
        untouched.write_text("unrelated work\n")
        with contextlib.redirect_stdout(io.StringIO()):
            patcher.apply_patches(self.root, self.series)
            patcher.apply_patches(self.root, self.series, reverse=True)
        self.assertEqual(source.read_text(), "final\n")
        self.assertEqual(untouched.read_text(), "unrelated work\n")
        self.assertEqual(self.git(project, "diff", "HEAD"), b"")

    def test_invalid_later_patch_leaves_all_projects_untouched(self):
        first = self.create_project("first")
        stack = self.create_ordered_project("stack")
        second = self.root / stack["patches"][1]
        second.write_bytes(second.read_bytes().replace(b"-patched\n", b"-missing\n"))
        self.series.write_text(json.dumps([first, stack]))
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(ValueError):
                patcher.apply_patches(self.root, self.series)
        for name in ("first", "stack"):
            with self.subTest(project=name):
                self.assertEqual(
                    (self.root / name / "value.txt").read_text(), "original\n"
                )


if __name__ == "__main__":
    unittest.main()
