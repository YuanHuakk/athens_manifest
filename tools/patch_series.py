# SPDX-License-Identifier: Apache-2.0
"""Replay project patches in isolated Git indexes."""

import contextlib
import os
import subprocess
import tempfile
from pathlib import Path


def git(project, *args, env=None, data=None):
    return subprocess.check_output(
        ["git", "-C", str(project), *args], env=env, input=data
    )


@contextlib.contextmanager
def index(project, base):
    with tempfile.TemporaryDirectory(prefix="athens-index-") as directory:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(directory) / "index"))
        git(project, "read-tree", base, env=env)
        yield env


def load_patches(root, entry):
    names = entry["patches"] if "patches" in entry else [entry["patch"]]
    patches = []
    for name in names:
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"Expected a patch path relative to {root}: {name}")
        data = (root / relative).read_bytes()
        if data.strip():
            patches.append((name, data))
    return tuple(patches)


def patch_paths(project, patches):
    paths = set()
    for _, patch in patches:
        # Git reports the destination of a rename. Inspect both directions.
        for direction in ((), ("--reverse",)):
            output = git(project, "apply", "--numstat", "-z", *direction, data=patch)
            paths.update(
                os.fsdecode(row.split(b"\t", 2)[2])
                for row in output.split(b"\0")
                if row
            )
    return paths


def working_tree(project, base, paths, *, tracked=True, worktree=None):
    with index(project, base) as env:
        if worktree is not None:
            env["GIT_WORK_TREE"] = str(worktree)
        if tracked:
            git(project, "add", "-u", "--", ".", env=env)
        if paths:
            names = b"".join(os.fsencode(path) + b"\0" for path in sorted(paths))
            git(
                project,
                "update-index",
                "--add",
                "--remove",
                "-z",
                "--stdin",
                env=env,
                data=names,
            )
        return git(project, "write-tree", env=env).decode().strip()


def check_base(project, entry):
    head = git(project, "rev-parse", "HEAD").decode().strip()
    base = entry.get("base_commit")
    if base is not None and head != base:
        raise ValueError(
            f"Wrong baseline: {entry['project']} (expected {base}, got {head})"
        )
    return head


def replay(project, base, patches, *, reverse=False, skip_applied=False):
    command = ["git", "-C", str(project), "apply", "--cached", "--whitespace=nowarn"]
    direction = ["--reverse"] if reverse else []
    opposite = [] if reverse else ["--reverse"]
    with index(project, base) as env:
        for name, patch in reversed(patches) if reverse else patches:
            result = subprocess.run(
                [*command, *direction], env=env, input=patch, capture_output=True
            )
            if result.returncode == 0:
                continue
            if skip_applied:
                alternate = subprocess.run(
                    [*command, *opposite, "--check"],
                    env=env,
                    input=patch,
                    capture_output=True,
                )
                if alternate.returncode == 0:
                    continue
            action = "reverse" if reverse else "apply"
            message = result.stderr.decode(errors="replace").rstrip()
            raise ValueError(
                f"Cannot {action} {name} in {project} at {base}:\n{message}"
            )
        return git(project, "write-tree", env=env).decode().strip()
