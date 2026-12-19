#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare the packaged Athens network inputs offline. No device or network requests."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET
from zipfile import ZipFile


# Never emit APN credentials, SIM identifiers or MVNO match values.
APN_FIELDS = ("mnc", "carrier_id", "mvno_type", "mvno_match_data", "apn", "protocol",
              "roaming_protocol", "bearer", "bearer_bitmask", "network_type_bitmask",
              "infrastructure_bitmask", "carrier_enabled", "mmsc", "mmsproxy", "mmsport",
              "apn_set_id", "proxy", "port", "authtype", "mtu", "mtu_v4", "mtu_v6")
PACKAGES = {
    "carrier": "system_ext/priv-app/CarrierConfig/CarrierConfig.apk",
    "provider": "system/priv-app/TelephonyProvider/TelephonyProvider.apk",
    "network": "system/priv-app/NetworkStack/NetworkStack.apk",
    "network_overlay": "product/overlay/NetworkStackOverlay.apk",
    "portal": "system/app/CaptivePortalLogin/CaptivePortalLogin.apk",
    "telephony_overlay": "vendor/overlay/TelephonyResXiaomi.apk",
    "wifi": "system/apex/com.android.wifi.capex",
    "permission": "system/apex/com.android.permission.capex",
    "tethering": "system/apex/com.android.tethering.capex",
    "telephonycore": "system/apex/com.android.telephonycore.capex",
}


def run(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def rows(path):
    result = set()
    for apn in ET.parse(path).getroot().findall("apn"):
        if apn.get("mcc") != "460" or apn.get("carrier_enabled", "true") == "false":
            continue
        fields = tuple(apn.get(key, "") for key in APN_FIELDS)
        types = tuple(sorted({t.strip().lower() for t in apn.get("type", "").split(",")
                              if t.strip()}))
        result.add((fields, types))
    return result


def operators(provider):
    # Only unconditional tuples. A SIM-specific match would require information we don't collect.
    result = {}
    with ZipFile(provider) as archive:
        text = archive.read("assets/carrier_list.textpb").decode()
    for block in re.split(r"(?m)^carrier_id\s*\{", text):
        cid = re.search(r"canonical_id:\s*(\d+)", block)
        if not cid:
            continue
        for record in re.findall(r"carrier_attribute\s*\{([^}]+)\}", block):
            if set(re.findall(r"(\w+)\s*:", record)) != {"mccmnc_tuple"}:
                continue
            for mnc in re.findall(r'mccmnc_tuple:\s*"460(\d+)"', record):
                result.setdefault(mnc, set()).add(cid.group(1))
    return result


def apn_summary(apns, peer, ids):
    """Match the MNO and carrier-ID fallback branches, without assuming an actual subscription."""
    table = {}
    for mnc in sorted({k[0] for k, _ in apns | peer} | set(ids)):
        direct = [types for k, types in apns if k[0] == mnc and not k[2]]
        by_id = [types for k, types in apns if not k[2] and k[1] in ids.get(mnc, ())]
        candidates = direct if direct else by_id
        table["460" + mnc] = {
            "mno_rows": len(direct),
            "carrier_ids": sorted(ids.get(mnc, ())),
            "source": "direct" if direct else "carrier_id_candidate" if by_id else "unresolved",
            "types": sorted({name for group in candidates for name in group}),
        }
    return {"unique_rules": len(apns), "profile_only": len(apns - peer), "plmns": table}


def raw_value(line):
    raw = re.search(r'\(Raw: "(.*)"\)$', line)
    return raw.group(1) if raw else line.partition("=")[2].strip('"')


def vendor_rules(text, device="athens"):
    """Keep all match conditions and array items. Do not merge unrelated carrier fragments."""
    rules = {}
    for block in re.split(r"(?m)^    E: carrier_config \(line=\d+\)", text)[1:]:
        selectors = {}
        values = {}
        current = None
        for line in block.splitlines():
            if line.startswith("      A: "):
                selectors[line.strip().split("=", 1)[0][3:]] = raw_value(line)
            elif line.startswith("          A: name="):
                current = raw_value(line)
                values[current] = []
            elif current is not None and line.strip().startswith("A: value="):
                values[current].append(raw_value(line))
            elif current is not None and line.strip().startswith("T: "):
                values[current].append(line.strip()[3:])
        if selectors.pop("device", device).lower() != device.lower():
            continue
        if selectors.get("mcc") == "460":
            rules.setdefault(tuple(sorted(selectors.items())), {}).update(values)
    if not rules:
        raise ValueError("No MCC 460 carrier rules parsed. Check the aapt2 xmltree format.")
    return rules


def changed_keys(left, right):
    result = {}
    for selector in left.keys() | right.keys():
        a, b = left.get(selector, {}), right.get(selector, {})
        label = "460" + dict(selector).get("mnc", "*")
        for name in a.keys() | b.keys():
            if a.get(name) != b.get(name):
                result.setdefault(name, set()).add(label)
    return {name: sorted(result[name]) for name in sorted(result)}


def portal_resources(text):
    result = {}
    name = key = None
    for line in text.splitlines():
        entry = re.match(r"    resource \S+ \w+/(\w+)", line)
        if entry:
            name = entry.group(1)
            if "captive_portal" not in name and name not in (
                    "config_no_sim_card_uses_neighbor_mcc", "config_dhcp_client_hostname"):
                name = None
        if not name:
            continue
        if line.startswith("      ("):
            key = None
        value = re.match(r"      \((|mcc460)\) (.+)", line)
        if value:
            key = name + ("/460" if value.group(1) else "")
            result[key] = value.group(2).strip('"')
        elif key and line.startswith("        ["):
            result[key] = json.loads(line.strip())
    return result


def inventory(aapt2, apksigner, path):
    package = run(aapt2, "dump", "badging", path).splitlines()[0]
    info = dict(re.findall(r"\s(name|versionCode|versionName)='([^']*)'", package))
    if not info.get("name") or not info.get("versionCode"):
        raise ValueError(f"Missing package metadata for {path.name}")
    with path.open("rb") as source:
        info["sha256"] = hashlib.file_digest(source, "sha256").hexdigest()
    if apksigner:
        cert = run(apksigner, "verify", "--print-certs", path)
        info["signer_sha256"] = re.findall(r"certificate SHA-256 digest: ([a-fA-F0-9]+)", cert)
    return info


def extract(root, stock, aapt2, apksigner, carrier_overlay=None):
    def resolve(relative):
        part, rest = relative.split("/", 1)
        return root / (part if stock else part.upper()) / rest

    paths = {name: resolve(relative) for name, relative in PACKAGES.items()}
    paths["carrier_overlay"] = carrier_overlay or resolve(
        "product/overlay/CarrierConfigResCommon_Sys.apk" if stock
        else "odm/overlay/CarrierConfigOverlayXiaomi.apk")
    for app in ("CarrierStudioApn", "CarrierStudioCarrierConfig", "CarrierStudioEcc"):
        paths[app] = resolve(f"system_ext/priv-app/{app}/{app}.apk")
    packages = {name: inventory(aapt2, apksigner, path) for name, path in paths.items()
                if path.exists()}
    config = vendor_rules(run(aapt2, "dump", "xmltree", "--file", "res/xml/vendor.xml",
                              paths["carrier_overlay"]))
    resources = {name: portal_resources(run(aapt2, "dump", "resources", paths[name]))
                 for name in ("network", "network_overlay")}
    if "default_captive_portal_http_url/460" not in resources["network"]:
        raise ValueError("Expected MCC 460 NetworkStack resources")
    report = {"packages": packages, "mcc460_selectors": len(config), "portal": resources}
    return report, rows(resolve("product/etc/apns-conf.xml")), operators(paths["provider"]), config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-files", required=True, type=Path,
                        help="Extracted target_files directory with SYSTEM, PRODUCT, ODM etc.")
    parser.add_argument("--stock", type=Path, required=True, help="Extracted stock partitions")
    parser.add_argument("--aapt2", default="aapt2")
    parser.add_argument("--carrier-overlay", type=Path,
                        help="Evaluate this candidate RRO against the target instead of the original")
    parser.add_argument("--apksigner", help="Optional local apksigner for certificate verification")
    args = parser.parse_args()
    target, ta, ti, tc = extract(args.target_files, False, args.aapt2, args.apksigner,
                                 args.carrier_overlay)
    stock, sa, si, sc = extract(args.stock, True, args.aapt2, args.apksigner)
    target["apns"] = apn_summary(ta, sa, ti)
    stock["apns"] = apn_summary(sa, ta, si)
    print(json.dumps({"target": target, "stock": stock, "carrier_differences": changed_keys(tc, sc)},
                     indent=2, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
