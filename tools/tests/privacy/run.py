#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Host tests for the real Settings patch and the HFCL store. No device or network."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
PATCHES = HERE.parents[2] / "patches"
SETTINGS = Path("src/com/android/settings")
CLASSES = ("privacy/ClipboardReadPolicy", "privacy/PrivacyAccess", "privacy/PrivacyControl",
           "datausage/NetworkAccessPolicy")
RES = "res/{}/athens_privacy_strings.xml"


def unpack(tmp):
    project = next(x for x in json.loads((PATCHES / "series.json").read_text())
                   if x["project"] == "packages/apps/Settings")
    patch, = [PATCHES / x for x in project["patches"] if "privacy-manage-app" in x]
    paths = [f"{SETTINGS}/{name}.java" for name in CLASSES]
    paths += [RES.format(q) for q in ("values", "values-zh-rCN")]
    subprocess.run(["git", "apply", "--no-index", "--whitespace=error",
                    *(f"--include={p}" for p in paths), patch], cwd=tmp, check=True)
    return [tmp / p for p in paths if p.endswith(".java")]


def resources(tmp):
    def parse(folder):
        return {x.get("name"): x for x in ET.parse(tmp / RES.format(folder)).getroot()}

    base, cn = parse("values"), parse("values-zh-rCN")
    assert base.keys() == cn.keys(), base.keys() ^ cn.keys()
    constants, arrays, values = [], [], []
    for number, (name, element) in enumerate(base.items(), 1):
        other = cn[name]
        assert element.tag == other.tag and len(element) == len(other), name
        args = lambda e: sorted(re.findall(r"%\d+\$[ds]", "".join(e.itertext())))
        assert args(element) == args(other), name
        if element.tag == "string":
            constants.append(f"public static final int {name} = {number};")
        else:
            assert element.tag == "string-array" and len(element), name
            arrays.append(f"public static final int {name} = {number};")
            values.append(f"case {number}: return new String[] "
                          + "{" + ", ".join(json.dumps(i.text) for i in element) + "};")
    path = tmp / "R.java"
    path.write_text("package com.android.settings;\npublic final class R {\n"
                    "public static final class string {\n" + "\n".join(constants)
                    + "\n}\npublic static final class array {\n" + "\n".join(arrays)
                    + "\n}\npublic static String[] items(int id) { switch (id) {\n"
                    + "\n".join(values) + "\ndefault: throw new AssertionError(id); } }\n}\n")
    print(f"Bilingual resource lookup and format arguments OK ({len(base)} entries)", flush=True)
    return path


def host_source(path, tmp):
    # Redirect imports only. Compile the exact policy implementations, including identity checks.
    text = re.sub(r"(?m)^(import (?:static )?)(?:android|com\.android\.(?:settingslib|server))"
                  r"\.(?:[a-z]+\.)*(?=[A-Z])", r"\1fixtures.Platform.", path.read_text())
    out = tmp / path.name
    out.write_text(text)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tree", type=Path, help="Android root with HFCL and JDK 21 prebuilts")
    args = parser.parse_args()
    tree = args.tree.resolve()
    hfcl = tree / "vendor/xiaomi/hyperos_compat"
    jdk = tree / "prebuilts/jdk/jdk21/linux-x86/bin"
    libs = tree / "prebuilts/devtools/tools/lib"
    with tempfile.TemporaryDirectory(prefix="athens-policy-") as scratch:
        tmp = Path(scratch)
        cp = f"{tmp}:{libs}/junit-4.12.jar:{libs}/hamcrest-core-1.3.jar"
        sources = unpack(tmp)
        sensors = hfcl / "services/java/com/android/server/sensors"
        sources += [sensors / name for name in ("MotionWindow.java", "MotionPolicyStore.java",
                                               "AthensMotionController.java")]
        subprocess.run([jdk / "javac", "-Xlint:all,-classfile", "-Werror", "-cp", cp, "-d", tmp,
                        resources(tmp), *sorted(HERE.glob("*.java")),
                        hfcl / "privacy/java/org/infinityx/miuicompat/privacy/MotionPolicy.java",
                        *(host_source(path, tmp) for path in sources)], cwd=tmp, check=True)
        subprocess.run([jdk / "java", "-cp", cp, "org.junit.runner.JUnitCore",
                        "com.android.settings.privacy.PrivacyPolicyTest",
                        "com.android.server.sensors.MotionStoreTest",
                        "com.android.server.sensors.MotionControllerTest"], cwd=tmp, check=True)


if __name__ == "__main__":
    main()
