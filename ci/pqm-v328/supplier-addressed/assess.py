"""Classify the unchanged run, bind the existing keyboard assertion when justified, and verify trials."""

import argparse
import difflib
import json
import re
from pathlib import Path


def records(directory):
    path = directory / "scroll.ndjson"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def event(record, kind):
    mode = record["snapshot"]["mode"]
    return next((entry for entry in reversed(record["trace"])
                 if entry["mode"] == mode and entry["type"] == kind and entry.get("key") == record["stage"]), None)


def classify(directory, exit_code):
    if exit_code == 0:
        verify(directory, scoped=False)
        return "baseline_pass_cause_unconfirmed"

    entries = records(directory)
    if not entries:
        return "stop_missing_browser_evidence"
    last = entries[-1]
    error = last.get("error", {})
    if (last["outcome"] != "FAIL" or last["stage"] != "End" or error.get("name") != "TimeoutError"
            or "page.waitForFunction: Timeout 30000ms exceeded" not in error.get("message", "")
            or not re.search(r"presentation \(.*supplier-acceptance\.cjs:114:16\)", error.get("stack", ""))):
        return "stop_different_failure"
    if not last.get("snapshot") or not last.get("trace"):
        return "stop_missing_browser_evidence"
    before = event(last, "before-key")
    key = event(last, "keydown")
    at_timeout = last["snapshot"]
    if not before or not key or not key["trusted"] or not at_timeout.get("panelVisible"):
        return "stop_inconclusive_end_timeout"
    if before["activeIsRegion"] and not key["targetInRegion"]:
        return "confirmed_test_unscoped_keyboard"
    if (key["targetInRegion"] and not at_timeout["firstIsRegion"] and at_timeout["lastRowFullyVisible"]
            and at_timeout["scrollTop"] > 0 and at_timeout["scrollHeight"] - at_timeout["scrollTop"] - at_timeout["clientHeight"] < 2
            and (at_timeout["firstScrollTop"] <= 0
                 or at_timeout["firstScrollHeight"] - at_timeout["firstScrollTop"] - at_timeout["firstClientHeight"] >= 2)):
        return "confirmed_test_global_selector"
    return "stop_inconclusive_end_timeout"


def verify(directory, scoped):
    entries = records(directory)
    observed = [(line.get("snapshot", {}).get("mode"), line["stage"], line["outcome"]) for line in entries]
    expected = [(mode, key, "PASS") for mode in ("light", "dark") for key in ("End", "Home")]
    if observed != expected:
        raise ValueError(f"Expected successful End/Home under both themes; observed {observed}")
    for entry in entries:
        snapshot = entry["snapshot"]
        pressed = event(entry, "keydown")
        if not pressed or not pressed["trusted"] or not snapshot["panelVisible"]:
            raise ValueError(f"Missing trusted keyboard input or visible pane for {entry['stage']} and {snapshot['mode']}")
        if scoped and not pressed["targetInRegion"]:
            raise ValueError(f"Scoped key was delivered outside of the panel: {pressed['target']}")
        if entry["stage"] == "End" and not snapshot["lastRowFullyVisible"]:
            raise ValueError(f"Last row was not fully visible: {snapshot}")
    if "SUPPLIER_BROWSER=PASS (admin, officer, viewer; both themes; 107 rows)" not in (
            directory / "browser.log").read_text(encoding="utf-8"):
        raise ValueError("Missing original complete acceptance marker")
    if not (directory / "artifacts" / "PQM-V32.8-Supplier-Browser-Results.json").is_file():
        raise ValueError("Missing original results JSON")


def adapt(source, destination, patch):
    original = source.read_bytes().decode("utf-8")
    result = original
    for old, new in (
        ("    await pane.focus();\n    await page.keyboard.press('End');\n"
         "    await page.waitForFunction(()=>{const p=document.querySelector('.supplier-table-scroll');return p.scrollTop>0&&p.scrollHeight-p.scrollTop-p.clientHeight<2;});",
         "    await pane.focus();\n    const paneHandle=await pane.elementHandle();\n"
         "    await pane.press('End');\n"
         "    await page.waitForFunction(p=>p.scrollTop>0&&p.scrollHeight-p.scrollTop-p.clientHeight<2,paneHandle);"),
        ("    await page.keyboard.press('Home');\n"
         "    await page.waitForFunction(()=>document.querySelector('.supplier-table-scroll').scrollTop<2);",
         "    await pane.press('Home');\n"
         "    await page.waitForFunction(p=>p.scrollTop<2,paneHandle);\n"
         "    await paneHandle.dispose();"),
    ):
        if result.count(old) != 1:
            raise ValueError("The pinned browser test differs from the expected original")
        result = result.replace(old, new, 1)
    if result.count("    assert(bottom.visible);") != 1:
        raise ValueError("Original full-row visibility assertion missing")
    destination.write_bytes(result.encode("utf-8"))
    patch.write_text("".join(difflib.unified_diff(original.splitlines(keepends=True),
                                                 result.splitlines(keepends=True),
                                                 fromfile="a/supplier-acceptance.cjs",
                                                 tofile="b/supplier-acceptance.cjs")), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="mode", required=True)
    baseline = sub.add_parser("classify")
    baseline.add_argument("directory", type=Path)
    baseline.add_argument("exit_code", type=int)
    trial = sub.add_parser("verify")
    trial.add_argument("directory", type=Path)
    trial.add_argument("--scoped", action="store_true")
    fix = sub.add_parser("adapt")
    for name in ("source", "destination", "patch"):
        fix.add_argument(name, type=Path)
    args = parser.parse_args()
    if args.mode == "classify":
        print(classify(args.directory, args.exit_code))
    elif args.mode == "verify":
        verify(args.directory, args.scoped)
    else:
        adapt(args.source, args.destination, args.patch)


if __name__ == "__main__":
    main()
