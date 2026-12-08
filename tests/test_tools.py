# SPDX-License-Identifier: Apache-2.0
"""Tests for release export and multi-project patch application."""

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import textwrap
import unittest
import zipfile
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))


def load_tool(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


exporter = load_tool("export-candidate")
patcher = load_tool("apply-patches")
sources = importlib.import_module("release_sources")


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


class SourceSnapshotTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state = self.root / "state.json"
        self.out = self.root / "out"
        self.out.mkdir()
        self.ota = self.out / "EvolutionX-17.0-20261126-athens-12.4-Unofficial.zip"
        self.releases = self.root / "releases"
        self.release_name = "EvolutionX_athens-17.0-12.4-Unofficial-20260928-1657UTC-r2"
        self.inputs = {
            "release.xml": b'<manifest><project name="athens" /></manifest>',
            "athens_manifest/patches/series.json": b"[]\n",
            "build.json": b"{}\n",
        }
        capture = mock.patch.object(
            sources, "source_files", return_value=self.inputs.copy()
        )
        self.capture = capture.start()
        self.addCleanup(capture.stop)

    def write_ota(self, payload):
        with zipfile.ZipFile(self.ota, "w") as archive:
            archive.writestr(
                exporter.OTA_METADATA,
                "pre-device=athens\nota-type=AB\n"
                "post-timestamp=1790614675\npost-build-incremental=1790614675\n",
            )
            archive.writestr("payload.bin", payload)

    def prepare(self):
        sources.prepare(self.root, self.out, self.state)

    def finish(self):
        return sources.finish(self.root, self.out, self.state)

    def test_rebuilt_ota_and_snapshot_export_together(self):
        self.write_ota(b"old")
        self.prepare()
        self.write_ota(b"new")
        snapshot = self.finish()

        self.assertEqual(snapshot, sources.snapshot_path(self.ota))
        with tarfile.open(snapshot) as archive:
            for name, contents in self.inputs.items():
                with archive.extractfile(name) as file:
                    self.assertEqual(file.read(), contents)
        result = exporter.export_candidate(self.ota, self.releases, "r2")
        self.assertEqual(Path(result["artifact"]).name, self.release_name + ".zip")
        self.assertEqual(Path(result["artifact"]).read_bytes(), self.ota.read_bytes())
        self.assertEqual(
            Path(result["snapshot"]).name, self.release_name + ".sources.tar.gz"
        )
        self.assertEqual(Path(result["snapshot"]).read_bytes(), snapshot.read_bytes())

    def test_unchanged_ota_does_not_get_a_snapshot(self):
        self.write_ota(b"old")
        self.prepare()
        with self.assertRaisesRegex(ValueError, "found 0"):
            self.finish()
        self.assertFalse(sources.snapshot_path(self.ota).exists())

    def test_changed_inputs_do_not_get_a_snapshot(self):
        self.prepare()
        self.write_ota(b"new")
        self.capture.return_value["release.xml"] = b"<manifest/>"
        with self.assertRaisesRegex(ValueError, "changed during the build"):
            self.finish()
        self.assertFalse(sources.snapshot_path(self.ota).exists())

    def test_stale_snapshot_does_not_export(self):
        self.prepare()
        self.write_ota(b"new")
        self.finish()
        self.write_ota(b"bad")
        with self.assertRaisesRegex(ValueError, "SHA-256 does not match"):
            exporter.export_candidate(self.ota, self.releases, "r2")
        self.assertFalse(list(self.releases.iterdir()))

    def test_concurrent_snapshot_collision_leaves_no_exported_ota(self):
        self.prepare()
        self.write_ota(b"new")
        self.finish()
        collision = self.releases / (self.release_name + ".sources.tar.gz")
        copy_ota = exporter.copy_ota

        def copy_and_create_collision(*args):
            copy_ota(*args)
            collision.write_bytes(b"existing")

        with mock.patch.object(
            exporter, "copy_ota", side_effect=copy_and_create_collision
        ):
            with self.assertRaises(FileExistsError):
                exporter.export_candidate(self.ota, self.releases, "r2")
        self.assertEqual(list(self.releases.iterdir()), [collision])
        self.assertEqual(collision.read_bytes(), b"existing")


class BuildSnapshotTest(unittest.TestCase):
    def test_build_rejects_malformed_gms_values_before_envsetup(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "build").mkdir()
            (root / "build/envsetup.sh").write_text("touch envsetup-ran\n")
            for value in ("true:typo", "false:true", "vanilla"):
                with self.subTest(with_gms=value):
                    result = subprocess.run(
                        ["bash", TOOLS / "build.sh"],
                        env=dict(os.environ, TREE=temporary, WITH_GMS=value),
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("WITH_GMS must be true or false", result.stderr)
                    self.assertFalse((root / "envsetup-ran").exists())

    def test_build_uses_rom_entry_point_and_exports_its_snapshot(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "build").mkdir()
            fake_bin = root / "bin"
            fake_bin.mkdir()
            repo = fake_bin / "repo"
            repo.write_text(
                "#!/bin/bash\n"
                'test "$*" = "manifest -r -o -" || exit 1\n'
                'printf \'<manifest><project name="athens" revision="%040d" /></manifest>\\n\' 0\n'
            )
            repo.chmod(0o755)

            (root / "build/envsetup.sh").write_text(
                textwrap.dedent("""\
                    select_product() {
                        export TARGET_PRODUCT="$1" TARGET_BUILD_VARIANT="$2"
                        export TARGET_RELEASE=test ANDROID_PRODUCT_OUT="$PWD/${OUT_DIR:-out}"
                    }
                    lunch() { test "$1" = lineage_athens-userdebug; select_product lineage_athens userdebug; }
                    m() {
                        test "$*" = "-j12 evolution"
                        local version=12.4
                        if [[ "$WITH_GMS" == false ]]; then version+=-Vanilla; fi
                        mkdir -p "$ANDROID_PRODUCT_OUT"
                        cp "$FIXTURE" "$ANDROID_PRODUCT_OUT/EvolutionX-17.0-20261126-athens-$version-Unofficial.zip"
                    }
                    """)
            )
            fixture = root / "fixture.zip"
            with zipfile.ZipFile(fixture, "w") as archive:
                archive.writestr(
                    exporter.OTA_METADATA,
                    "pre-device=athens\nota-type=AB\n"
                    "post-timestamp=1790614675\npost-build-incremental=1790614675\n",
                )
            env = dict(
                os.environ,
                TREE=str(root),
                PATH=os.pathsep.join((str(fake_bin), os.environ["PATH"])),
                FIXTURE=str(fixture),
                BUILD_VARIANT="userdebug",
                JOBS="12",
            )
            for variable in ("OUT_DIR", "WITH_GMS", "ATHENS_STOCK_NFC_BUILD"):
                env.pop(variable, None)
            for flavor_env, with_gms, out, version in (
                ({}, "true", "out", "12.4"),
                ({"WITH_GMS": "false"}, "false", "out-vanilla", "12.4-Vanilla"),
            ):
                with self.subTest(with_gms=with_gms):
                    subprocess.run(
                        ["bash", TOOLS / "build.sh", "--record-sources"],
                        env=env | flavor_env,
                        check=True,
                        capture_output=True,
                    )
                    ota = root / out / f"EvolutionX-17.0-20261126-athens-{version}-Unofficial.zip"
                    with tarfile.open(sources.snapshot_path(ota)) as archive:
                        settings = json.load(archive.extractfile("build.json"))
                        variables = settings["build_variables"]
                        self.assertEqual(variables["TARGET_PRODUCT"], "lineage_athens")
                        self.assertEqual(variables["TARGET_BUILD_VARIANT"], "userdebug")
                        self.assertEqual(variables["WITH_GMS"], with_gms)
                        self.assertIn("athens_manifest/patches/series.json", archive.getnames())
                    result = exporter.export_candidate(ota, root / "releases", "r1")
                    self.assertEqual(
                        Path(result["artifact"]).name,
                        f"EvolutionX_athens-17.0-{version}-Unofficial-20260928-1657UTC-r1.zip",
                    )
                    self.assertTrue(Path(result["snapshot"]).is_file())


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
