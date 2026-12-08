# SPDX-License-Identifier: Apache-2.0
"""Development sync must retain local inputs and reject unrecorded edits."""

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))

spec = importlib.util.spec_from_file_location("workspace", TOOLS / "workspace.py")
workspace = importlib.util.module_from_spec(spec)
spec.loader.exec_module(workspace)


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.git("init", "-q")
        (self.project / ".gitignore").write_text("*.apk\n")
        (self.project / "code").write_text("base\n")
        self.git("add", ".")
        self.git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-qm",
            "base",
        )
        self.base = self.git("rev-parse", "HEAD").decode().strip()

    def git(self, *args):
        return workspace.git(self.project, *args)

    def entry(self):
        return {
            "project": "project",
            "base_commit": self.base,
            "patch": "project.patch",
        }

    def patch(self, text):
        (self.project / "code").write_text(text)
        return self.git("diff", "--binary", "--full-index", self.base)

    def patch_after(self, before, after):
        source = self.project / "code"
        source.write_text(before)
        self.git("add", "code")
        source.write_text(after)
        delta = self.git("diff", "--binary", "--full-index")
        self.git("reset", "-q", "HEAD", "--", "code")
        return delta

    def ordered_patches(self, patch_root):
        first = "topics/project/0001-first.patch"
        second = "topics/project/0002-second.patch"
        (patch_root / first).parent.mkdir(parents=True)
        (patch_root / first).write_bytes(self.patch("middle\n"))
        (patch_root / second).write_bytes(self.patch_after("middle\n", "old\n"))
        return {"project": "project", "patches": [first, second]}

    def test_patch_upgrade_and_dirty_file_detection(self):
        patches = self.root / "patches"
        saved = self.root / "saved"
        patches.mkdir()
        saved.mkdir()
        old = self.patch("old\n")
        new = self.patch("new\n")
        (patches / "project.patch").write_bytes(new)
        (saved / "project.patch").write_bytes(old)
        (self.project / "code").write_text("old\n")
        index_before = (self.project / ".git/index").read_bytes()
        plan = workspace.patch_plan(self.root, [self.entry()], patches, saved)
        self.assertEqual(index_before, (self.project / ".git/index").read_bytes())
        self.assertEqual((self.project / "code").read_text(), "old\n")
        workspace.git(self.project, "apply", data=plan[0][1])
        self.assertEqual((self.project / "code").read_text(), "new\n")
        (self.project / "code").write_text("unrecorded\n")
        with self.assertRaisesRegex(ValueError, "Unrecorded changes"):
            workspace.patch_plan(self.root, [self.entry()], patches, saved)

    def test_new_source_export_does_not_stage_real_index(self):
        index_before = (self.project / ".git/index").read_bytes()
        (self.project / "new.cpp").write_text("new source\n")
        tree = workspace.working_tree(self.project, self.base, {"new.cpp"})
        patch = self.git("diff", "--binary", self.base, tree)
        self.assertIn(b"new.cpp", patch)
        self.assertEqual(index_before, (self.project / ".git/index").read_bytes())
        self.assertEqual(workspace.expected_tree(self.project, self.base, patch), tree)

    def test_patch_plan_uses_saved_contents_of_ordered_stack(self):
        patches = self.root / "patches"
        saved = self.root / "saved"
        entry = self.ordered_patches(patches)
        _, delta, cache_path, snapshot = workspace.patch_plan(
            self.root, [entry], patches, saved
        )[0]
        self.assertEqual(delta, b"")
        self.assertEqual(cache_path.suffix, ".json")
        cache_path.parent.mkdir(parents=True)
        cache_path.write_bytes(snapshot)

        (patches / entry["patches"][1]).write_bytes(
            self.patch_after("middle\n", "new\n")
        )
        source = self.project / "code"
        source.write_text("old\n")
        index = self.project / ".git/index"
        index_before = index.read_bytes()
        _, delta, new_cache_path, new_snapshot = workspace.patch_plan(
            self.root, [entry], patches, saved
        )[0]
        self.assertEqual(new_cache_path, cache_path)
        self.assertNotEqual(new_snapshot, snapshot)
        self.assertEqual(cache_path.read_bytes(), snapshot)
        self.assertEqual(source.read_text(), "old\n")
        self.assertEqual(index.read_bytes(), index_before)
        workspace.git(self.project, "apply", data=delta)
        self.assertEqual(source.read_text(), "new\n")

    def test_patch_plan_migrates_saved_single_patch_to_topics(self):
        patches = self.root / "patches"
        saved = self.root / "saved"
        entry = self.ordered_patches(patches)
        entry["legacy_patch"] = "upstream/project.patch"
        previous = saved / entry["legacy_patch"]
        previous.parent.mkdir(parents=True)
        source = self.project / "code"
        legacy = self.project / "legacy"
        source.write_text("legacy\n")
        legacy.write_text("remove this file\n")
        self.git("add", "-N", "legacy")
        previous.write_bytes(self.git("diff", "--binary", "--full-index", self.base))
        self.git("reset", "-q", "HEAD", "--", "legacy")

        project, delta, cache_path, snapshot = workspace.patch_plan(
            self.root, [entry], patches, saved
        )[0]
        workspace.git(project, "apply", data=delta)
        self.assertEqual(source.read_text(), "old\n")
        self.assertFalse(legacy.exists())
        cache_path.parent.mkdir(parents=True)
        cache_path.write_bytes(snapshot)
        source.write_text("local edit\n")
        with self.assertRaisesRegex(ValueError, "Unrecorded changes"):
            workspace.patch_plan(self.root, [entry], patches, saved)

    def test_capture_appends_to_ordered_stack_once(self):
        manifest = self.root / "manifest"
        patches = manifest / "patches"
        entry = self.ordered_patches(patches)
        series = patches / "series.json"
        series.write_text(json.dumps([entry]))
        prior_patches = {
            name: (patches / name).read_bytes() for name in entry["patches"]
        }
        expected = self.patch_after("old\n", "captured\n")
        config = {"tree": str(self.root)}

        with (
            mock.patch.object(workspace, "ROOT", manifest),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            workspace.capture(config, "project", [])
            registered = json.loads(series.read_text())[0]["patches"]
            self.assertEqual(registered[:-1], entry["patches"])
            captured = patches / registered[-1]
            self.assertEqual(captured.parent, (patches / entry["patches"][-1]).parent)
            self.assertEqual(captured.read_bytes(), expected)
            series_before = series.read_bytes()
            workspace.capture(config, "project", [])

        self.assertEqual(series.read_bytes(), series_before)
        self.assertEqual(captured.read_bytes(), expected)
        self.assertEqual(
            {str(p.relative_to(patches)) for p in captured.parent.glob("*.patch")},
            set(registered),
        )
        for name, original in prior_patches.items():
            with self.subTest(patch=name):
                self.assertEqual((patches / name).read_bytes(), original)

    def test_warm_checkout_with_older_base_matches_the_full_topic_tree(self):
        patches = self.root / "patches"
        patches.mkdir()
        source = self.project / "code"
        source.write_text("upstream\n")
        added = self.project / "upstream-file"
        added.write_text("new baseline file\n")
        self.git("add", ".")
        self.git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-qm",
            "new baseline",
        )
        baseline = self.git("rev-parse", "HEAD").decode().strip()
        source.write_text("final\n")
        (patches / "topic.patch").write_bytes(self.git("diff", "--binary", baseline))
        self.git("reset", "--mixed", self.base)
        entry = {"project": "project", "baseline": baseline, "patches": ["topic.patch"]}
        _, delta, _, snapshot = workspace.patch_plan(
            self.root, [entry], patches, self.root / "saved"
        )[0]
        self.assertEqual(delta, b"")
        self.assertIn("upstream-file", json.loads(snapshot)["paths"])

        added.write_text("local edit\n")
        with self.assertRaises(ValueError):
            workspace.patch_plan(self.root, [entry], patches, self.root / "saved")

    def device_workspace(self, patch):
        manifest = self.root / "manifest"
        patch_root = manifest / "patches"
        patch_root.mkdir(parents=True)
        (patch_root / "device.patch").write_bytes(patch)
        (patch_root / "series.json").write_text(
            json.dumps([{"project": workspace.DEVICE, "patches": ["device.patch"]}])
        )
        tree = self.root / "build"
        target = tree / workspace.DEVICE
        self.git(
            "clone", "-q", "-c", "core.autocrlf=false", str(self.project), str(target)
        )
        self.enterContext(mock.patch.object(workspace, "ROOT", manifest))
        self.enterContext(mock.patch.object(workspace, "LOCAL", manifest / ".local"))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        return {"tree": str(tree), "device": str(self.project)}, target

    def test_sync_applies_device_and_upstream_deltas_independently(self):
        device_patch = self.patch("device edition\n")
        upstream_patch = self.patch("framework edition\n")
        (self.project / "code").write_text("base\n")
        config, device = self.device_workspace(device_patch)
        upstream = Path(config["tree"]) / "frameworks/base"
        self.git("clone", "-q", str(self.project), str(upstream))
        patches = workspace.ROOT / "patches"
        (patches / "framework.patch").write_bytes(upstream_patch)
        spec = patches / "series.json"
        entries = json.loads(spec.read_text())
        entries.append({"project": "frameworks/base", "patches": ["framework.patch"]})
        spec.write_text(json.dumps(entries))

        for _ in range(2):
            workspace.sync(config)
            self.assertEqual((device / "code").read_text(), "device edition\n")
            self.assertEqual((upstream / "code").read_text(), "framework edition\n")

    def test_pinned_device_requires_the_shared_source_revision(self):
        patch = self.patch("device edition\n")
        (self.project / "code").write_text("base\n")
        config, target = self.device_workspace(patch)
        shared = self.project / "new-board-file"
        shared.write_text("new board data\n")
        self.git("add", "new-board-file")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.com",
                 "commit", "-qm", "new board revision")
        pin = self.git("rev-parse", "HEAD").decode().strip()
        path = workspace.ROOT / "patches/series.json"
        entries = json.loads(path.read_text())
        entries[0].update(baseline=pin, pinned_baseline=True)
        path.write_text(json.dumps(entries))
        self.git("checkout", "-q", "--detach", self.base)
        with self.assertRaisesRegex(ValueError, "pinned revision"):
            workspace.sync(config)
        self.assertEqual((target / "code").read_text(), "base\n")
        self.git("checkout", "-q", "--detach", pin)
        workspace.sync(config)
        self.assertEqual((target / "new-board-file").read_text(), shared.read_text())

    def test_residual_topic_also_applies_to_the_old_checkout(self):
        patches = self.root / "patches"
        patches.mkdir()
        (patches / "topic.patch").write_bytes(self.patch("ROM setting\n"))
        (self.project / "code").write_text("base\n")
        shared = self.project / "board.xml"
        shared.write_text("shared hardware\n")
        self.git("add", "board.xml")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.com",
                 "commit", "-qm", "public board data")
        new_base = self.git("rev-parse", "HEAD").decode().strip()
        self.git("checkout", "-q", "--detach", self.base)
        spec = {
            "project": "project",
            "baseline": new_base,
            "pinned_baseline": True,
            "patches": ["topic.patch"],
        }
        _, delta, _, _ = workspace.patch_plan(
            self.root, [spec], patches, self.root / "saved"
        )[0]
        workspace.git(self.project, "apply", data=delta)
        self.assertEqual(shared.read_text(), "shared hardware\n")
        self.assertEqual((self.project / "code").read_text(), "ROM setting\n")

    def test_device_patches_sync_twice_and_accept_shared_changes(self):
        source = self.project / "code"
        source.write_text("patched\n")
        ignore = self.project / ".gitignore"
        ignore.write_text("*.apk\n/nfc/inputs/\n")
        patch = self.git("diff", "--binary", "HEAD")
        source.write_text("base\n")
        ignore.write_text("*.apk\n")

        config, target = self.device_workspace(patch)
        blob = target / "nfc/inputs/firmware.bin"
        blob.parent.mkdir(parents=True)
        blob.write_bytes(b"stock firmware")
        index = target / ".git/index"
        index_before = index.read_bytes()
        workspace.sync(config, check=True)
        self.assertFalse(workspace.LOCAL.exists())
        self.assertEqual((target / "code").read_text(), "base\n")

        workspace.sync(config)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            workspace.sync(config)
        self.assertIn("Sync: 0 device files", output.getvalue())
        self.assertEqual((target / "code").read_text(), "patched\n")
        self.assertEqual(blob.read_bytes(), b"stock firmware")
        self.assertEqual(index.read_bytes(), index_before)

        (self.project / "shared").write_text("new device change\n")
        workspace.sync(config)
        self.assertEqual((target / "shared").read_text(), "new device change\n")
        self.assertEqual((target / "code").read_text(), "patched\n")

        source.write_text("new patch\n")
        ignore.write_text("*.apk\n/nfc/inputs/\n")
        (workspace.ROOT / "patches/device.patch").write_bytes(
            self.git("diff", "--binary", "HEAD")
        )
        source.write_text("base\n")
        ignore.write_text("*.apk\n")
        (target / "code").write_text("local edit\n")
        with self.assertRaisesRegex(ValueError, "Unrecorded device-tree change"):
            workspace.sync(config)
        self.assertEqual((target / "code").read_text(), "local edit\n")
        (target / "code").write_text("patched\n")
        workspace.sync(config)
        self.assertEqual((target / "code").read_text(), "new patch\n")
        self.assertEqual(blob.read_bytes(), b"stock firmware")

    def test_device_sync_migrates_the_saved_aggregate(self):
        config, target = self.device_workspace(self.patch("new topic\n"))
        previous = workspace.LOCAL / "applied/upstream/device.patch"
        previous.parent.mkdir(parents=True)
        (self.project / "old-source").write_text("old source\n")
        self.git("add", "-N", "old-source")
        previous.write_bytes(self.patch("old aggregate\n"))
        self.git("reset", "-q", "HEAD", "--", "old-source")
        (self.project / "old-source").unlink()
        (self.project / "code").write_text("base\n")
        workspace.git(target, "apply", data=previous.read_bytes())
        series = workspace.ROOT / "patches/series.json"
        entries = json.loads(series.read_text())
        entries[0]["legacy_patch"] = "upstream/device.patch"
        series.write_text(json.dumps(entries))

        workspace.sync(config)
        self.assertEqual((target / "code").read_text(), "new topic\n")
        self.assertFalse((target / "old-source").exists())
        workspace.sync(config)

    def test_device_sync_replaces_a_file_with_a_directory_and_back(self):
        config, target = self.device_workspace(b"")
        workspace.sync(config)

        source = self.project / "code"
        source.unlink()
        source.mkdir()
        (source / "file").write_text("nested\n")
        workspace.sync(config)
        self.assertEqual((target / "code/file").read_text(), "nested\n")

        (source / "file").unlink()
        source.rmdir()
        source.write_text("restored\n")
        workspace.sync(config)
        self.assertEqual((target / "code").read_text(), "restored\n")

    def test_device_capture_compares_against_the_shared_tree(self):
        config, target = self.device_workspace(self.patch("patched\n"))
        (self.project / "code").write_text("base\n")
        (self.project / ".gitignore").write_text("*.apk\n/generated/\n")
        (self.project / "shared").write_text("shared source\n")
        workspace.sync(config)

        series = workspace.ROOT / "patches/series.json"
        before = series.read_bytes()
        workspace.capture(config, workspace.DEVICE, [])
        self.assertEqual(series.read_bytes(), before)

        (target / "shared").write_text("ROM customization\n")
        workspace.capture(config, workspace.DEVICE, [])
        entry = json.loads(series.read_text())[0]
        self.assertEqual(len(entry["patches"]), 2)
        captured = workspace.ROOT / "patches" / entry["patches"][-1]
        self.assertIn(b"--- a/shared", captured.read_bytes())
        self.assertNotIn(b".gitignore", captured.read_bytes())
        workspace.capture(config, workspace.DEVICE, [])
        self.assertEqual(json.loads(series.read_text())[0], entry)
        workspace.sync(config)
        self.assertEqual((target / "shared").read_text(), "ROM customization\n")

    def test_device_deletion_preserves_apk_and_rejects_local_edits(self):
        config, target = self.device_workspace(b"")
        workspace.sync(config)
        (target / "camera.apk").write_bytes(b"local proprietary input")
        (target / "code").write_text("unrecorded\n")
        (self.project / "code").unlink()
        with self.assertRaisesRegex(ValueError, "Unrecorded device-tree change"):
            workspace.sync(config)
        (target / "code").write_text("base\n")
        workspace.sync(config)
        self.assertFalse((target / "code").exists())
        self.assertEqual(
            (target / "camera.apk").read_bytes(), b"local proprietary input"
        )
        (target / "new.cpp").write_text("forgotten source\n")
        with self.assertRaisesRegex(ValueError, "Unrecorded device-tree files"):
            workspace.sync(config)


if __name__ == "__main__":
    unittest.main()
