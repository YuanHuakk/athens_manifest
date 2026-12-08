#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Apply device patches to the checked-out upstream revisions."""

import argparse
import json
import subprocess
from pathlib import Path

from patch_series import (
    check_base,
    git,
    load_patches,
    patch_paths,
    replay,
    working_tree,
)


def reverse_baseline_is_upstream(project, name, head, patches) -> bool:
    if git(project, "diff", "--cached", "--name-only", head, "--"):
        raise ValueError(f"Staged changes in {name}; commit or unstage them first")
    try:
        replay(project, head, patches, reverse=True)
    except ValueError:
        try:
            replay(project, head, patches)
        except ValueError as error:
            raise ValueError(
                f"Cannot reverse {name}: patch stack does not apply cleanly to {head}:\n"
                f"{error}"
            ) from error
        return False
    return True


def project_delta(tree, entry, patch_root, reverse) -> tuple[Path, bytes]:
    name = entry["project"]
    project = tree / name
    head = check_base(project, entry)
    if entry.get("pinned_baseline", False) and head != entry["baseline"]:
        raise ValueError(
            f"Sync {name} to pinned revision {entry['baseline']} before applying patches"
        )
    patches = load_patches(patch_root, entry)
    if reverse and reverse_baseline_is_upstream(project, name, head, patches):
        print(f"already upstream: {name}")
        return project, b""

    paths = patch_paths(project, patches)
    actual = working_tree(project, head, paths, tracked=False)
    operation = "reverse" if reverse else "apply"
    unchanged = "not applied" if reverse else "already applied"
    try:
        desired = replay(
            project, actual, patches, reverse=reverse, skip_applied=not reverse
        )
    except ValueError as error:
        # Later patches can change the lines that earlier patches would reverse.
        # Try the entire stack in the other direction before declaring a conflict.
        try:
            replay(project, actual, patches, reverse=not reverse)
        except ValueError:
            raise ValueError(
                f"Cannot {operation} {name} at {head}:\n{error}"
            ) from error
        desired = actual

    if actual == desired:
        print(f"{unchanged}: {name}")
        return project, b""

    delta = git(
        project,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--binary",
        "--full-index",
        actual,
        desired,
    )
    try:
        git(project, "apply", "--check", "--whitespace=nowarn", data=delta)
    except subprocess.CalledProcessError as error:
        raise ValueError(
            f"Cannot {operation} {name} at {head} in the working tree"
        ) from error
    print(f"ready: {name}")
    return project, delta


def apply_patches(
    tree: Path, series_path: Path, check_only: bool = False, reverse: bool = False
) -> None:
    pending = []
    seen = set()
    for entry in json.loads(series_path.read_text()):
        name = entry["project"]
        if name in seen:
            raise ValueError(f"Duplicate project in patch series: {name}")
        seen.add(name)
        project, delta = project_delta(tree, entry, series_path.parent, reverse)
        if delta:
            pending.append((project, delta))

    # Validate the whole series before changing any project.
    if check_only:
        return
    for project, delta in pending:
        git(project, "apply", "--whitespace=nowarn", data=delta)
    status = "Reversed" if reverse else "Applied"
    print(f"{status} patch stacks in {len(pending)} projects.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", required=True, type=Path)
    parser.add_argument("--check", action="store_true", help="Check without applying")
    parser.add_argument("--reverse", action="store_true", help="Remove applied patches")
    args = parser.parse_args()
    series_path = Path(__file__).resolve().parents[1] / "patches/series.json"
    try:
        apply_patches(args.tree.resolve(), series_path, args.check, args.reverse)
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
