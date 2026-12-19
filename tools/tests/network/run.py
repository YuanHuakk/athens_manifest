#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Offline parser tests and optional R6.1 / 406 APK regression for Athens."""

import argparse
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest import mock
from zipfile import ZipFile

TOOL = Path(__file__).resolve().parents[2] / "audit-cn-network.py"
SPEC = importlib.util.spec_from_file_location("audit", TOOL)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


class NetworkInputs(unittest.TestCase):
    def test_compile_sdk_codename_cannot_overwrite_package_name(self):
        metadata = ("package: name='com.android.phone' versionCode='37' versionName='17' "
                    "compileSdkVersion='37' compileSdkVersionCodename='17'")
        with mock.patch.object(audit, "run", return_value=metadata):
            info = audit.inventory("aapt2", None, Path(__file__))
        self.assertEqual("com.android.phone", info["name"])
        self.assertEqual("37", info["versionCode"])

    def test_apn_selection_and_redaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            xml = Path(tmp) / "apns.xml"
            xml.write_text("""<apns>
                <apn mcc="460" mnc="01" carrier_id="7" type="ims,default" password="secret" />
                <apn mcc="460" mnc="01" carrier_id="7" type="DEFAULT, ims,,ims"/>
                <apn mcc="460" mnc="01" carrier_id="7" type="mms" />
                <apn mcc="460" mnc="01" carrier_id="7" type="mms" network_type_bitmask="14"/>
                <apn mcc="460" mnc="01" carrier_enabled="false" type="supl"/>
                <apn mcc="460" mnc="06" carrier_id="7" type="dun"
                     mvno_type="spn" mvno_match_data="sensitive"/>
                <apn mcc="222" mnc="06" type="default"/>
            </apns>""")
            rows = audit.rows(xml)
            self.assertEqual(4, len(rows))
            report = audit.apn_summary(rows, set(), {"06": {"7"}, "99": {"8"}})
            self.assertNotIn("secret", json.dumps(report))
            self.assertNotIn("sensitive", json.dumps(report))
            plmns = report["plmns"]
            self.assertEqual("carrier_id_candidate", plmns["46006"]["source"])
            self.assertEqual(["default", "ims", "mms"], plmns["46006"]["types"])
            self.assertEqual("unresolved", plmns["46099"]["source"])
            xml.write_text('<apns><apn mcc="460" mnc="06" type="default"/></apns>')
            direct = audit.apn_summary(rows | audit.rows(xml), set(), {"06": {"7"}})
            self.assertEqual(["default"], direct["plmns"]["46006"]["types"])

    def test_only_unconditional_carrier_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            apk = Path(tmp) / "provider.apk"
            with ZipFile(apk, "w") as archive:
                archive.writestr("assets/carrier_list.textpb", '''carrier_id {
                    canonical_id: 7
                    carrier_attribute { mccmnc_tuple: "46001" mccmnc_tuple: "46006" }
                    carrier_attribute { mccmnc_tuple: "46099" gid1: "X" }
                }
carrier_id {
                    canonical_id: 8
                    carrier_attribute { mccmnc_tuple: "22206" }
                }''')
            self.assertEqual({"01": {"7"}, "06": {"7"}}, audit.operators(apk))

    def test_filters_leading_zero_and_append_order(self):
        def fragment(value, device=""):
            return f'''    E: carrier_config (line=1)
      A: mcc=460 (Raw: "460")
      A: mnc=0 (Raw: "00")
{device}
        E: boolean (line=2)
          A: name="example_bool"
          A: value={value}
'''
        text = fragment("false") + fragment("true", '      A: device="ATHENS"')
        before = audit.vendor_rules(text, "other")
        after = audit.vendor_rules(text)
        self.assertEqual({"example_bool": ["46000"]}, audit.changed_keys(before, after))
        with self.assertRaises(ValueError):
            audit.vendor_rules("unknown format")

    def test_non_chinese_resource_qualifier_does_not_replace_460(self):
        result = audit.portal_resources("""    resource 0x01 array/default_captive_portal_fallback_urls
      () (array) size=1
        ["default"]
      (mcc460) (array) size=1
        ["cn"]
      (mcc222) (array) size=1
        ["other"]
    resource 0x02 bool/config_no_sim_card_uses_neighbor_mcc
      () false""")
        self.assertEqual(["cn"], result["default_captive_portal_fallback_urls/460"])
        self.assertEqual(["default"], result["default_captive_portal_fallback_urls"])
        self.assertEqual("false", result["config_no_sim_card_uses_neighbor_mcc"])


def probe_offline(tree):
    """Test this checkout's URL precedence, region selection and HTTP result classification."""
    ns = tree / "packages/modules/NetworkStack"
    source = (ns / "src/com/android/server/connectivity/NetworkMonitor.java").read_text()
    methods = []
    for name in ("getContextByMccMnc", "getCustomizedContextOrDefault", "getSettingFromResource",
                 "getProbeUrlArrayConfig", "convertStrings", "sendHttpProbe",
                 "matchesHttpContentLength"):
        starts = list(re.finditer(r"(?m)^    (?:private |protected |public )?(?:<[A-Z]> )?"
                                  r"[\w\[\]]+ " + name + r"\(", source))
        # For the array overload use the actual default values, not the resource ID wrapper.
        if not starts:
            raise ValueError(f"NetworkMonitor source no longer contains {name}")
        start = starts[-1].start()
        methods.append(source[start:source.index("\n    }", start) + 6])
    template = Path(__file__).with_name("NetworkProbe.java.in").read_text()
    java = tree / "prebuilts/jdk/jdk21/linux-x86/bin"
    common = ns / "common/captiveportal/src/android/net/captiveportal"
    android = (tree / "prebuilts/misc/common/robolectric/android-all"
               / "android-all-16-robolectric-13921718.jar")
    annotation = (tree / "prebuilts/sdk/current/androidx/m2repository/androidx/annotation"
                  / "annotation-jvm/1.10.0/annotation-jvm-1.10.0.jar")
    with tempfile.TemporaryDirectory(prefix="athens-probe-") as work:
        probe = Path(work) / "NetworkProbe.java"
        probe.write_text(template.replace("// METHODS", "\n".join(methods)))
        cp = f"{work}:{android}:{annotation}"
        subprocess.run([java / "javac", "-proc:none", "-Xlint:none", "-cp", cp, "-d", work,
                        probe, common / "CaptivePortalProbeResult.java",
                        common / "CaptivePortalProbeSpec.java"], check=True)
        subprocess.run([java / "java", "-ea", "-cp", cp, "NetworkProbe"], check=True)


def verify_packages(args):
    def vendor(file):
        return audit.run(args.aapt2, "dump", "xmltree", "--file", "res/xml/vendor.xml", file)

    original = vendor(args.target_files / "ODM/overlay/CarrierConfigOverlayXiaomi.apk")
    candidate = vendor(args.carrier_overlay)
    stock = vendor(args.stock / "product/overlay/CarrierConfigResCommon_Sys.apk")
    assert audit.vendor_rules(original, "other") == audit.vendor_rules(candidate, "other")
    shared = ["460" + mnc for mnc in "00 01 02 03 04 05 06 07 08 09 11 12 13 15".split()]
    mobile = ["460" + mnc for mnc in "00 02 04 07 08 13".split()]
    expected = {
        "supports_customized_ringing_signal_bool": shared,
        "supports_video_back_tone_bool": shared,
        "supports_unidirectional_video_service_bool": mobile,
        "carrier_support_video_service_numbers": mobile,
    }
    changed = audit.changed_keys(audit.vendor_rules(original), audit.vendor_rules(candidate))
    assert expected == changed, changed
    remaining = audit.changed_keys(audit.vendor_rules(candidate), audit.vendor_rules(stock))
    assert not remaining.keys() & expected.keys(), remaining
    apns = audit.rows(args.target_files / "PRODUCT/etc/apns-conf.xml")
    ids = audit.operators(args.target_files / audit.PACKAGES["provider"].replace("system/", "SYSTEM/"))
    table = audit.apn_summary(apns, set(), ids)["plmns"]
    for plmn in ("46000", "46001", "46003", "46006", "46015"):
        assert {"default", "ims", "mms"} <= set(table[plmn]["types"]), plmn
    assert table["46006"]["source"] == "carrier_id_candidate"
    print("Offline R6.1/406 check OK: only four intended keys, no change to other devices,"
          " APN service candidates present for all four networks.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", type=Path, help="Run offline NetworkMonitor cases with this Android tree")
    parser.add_argument("--target-files", type=Path)
    parser.add_argument("--carrier-overlay", type=Path)
    parser.add_argument("--stock", type=Path)
    parser.add_argument("--aapt2", default="aapt2")
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(NetworkInputs)
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        raise SystemExit(1)
    if args.tree:
        probe_offline(args.tree.resolve())
    if any((args.target_files, args.carrier_overlay, args.stock)):
        if not all((args.target_files, args.carrier_overlay, args.stock)):
            parser.error("Provide --target-files, --carrier-overlay and --stock together")
        verify_packages(args)
