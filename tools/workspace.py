#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Sync the development repositories into an existing Evolution X work tree."""

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

from patch_series import (
    check_base,
    git,
    index,
    load_patches,
    patch_paths,
    replay,
    working_tree,
)

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
DEVICE = "device/xiaomi/athens"


def expected_tree(project, base, patch):
    patches = (("saved patch", patch),) if patch.strip() else ()
    return replay(project, base, patches, skip_applied=True)


def saved_patch(saved, entry):
    name = entry.get("patch") or entry.get("legacy_patch")
    if name and (saved / name).is_file():
        return load_patches(saved, {"patch": name})
    return ()


def patch_state(project, base, clean, entry, patch_root, saved):
    patches = load_patches(patch_root, entry)
    paths = patch_paths(project, patches)
    if "patches" not in entry:
        previous = saved / entry["patch"]
        new = (patch_root / entry["patch"]).read_bytes()
        old = previous.read_bytes() if previous.exists() else new
        if old.strip() and old != new:
            paths |= patch_paths(project, (("saved patch", old),))
        desired = replay(project, base, patches, skip_applied=True)
        actual = working_tree(project, base, paths)
        before = desired
        if actual not in (clean, desired) and old != new:
            before = expected_tree(project, base, old)
        return actual, desired, before, previous, new

    previous = saved / "trees" / (entry["project"] + ".json")
    snapshot = json.loads(previous.read_text()) if previous.exists() else {}
    if snapshot.get("base") != base:
        snapshot = {}
    legacy = () if snapshot else saved_patch(saved, entry)
    paths |= patch_paths(project, legacy)
    # A residual topic can apply to the old checkout but omit files moved upstream.
    source_base = entry["baseline"] if entry.get("pinned_baseline") else base
    replay_error = None
    try:
        desired = replay(project, source_base, patches, skip_applied=True)
    except ValueError as error:
        baseline = entry.get("baseline")
        if not baseline or baseline == source_base:
            raise
        source_base = baseline
        desired = replay(project, source_base, patches)
        replay_error = error
    if source_base != base:
        newer_paths = git(
            project, "diff", "--no-renames", "--name-only", "-z", base, desired
        )
        paths.update(os.fsdecode(path) for path in newer_paths.split(b"\0") if path)
    actual = working_tree(project, base, paths | set(snapshot.get("paths", ())))
    if replay_error is not None and actual != desired:
        raise replay_error
    before = snapshot.get("tree", desired)
    if legacy and actual not in (clean, desired):
        before = replay(project, base, legacy, skip_applied=True)
    record = json.dumps({"base": base, "tree": desired, "paths": sorted(paths)}) + "\n"
    return actual, desired, before, previous, record.encode()


def patch_plan(tree, entries, patch_root, saved):
    plan = []
    for entry in entries:
        project = tree / entry["project"]
        base = check_base(project, entry)
        clean = git(project, "rev-parse", base + "^{tree}").decode().strip()
        actual, desired, before, previous, new = patch_state(
            project, base, clean, entry, patch_root, saved
        )
        if actual not in (clean, desired, before):
            files = git(project, "diff", "--name-only", before, actual).decode().strip()
            raise ValueError(
                f"Unrecorded changes in {entry['project']}:\n{files}\n"
                f"Use workspace.py capture {entry['project']} after reviewing them."
            )
        delta = b""
        if actual != desired:
            delta = git(
                project,
                "diff",
                "--no-renames",
                "--binary",
                "--full-index",
                actual,
                desired,
            )
            git(project, "apply", "--check", data=delta)
        plan.append((project, delta, previous, new))
    return plan


def device_working_tree(project, empty, names, *, worktree=None):
    root = worktree or project
    files = set()
    for name in names:
        relative = Path(name)
        path = root / relative
        if path.is_file() or path.is_symlink():
            # A directory can be replaced by a symlink while its old paths are known.
            if not any((root / parent).is_symlink() for parent in relative.parents):
                files.add(name)
    return working_tree(project, empty, files, tracked=False, worktree=worktree)


def tree_entries(project, tree):
    entries = git(project, "ls-tree", "-r", "-z", tree)
    return {
        os.fsdecode(path): entry
        for entry, path in (row.split(b"\t", 1) for row in entries.split(b"\0") if row)
    }


def check_device_extras(project, desired, desired_files, known):
    files = git(project, "ls-files", "-z", "--cached", "--others")
    extra = {os.fsdecode(name) for name in files.split(b"\0") if name} - known
    if not extra:
        return
    ignore = sorted(name for name in desired_files if Path(name).name == ".gitignore")
    with tempfile.TemporaryDirectory(prefix="athens-device-ignore-") as directory:
        if ignore:
            with index(project, desired) as env:
                git(
                    project,
                    "checkout-index",
                    f"--prefix={directory}/",
                    "--",
                    *ignore,
                    env=env,
                )
        result = subprocess.run(
            ["git", "-C", str(project), "check-ignore", "--no-index", "-z", "--stdin"],
            env=dict(os.environ, GIT_WORK_TREE=directory),
            input=b"\0".join(os.fsencode(name) for name in sorted(extra)) + b"\0",
            capture_output=True,
        )
    if result.returncode not in (0, 1):
        raise ValueError(result.stderr.decode())
    ignored = {os.fsdecode(name) for name in result.stdout.split(b"\0")}
    unmanaged = sorted(extra - ignored)
    if unmanaged:
        raise ValueError("Unrecorded device-tree files:\n" + "\n".join(unmanaged))


def device_diff(project, before, after):
    return git(
        project,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--binary",
        "--full-index",
        before,
        after,
    )


def shared_device_tree(source, target, empty):
    names = git(source, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    return device_working_tree(
        target,
        empty,
        (os.fsdecode(name) for name in names.split(b"\0") if name),
        worktree=source,
    )


def previous_device_trees(target, head, empty, entry, patches, local):
    baseline = local / "device-base"
    if baseline.exists():
        paths = {
            str(path.relative_to(baseline))
            for path in baseline.rglob("*")
            if path.is_file() or path.is_symlink()
        }
        yield device_working_tree(target, empty, paths, worktree=baseline)

    saved = local / "applied"
    legacy = saved_patch(saved, entry)
    if legacy:
        yield replay(target, head, legacy, skip_applied=True)
    snapshot = saved / "trees" / (DEVICE + ".json")
    if snapshot.exists():
        state = json.loads(snapshot.read_text())
        if state["base"] == head:
            try:
                yield (
                    git(
                        target,
                        "rev-parse",
                        "--verify",
                        "--quiet",
                        state["tree"] + "^{tree}",
                    )
                    .decode()
                    .strip()
                )
            except subprocess.CalledProcessError:
                pass

    # The build guide can leave a patched checkout before workspace configuration.
    for base in dict.fromkeys((head, entry.get("baseline"))):
        if base:
            try:
                tree = (
                    git(target, "rev-parse", "--verify", "--quiet", base + "^{tree}")
                    .decode()
                    .strip()
                )
                yield replay(target, tree, patches, skip_applied=True)
            except (ValueError, subprocess.CalledProcessError):
                continue


def device_plan(source, target, entry, patch_root, local):
    if entry.get("pinned_baseline"):
        revision = entry["baseline"]
        source_tip = git(source, "rev-parse", "HEAD").decode().strip()
        if source_tip != revision and subprocess.run(
            ["git", "-C", str(source), "merge-base", "--is-ancestor", revision, source_tip],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode != 0:
            raise ValueError(f"Device source {source} needs the pinned revision {revision}")
    head = check_base(target, entry)
    clean = git(target, "rev-parse", head + "^{tree}").decode().strip()
    empty = git(target, "mktree", data=b"").decode().strip()
    patches = load_patches(patch_root, entry)
    shared = shared_device_tree(source, target, empty)
    desired = replay(target, shared, patches, skip_applied=True)
    desired_files = tree_entries(target, desired)

    previous = local / "device-base.patch"
    if previous.exists():
        before_trees = (expected_tree(target, empty, previous.read_bytes()),)
    else:
        before_trees = previous_device_trees(target, head, empty, entry, patches, local)

    known = set(desired_files) | set(tree_entries(target, clean))
    before_files = [tree_entries(target, tree) for tree in dict.fromkeys(before_trees)]
    for files in before_files:
        known.update(files)
    check_device_extras(target, desired, desired_files, known)
    actual = device_working_tree(target, empty, known)
    actual_files = tree_entries(target, actual)
    changes = 0
    for name in sorted(known):
        current = actual_files.get(name)
        if current == desired_files.get(name):
            continue
        if actual != clean and not any(
            current == files.get(name) for files in before_files
        ):
            raise ValueError(f"Unrecorded device-tree change: {target / name}")
        changes += 1

    delta = device_diff(target, actual, desired) if changes else b""
    if delta:
        git(target, "apply", "--check", "--whitespace=nowarn", data=delta)
    return delta, changes, previous, device_diff(target, empty, desired)


def sync(config, check=False):
    tree, device = Path(config["tree"]), Path(config["device"])
    patch_root = ROOT / "patches"
    entries = json.loads((patch_root / "series.json").read_text())
    patches = patch_plan(
        tree,
        [entry for entry in entries if entry["project"] != DEVICE],
        patch_root,
        LOCAL / "applied",
    )
    entry = next((entry for entry in entries if entry["project"] == DEVICE), None)
    target = tree / DEVICE
    device_delta, changes, previous, snapshot = device_plan(
        device, target, entry or {"project": DEVICE, "patches": []}, patch_root, LOCAL
    )
    print(
        f"Sync: {changes} device files, {sum(bool(p[1]) for p in patches)} upstream projects"
    )
    if check:
        return
    for project, delta, saved, new in patches:
        if delta:
            git(project, "apply", "--whitespace=nowarn", data=delta)
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_bytes(new)
    if device_delta:
        git(target, "apply", "--whitespace=nowarn", data=device_delta)
    if not previous.exists() or previous.read_bytes() != snapshot:
        previous.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=previous.parent) as directory:
            pending = Path(directory) / previous.name
            pending.write_bytes(snapshot)
            pending.replace(previous)


def capture(config, name, include):
    patch_root = ROOT / "patches"
    series = patch_root / "series.json"
    series_text = series.read_text()
    entries = json.loads(series_text)
    entry = next((e for e in entries if e["project"] == name), None)
    if entry is None:
        raise ValueError("Register this project in patches/series.json first")
    for path in include:
        if Path(path).is_absolute() or ".." in Path(path).parts:
            raise ValueError(f"Expected a project-relative file: {path}")
    project = Path(config["tree"]) / name
    base = check_base(project, entry)
    patches = load_patches(patch_root, entry)
    paths = patch_paths(project, patches) | set(include)
    if name == DEVICE:
        empty = git(project, "mktree", data=b"").decode().strip()
        paths.update(tree_entries(project, base))
        base = shared_device_tree(Path(config["device"]), project, empty)
        paths.update(tree_entries(project, base))
        actual = device_working_tree(project, empty, paths)
    else:
        actual = working_tree(project, base, paths)
    if "patches" not in entry:
        patch = patch_root / entry["patch"]
        patch.write_bytes(
            git(project, "diff", "--binary", "--full-index", base, actual)
        )
    else:
        desired = replay(project, base, patches, skip_applied=True)
        delta = git(
            project, "diff", "--no-renames", "--binary", "--full-index", desired, actual
        )
        if not delta:
            print(f"No changes: {name}")
            return
        registered = entry["patches"]
        directory = (
            Path(registered[-1]).parent
            if registered
            else Path("topics") / name.replace("/", "_")
        )
        number = len(registered) + 1
        patch = patch_root / directory / f"{number:04d}-local.patch"
        while patch.exists():
            number += 1
            patch = patch_root / directory / f"{number:04d}-local.patch"
        patch.parent.mkdir(parents=True, exist_ok=True)
        registered.append(str(patch.relative_to(patch_root)))
        pending = None
        patch_created = False
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", dir=series.parent, delete=False
            ) as output:
                pending = Path(output.name)
                output.write(json.dumps(entries, indent=2) + "\n")
            pending.chmod(series.stat().st_mode & 0o777)
            with patch.open("xb") as output:
                patch_created = True
                output.write(delta)
            if series.read_text() != series_text:
                raise ValueError("Patch series changed during capture; retry")
            pending.replace(series)
        except (OSError, ValueError):
            if pending is not None:
                pending.unlink(missing_ok=True)
            if patch_created:
                patch.unlink(missing_ok=True)
            raise
    print(f"Captured {name} -> {patch.relative_to(ROOT)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("configure")
    setup.add_argument("--tree", required=True, type=Path)
    setup.add_argument("--device", required=True, type=Path)
    setup.add_argument("--stock", type=Path)
    setup.add_argument("--sdk", type=Path)
    commands.add_parser("status")
    commands.add_parser("sync")
    export = commands.add_parser("capture")
    export.add_argument("project")
    export.add_argument(
        "--include",
        action="append",
        default=[],
        help="New project-relative source file",
    )
    build = commands.add_parser("build")
    build.add_argument("--record-sources", action="store_true")
    build.add_argument("targets", nargs="*")
    commands.add_parser("camera")
    commands.add_parser("earbuds")
    commands.add_parser("vendor")
    args = parser.parse_args()
    if args.command == "configure":
        if not (args.tree / ".repo").is_dir():
            parser.error("--tree must be an existing repo checkout")
        git(args.device, "rev-parse", "--show-toplevel")
        config = {
            k: str(v.resolve()) for k, v in vars(args).items() if isinstance(v, Path)
        }
        path = LOCAL / "workspace.json"
        if path.exists() and json.loads(path.read_text()) != config:
            parser.error(
                "This repository already has a workspace; use a separate checkout for another tree"
            )
        LOCAL.mkdir(exist_ok=True)
        path.write_text(json.dumps(config, indent=2) + "\n")
        print(path)
        return
    config = json.loads((LOCAL / "workspace.json").read_text())
    if args.command == "capture":
        capture(config, args.project, args.include)
        return
    sync(config, check=args.command == "status")
    tree = Path(config["tree"])
    if args.command == "build":
        env = dict(os.environ, TREE=str(tree))
        options = ["--record-sources"] if args.record_sources else []
        subprocess.run(
            ["bash", str(ROOT / "tools/build.sh"), *options, *args.targets],
            env=env,
            check=True,
        )
    elif args.command == "camera":
        security = tree / "build/make/target/product/security"
        subprocess.run(
            [
                "python3",
                str(ROOT / "tools/prepare-miui-camera.py"),
                "--tree",
                str(tree),
                "--stock-apk",
                str(
                    Path(config["stock"]) / "product/priv-app/MiuiCamera/MiuiCamera.apk"
                ),
                "--build-tools",
                str(Path(config["sdk"]) / "build-tools/37.0.0"),
                "--key",
                os.environ.get("KEY", str(security / "platform.pk8")),
                "--cert",
                os.environ.get("CERT", str(security / "platform.x509.pem")),
                "--output",
                str(tree / "device/xiaomi/athens/camera/MiuiCamera.apk"),
            ],
            check=True,
        )
    elif args.command == "earbuds":
        subprocess.run(
            [
                "python3",
                str(tree / "device/xiaomi/athens/tools/prepare-earbuds.py"),
                "--stock",
                config["stock"],
                "--output",
                str(tree / "device/xiaomi/athens/earbuds/inputs"),
            ],
            check=True,
        )
    elif args.command == "vendor":
        subprocess.run(
            ["./extract-files.py", config["stock"]],
            cwd=tree / "device/xiaomi/athens",
            check=True,
        )


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        KeyError,
        FileNotFoundError,
        subprocess.CalledProcessError,
    ) as error:
        raise SystemExit(str(error)) from error
