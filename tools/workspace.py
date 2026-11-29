#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Sync the development repositories into an existing PixelOS work tree."""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from patch_series import (
    check_base,
    git,
    load_patches,
    patch_paths,
    replay,
    working_tree,
)

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"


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
    actual = working_tree(project, base, paths | set(snapshot.get("paths", ())))
    try:
        desired = replay(project, base, patches, skip_applied=True)
    except ValueError:
        # A previously patched checkout can still have an older HEAD than the
        # series baseline. Treat it as current only if the complete tree agrees.
        baseline = entry.get("baseline")
        if not baseline or baseline == base:
            raise
        desired = replay(project, baseline, patches)
        newer_paths = git(
            project, "diff", "--no-renames", "--name-only", "-z", base, desired
        )
        paths.update(os.fsdecode(path) for path in newer_paths.split(b"\0") if path)
        actual = working_tree(project, base, paths | set(snapshot.get("paths", ())))
        if actual != desired:
            raise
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


def source_files(repository):
    names = git(
        repository, "ls-files", "-z", "--cached", "--others", "--exclude-standard"
    )
    return {
        n.decode()
        for n in names.split(b"\0")
        if n and os.path.lexists(repository / n.decode())
    }


def contents(path):
    if path.is_symlink():
        return ("link", os.readlink(path))
    if path.is_file():
        return ("file", path.stat().st_mode & 0o111, path.read_bytes())
    return None


def copy_file(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_symlink():
        target.unlink()
    if source.is_symlink():
        if target.exists():
            target.unlink()
        target.symlink_to(os.readlink(source))
    else:
        shutil.copy2(source, target)


def device_plan(source, target, baseline):
    names = source_files(source)
    previous = {
        str(p.relative_to(baseline))
        for p in baseline.rglob("*")
        if p.is_file() or p.is_symlink()
    }
    extra = []
    for directory, directories, files in os.walk(target):
        directories[:] = [name for name in directories if name != ".git"]
        for name in files:
            relative = str((Path(directory) / name).relative_to(target))
            if relative not in names | previous and relative != ".git":
                extra.append(relative)
    if extra:
        result = subprocess.run(
            ["git", "-C", str(source), "check-ignore", "--no-index", "-z", "--stdin"],
            input=b"\0".join(name.encode() for name in extra) + b"\0",
            capture_output=True,
        )
        if result.returncode not in (0, 1):
            raise ValueError(result.stderr.decode())
        ignored = set(result.stdout.decode().split("\0"))
        unmanaged = sorted(set(extra) - ignored)
        if unmanaged:
            raise ValueError("Unrecorded device-tree files:\n" + "\n".join(unmanaged))
    plan = []
    for name in sorted(names | previous):
        desired = contents(source / name) if name in names else None
        current = contents(target / name)
        old = contents(baseline / name)
        if current != desired and current != old:
            raise ValueError(f"Unrecorded device-tree change: {target / name}")
        if current != desired:
            plan.append((name, name in names))
    return names, plan


def sync(config, check=False):
    tree, device = Path(config["tree"]), Path(config["device"])
    entries = json.loads((ROOT / "patches/series.json").read_text())
    patches = patch_plan(tree, entries, ROOT / "patches", LOCAL / "applied")
    target = tree / "device/xiaomi/athens"
    baseline = LOCAL / "device-base"
    names, changes = device_plan(device, target, baseline)
    print(
        f"Sync: {len(changes)} device files, {sum(bool(p[1]) for p in patches)} upstream projects"
    )
    if check:
        return
    for project, delta, saved, new in patches:
        if delta:
            git(project, "apply", "--whitespace=nowarn", data=delta)
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_bytes(new)
    for name, present in changes:
        if present:
            copy_file(device / name, target / name)
        else:
            (target / name).unlink(missing_ok=True)
    if baseline.exists():
        shutil.rmtree(baseline)
    for name in names:
        copy_file(device / name, baseline / name)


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
    actual = working_tree(project, base, patch_paths(project, patches) | set(include))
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
    build.add_argument("targets", nargs="*", default=["pixelos"])
    commands.add_parser("camera")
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
        subprocess.run(
            ["bash", str(ROOT / "tools/build.sh"), *(args.targets or ["pixelos"])],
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
