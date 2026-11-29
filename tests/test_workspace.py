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

    def test_device_deletion_preserves_apk_and_rejects_local_edits(self):
        target = self.root / "target"
        baseline = self.root / "baseline"
        for name in workspace.source_files(self.project):
            workspace.copy_file(self.project / name, target / name)
            workspace.copy_file(self.project / name, baseline / name)
        (target / "camera.apk").write_bytes(b"local proprietary input")
        (self.project / "code").unlink()
        _, changes = workspace.device_plan(self.project, target, baseline)
        self.assertEqual(changes, [("code", False)])
        self.assertEqual(
            (target / "camera.apk").read_bytes(), b"local proprietary input"
        )
        (target / "code").write_text("unrecorded\n")
        with self.assertRaisesRegex(ValueError, "Unrecorded device-tree change"):
            workspace.device_plan(self.project, target, baseline)
        (target / "new.cpp").write_text("forgotten source\n")
        with self.assertRaisesRegex(ValueError, "Unrecorded device-tree files"):
            workspace.device_plan(self.project, target, baseline)


if __name__ == "__main__":
    unittest.main()
