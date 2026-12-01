"""Fail-closed current-candidate and exact V31.1 history routing for V31.2."""
from __future__ import annotations

import hashlib
import json
import os
import argparse
import ast
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
CONTRACT_PATH = "validation/v31_2/contract.json"
HISTORY_TARGET_SUFFIX = (
    "SandboxEdrReviewTests.test_google_grid_requires_kyiv_timezone_and_preserves_cell_presence"
)
V311_PINNED_RUNNER_TEST_IDS = (
    "test_edr_sync_v2.EdrSyncV2Tests.test_active_registry_evidence_and_newer_profile_form_canonical_projection",
    "test_edr_sync_v2.EdrSyncV2Tests.test_latest_verification_keeps_date_and_officer_from_same_event",
    "test_edr_sync_v2.EdrSyncV2Tests.test_newer_admission_beats_older_google_event",
    "test_permanent_edr_sync_safety.PermanentSyncSafetyTests.test_controlled_factual_wins_same_day_and_older_ordinary_status",
    "test_permanent_edr_sync_safety.PermanentSyncSafetyTests.test_fop_equal_timestamp_fills_only_blank_names_and_is_idempotent",
    "test_permanent_edr_sync_safety.PermanentSyncSafetyTests.test_same_day_google_date_only_is_midnight_and_cannot_replace_later_check",
    "test_sandbox_edr_review.SandboxEdrReviewTests.test_google_grid_requires_kyiv_timezone_and_preserves_cell_presence",
)
V311_PINNED_DIRECT_TEST_IDS = (
    "test_google_alignment_backend.GoogleAlignmentBackend.test_grid_reader_preserves_literal_code_and_hidden_verification_seconds",
    "validation.local_release_20260911.test_google_runtime.GoogleRuntimeTests.test_conflict_xlsx_real_preview_matches_sheet_and_row_identity",
    "validation.local_release_20260911.test_google_runtime.GoogleRuntimeTests.test_conflict_xlsx_http_export_contains_all_preview_conflicts",
    "test_google_oauth_hotfix.GoogleOAuthHotfixTests.test_conflict_xlsx_real_preview_matches_sheet_and_row_identity",
    "test_google_oauth_hotfix.GoogleOAuthHotfixTests.test_conflict_xlsx_http_export_contains_all_preview_conflicts",
)
V311_PINNED_ROOT_ALIAS_TEST_IDS = (
    "test_google_runtime.GoogleRuntimeTests.test_conflict_xlsx_real_preview_matches_sheet_and_row_identity",
    "test_google_runtime.GoogleRuntimeTests.test_conflict_xlsx_http_export_contains_all_preview_conflicts",
)
V311_PRE_FOLLOWUP_TEST_ID = (
    "test_release_gate_infrastructure.ReleaseGateInfrastructureTests."
    "test_v311_route_is_active_and_negative_mutations_fail_closed"
)
V311_PRE_FOLLOWUP_COMMIT = "9c71c52bb4e7698a80b85577dc4caad6d220e60e"
V311_PRE_FOLLOWUP_TREE = "c0c6c866daa8eff5a6e1bbe2c50085011f8226d1"
V311_PRE_FOLLOWUP_TEST_PATH = "test_release_gate_infrastructure.py"
V311_PRE_FOLLOWUP_TEST_BLOB = "557a9198b8971baf75f4e058398aa007b0a8c1ed"
V311_PRE_FOLLOWUP_TEST_RAW_SHA256 = "58b914372ea321db8632dd57a324717b09b0310b45192cc96773fc686292037a"
V31_PINNED_TEST_IDS = (
    "test_google_writer_integrated_candidate_integrity_v31.GoogleWriterIntegratedCandidateIntegrityV31."
    "test_v31_pins_candidate_and_preserves_historical_v30",
    "test_google_writer_integrated_candidate_integrity_v31.GoogleWriterIntegratedCandidateIntegrityV31."
    "test_v30_exact_snapshot_and_current_container_gate_parity",
)
V31_PINNED_TEST_ID = V31_PINNED_TEST_IDS[0]
V311_CANDIDATE_EXCLUDED_TEST_IDS = V311_PINNED_RUNNER_TEST_IDS[:-1]
ROUTED_V311_MODULES = {
    "test_edr_sync_v2", "test_supplier_edr_apply_v31", "test_sandbox_edr_review",
    "test_edr_monitoring", "test_edr_google_nazk_manager_reconcile",
    "test_supplier_edr_dates", "test_permanent_edr_sync_safety",
}
PREDEPLOY_CHILD_TESTS = (
    "test_nazk_workflow.py",
    "test_release_gate_infrastructure.py",
    "test_nazk_task_relevance.py",
    "test_historical_applications_read_only.py",
)
EXTENDED_PINNED_TEST_IDS = (
    "test_supplier_edr_filter.SupplierEdrFilterTests.test_last_admission_date_filter",
    "test_supplier_edr_filter.SupplierEdrFilterTests.test_export_uses_application_manager_fallback",
)
EXTENDED_CURRENT_TEST_ID = ("validation.v31_2.test_v312.V312SyncTests."
    "test_current_admission_filter_and_manager_fallback_use_linked_qualification")
CURRENT_REQUIRED_FILES = (
    "app.js", "qualification_resolution.py", "edr_monitoring_projection.py", "edr_sync_comparison.py",
    "edr_sync_v2.py", "google_verification_contract.py", "index.html", "server.py", "styles.css",
    "supplier_classification.py", "supplier_registry_integration.py",
    "validation/docker_release_gate.py",
    "test_google_read_model_acceptance.py", "validation/v31_2/test_v312.py",
    "validation/local_release_20260911/test_final_local_stabilization.py",
    "validation/v31_2/test_release_gate.py", "validation/v31_1/history_run.py",
    "validation/run_local_release.py",
)
ROUTE_FILES = (
    "validation/v31_2/release_gate.py",
    "validation/v31_2/test_release_gate.py", "validation/v31_2/test_v312.py",
)
# These unchanged baseline modules are required by the V31.1 EDR suite when
# it runs from Gitless staging. Their identity is inherited from the verified
# V31.2 baseline tree, not from the changed-file follow-up inventory.
STAGE_SUPPORT_FILES = (
    "validation/v31_1/fixtures.py",
    "validation/v31_1/routing.py",
)
STAGE_FILES = (*ROUTE_FILES, CONTRACT_PATH, *STAGE_SUPPORT_FILES)


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _lf_sha(path: Path) -> str:
    return _sha(path.read_bytes().replace(b"\r\n", b"\n"))


def _git(root: Path, *args: str, check: bool = True) -> str:
    env = dict(os.environ)
    for key in tuple(env):
        if (key in {"GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS"}
                or key.startswith("GIT_CONFIG_KEY_") or key.startswith("GIT_CONFIG_VALUE_")):
            env.pop(key, None)
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                            text=True, encoding="utf-8", errors="replace", check=False, env=env)
    if check and result.returncode:
        raise RuntimeError("V31.2 Git verification failed: " + (result.stderr.strip() or " ".join(args)))
    return result.stdout.strip()


def _read_contract(root: Path) -> dict:
    path = root / CONTRACT_PATH
    if not path.is_file() or path.is_symlink():
        raise RuntimeError("V31.2 mandatory contract is missing or unsafe")
    try:
        contract = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("V31.2 mandatory contract is invalid") from exc
    from validation.v31_1 import pins as v311_pins
    if _sha(path.read_bytes().replace(b"\r\n", b"\n")) != getattr(
            v311_pins, "V312_ROUTING_CONTRACT_SHA256", ""):
        raise RuntimeError("V31.2 mandatory contract SHA mismatch")
    required = {
        "schema_version", "name", "baseline_commit", "baseline_tree", "history_commit",
        "history_tree", "history_test", "history_test_path", "history_test_blob",
        "history_test_raw_sha256", "effective_value_test", "v312_suite_count",
        "v311_candidate_suite_count", "v311_infrastructure_modules", "allowed_candidate_paths",
        "candidate_lf_sha256", "route_lf_sha256", "pinned_historical_test_count",
        "routing_test_count", "v311_pinned_runner_test_count", "v311_candidate_excluded_test_ids", "v311_pinned_runner_test_ids",
        "v311_pinned_direct_test_ids", "v31_history_commit", "v31_history_tree",
        "v31_history_test_ids", "v31_history_test_path", "v31_history_test_blob",
        "v31_history_test_raw_sha256", "pinned_v31_test_count",
        "v311_pinned_root_alias_test_ids", "v311_pre_followup_test_id",
        "v311_pre_followup_commit", "v311_pre_followup_tree", "v311_pre_followup_test_path",
        "v311_pre_followup_test_blob", "v311_pre_followup_test_raw_sha256",
        "predeploy_child_inventory",
        "extended_pinned_test_ids", "extended_current_test_id",
    }
    if set(contract) != required or contract.get("schema_version") != 2 \
            or contract.get("name") != "sandbox-v31.2-mandatory-test-routing":
        raise RuntimeError("V31.2 mandatory contract schema mismatch")
    if (contract["history_commit"] != "36ea1776188740ded0d6bd37680386dca0ef580f"
            or contract["history_tree"] != "25a1cc5f17c7b3b32ee1ee1d9d6cd48d153106ae"
            or contract["history_test_blob"] != "d69a6da8fce771618d38b5d3c8249fc25d172dd3"
            or contract["history_test_raw_sha256"] != "ed9af51b18e6af50e04cb6f03166a855a08cb59ded911e73e816728801288ece"):
        raise RuntimeError("Pinned V31.1 historical test identity mismatch")
    if contract["v311_infrastructure_modules"] != [
            "validation.v31_1.test_addendum", "validation.v31_1.test_bridge"]:
        raise RuntimeError("Required V31.1 integrity/routing module inventory mismatch")
    _verify_versioned_route_inventory(contract)
    if contract["extended_pinned_test_ids"] != list(EXTENDED_PINNED_TEST_IDS) or contract["extended_current_test_id"] != EXTENDED_CURRENT_TEST_ID:
        raise RuntimeError("Extended versioned test inventory mismatch")
    if (contract["v31_history_commit"] != "12d57d6e3f5899584e6c2ab0b888431ba88c7047"
            or contract["v31_history_tree"] != "f07d2b0e86d709b70d750ae763034a6aefe3613c"
            or contract["v31_history_test_ids"] != list(V31_PINNED_TEST_IDS)
            or contract["v31_history_test_path"] != "test_google_writer_integrated_candidate_integrity_v31.py"
            or contract["v31_history_test_blob"] != "f429f9859dc34e3f94392cc267cfe4d903ed036a"
            or contract["v31_history_test_raw_sha256"] != "ebf67df83bf83bd3ac7f77215bd4abf7f08d39ecd392ec6bd5911d438b15c679"):
        raise RuntimeError("V31.2 explicit version-routing inventory or V31 snapshot identity mismatch")
    return contract


def _verify_versioned_route_inventory(contract: dict) -> None:
    """Keep exact route membership pinned and fail closed if a route is omitted."""
    if (contract.get("v311_candidate_excluded_test_ids") != list(V311_CANDIDATE_EXCLUDED_TEST_IDS)
            or contract.get("v311_pinned_runner_test_ids") != list(V311_PINNED_RUNNER_TEST_IDS)
            or contract.get("v311_pinned_direct_test_ids") != list(V311_PINNED_DIRECT_TEST_IDS)
            or contract.get("v311_pinned_root_alias_test_ids") != list(V311_PINNED_ROOT_ALIAS_TEST_IDS)
            or contract.get("v311_pre_followup_test_id") != V311_PRE_FOLLOWUP_TEST_ID
            or contract.get("v311_pre_followup_commit") != V311_PRE_FOLLOWUP_COMMIT
            or contract.get("v311_pre_followup_tree") != V311_PRE_FOLLOWUP_TREE
            or contract.get("v311_pre_followup_test_path") != V311_PRE_FOLLOWUP_TEST_PATH
            or contract.get("v311_pre_followup_test_blob") != V311_PRE_FOLLOWUP_TEST_BLOB
            or contract.get("v311_pre_followup_test_raw_sha256") != V311_PRE_FOLLOWUP_TEST_RAW_SHA256
            or contract.get("v311_candidate_suite_count") != 113
            or contract.get("v311_pinned_runner_test_count") != len(V311_PINNED_RUNNER_TEST_IDS)
            or contract.get("pinned_historical_test_count") != len(V311_PINNED_RUNNER_TEST_IDS) + len(V311_PINNED_DIRECT_TEST_IDS) + 1
            or contract.get("pinned_v31_test_count") != len(V31_PINNED_TEST_IDS)):
        raise RuntimeError("Explicit version-routing inventory mismatch")


def _verify_contract_files(root: Path, contract: dict) -> None:
    expected = contract["candidate_lf_sha256"]
    if not isinstance(expected, dict) or set(expected) != set(CURRENT_REQUIRED_FILES):
        raise RuntimeError("V31.2 candidate file inventory is incomplete")
    for name, digest in expected.items():
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise RuntimeError("Required V31.2 candidate file is missing or unsafe: " + name)
        _require_lf_sha(path, digest, "V31.2 candidate file SHA mismatch: " + name)
    route_expected = contract["route_lf_sha256"]
    if not isinstance(route_expected, dict) or set(route_expected) != set(ROUTE_FILES):
        raise RuntimeError("V31.2 routing file inventory is incomplete")
    for name, digest in route_expected.items():
        path = root / name
        _require_lf_sha(path, digest, "V31.2 routing file SHA mismatch: " + name)


def _verify_effective_value_source(test_path: Path) -> None:
    tree = ast.parse(test_path.read_text(encoding="utf-8"), filename=str(test_path))
    matches = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and member.name == \
                        "test_date_reader_uses_effective_serial_not_display_format":
                    matches.append(member)
    if len(matches) != 1:
        raise RuntimeError("Required current effectiveValue test is missing or duplicated")
    if any(ast.unparse(decorator).endswith("skip") or ".skip(" in ast.unparse(decorator)
           for decorator in matches[0].decorator_list):
        raise RuntimeError("Required current effectiveValue test is marked skipped")


def _verify_current_module_origin(module_name: str, module, staging_root: Path) -> None:
    source = Path(getattr(module, "__file__", "")).resolve()
    staging_root = Path(staging_root).resolve()
    if not source.is_file() or staging_root not in source.parents:
        raise RuntimeError("Mandatory V31.2 test was not imported from current Gitless staging: " + module_name)


def _verify_v312_sources(staging_root: Path, contract: dict) -> None:
    """Authenticate mandatory V31.2 modules and require the exact current test."""
    _verify_contract_files(staging_root, contract)
    _verify_effective_value_source(staging_root / "validation/v31_2/test_v312.py")


def _verify_pinned_source_test(root: Path, path_name: str, expected_sha: str,
                               expected_blob: str, label: str) -> None:
    path = root / path_name
    if path.is_symlink() or not path.is_file() or root not in path.resolve().parents:
        raise RuntimeError(f"Pinned {label} test asset is missing or unsafe")
    normalized = path.read_bytes().replace(b"\r\n", b"\n")
    if _sha(normalized) != expected_sha:
        raise RuntimeError(f"Pinned {label} test asset SHA mismatch")
    blob = hashlib.sha1(b"blob " + str(len(normalized)).encode("ascii") + b"\0" + normalized).hexdigest()
    if blob != expected_blob:
        raise RuntimeError(f"Pinned {label} test asset Git blob mismatch")


def predeploy_preflight(root: Path) -> dict:
    """Authenticate current V31.2 and immutable history assets in a Gitless image."""
    root = Path(root).resolve()
    marker = root / ".git"
    if marker.exists() or marker.is_symlink():
        raise RuntimeError("V31.2 predeploy must run from the Gitless image tree")
    contract = _read_contract(root)
    _verify_contract_files(root, contract)
    _verify_effective_value_source(root / "validation/v31_2/test_v312.py")
    _verify_pinned_source_test(root, contract["history_test_path"],
                               contract["history_test_raw_sha256"],
                               contract["history_test_blob"], "V31.1")

    # Authenticate historical inputs by their versioned archive/manifests.
    # Do not apply V31.1 runtime pins to the current V31.2 product files.
    from validation.v31_1 import bridge as v311
    v311.inventory(root)
    snapshot = v311.validate_snapshot(root)
    try:
        with zipfile.ZipFile(root / v311.ARCHIVE) as archive:
            v31_test = archive.read(contract["v31_history_test_path"])
    except (OSError, KeyError, zipfile.BadZipFile) as exc:
        raise RuntimeError("Pinned V31 test asset is missing from the verified snapshot") from exc
    v31_test_lf = v31_test.replace(b"\r\n", b"\n")
    raw_variants = {v31_test, v31_test_lf, v31_test_lf.replace(b"\n", b"\r\n")}
    if (contract["v31_history_test_raw_sha256"] not in {_sha(raw) for raw in raw_variants}
            or hashlib.sha1(b"blob " + str(len(v31_test_lf)).encode("ascii") + b"\0" + v31_test_lf).hexdigest()
            != contract["v31_history_test_blob"]):
        raise RuntimeError("Pinned V31 test asset SHA or Git blob mismatch")
    v311.read_followup(root)
    addendum_path = root / v311.ADDENDUM_MANIFEST
    if addendum_path.is_symlink() or not addendum_path.is_file():
        raise RuntimeError("Pinned V31.1 addendum manifest is missing or unsafe")
    addendum_raw = addendum_path.read_bytes().replace(b"\r\n", b"\n")
    if _sha(addendum_raw) != v311.ADDENDUM_MANIFEST_SHA256:
        raise RuntimeError("Pinned V31.1 addendum manifest SHA mismatch")
    try:
        addendum = json.loads(addendum_raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Pinned V31.1 addendum manifest is invalid") from exc
    v311.validate_history_snapshot(addendum)
    return contract


def authenticate_predeploy_entrypoint(root: Path, entrypoint: Path) -> None:
    """Check the caller against an external pinned contract, never its receipt.

    The immutable image/source trust boundary is the V31.1 pins -> V31.2
    contract -> entrypoint, validator and runtime hashes. A caller cannot
    authorize modified code by reporting that modified code's own hash.
    The pinned entrypoint must retain the actual validator subprocess call.
    """
    root, entrypoint = Path(root).resolve(), Path(entrypoint).resolve()
    if entrypoint != root / "validation/docker_release_gate.py":
        raise RuntimeError("Unexpected V31.2 predeploy entrypoint")
    contract = _read_contract(root)
    _require_lf_sha(entrypoint,
                    contract["candidate_lf_sha256"]["validation/docker_release_gate.py"],
                    "V31.2 predeploy entrypoint integrity mismatch")
    _verify_contract_files(root, contract)


def predeploy_child_test_ids(suite, pattern: str, contract: dict, phase: str) -> list[str]:
    """Reject empty discovery, failed imports and every unrelated test module."""
    if pattern not in PREDEPLOY_CHILD_TESTS:
        raise RuntimeError("Unknown V31.2 predeploy child test")
    ids = [test.id() for test in _flatten(suite)]
    if not ids or len(ids) != len(set(ids)) or any(
            not name.startswith(Path(pattern).stem + ".") for name in ids):
        raise RuntimeError("V31.2 child discovery escaped the addressed test module")
    inventory = contract.get("predeploy_child_inventory", {})
    if set(inventory) != set(PREDEPLOY_CHILD_TESTS) or phase not in {"discovered", "selected"}:
        raise RuntimeError("V31.2 child discovery inventory is missing or invalid")
    if ids != inventory[pattern].get(phase):
        expected = inventory[pattern].get(phase, [])
        raise RuntimeError("V31.2 child test membership differs from the trusted contract: " + json.dumps({
            "pattern": pattern, "phase": phase, "actual": ids, "expected": expected}, sort_keys=True))
    return ids


def predeploy_child_suite(suite, pattern: str, contract: dict):
    """Keep the already pinned pre-follow-up assertion on its exact old route.

    route_suite schedules it unconditionally through
    _run_pinned_v311_pre_followup_test; a Gitless current-image child must not
    execute that unchanged V31.1 assertion against V31.2 runtime files.
    """
    leaves = list(_flatten(suite))
    expected = contract["v311_pre_followup_test_id"]
    if expected != V311_PRE_FOLLOWUP_TEST_ID:
        raise RuntimeError("Wrong pre-follow-up historical child route")
    matches = [test for test in leaves if test.id() == expected]
    if len(matches) != (1 if pattern == "test_release_gate_infrastructure.py" else 0):
        raise RuntimeError("Pinned historical child route membership mismatch")
    return unittest.TestSuite(test for test in leaves if test.id() != expected)


def verify_current_extended_suite(suite, staging_root: Path) -> None:
    """Extended tests remain on the authenticated V31.2 tree, never V31.1 pins."""
    contract = _read_contract(staging_root)
    _verify_contract_files(staging_root, contract)
    cases = list(_flatten(suite))
    if not cases:
        raise RuntimeError("Empty V31.2 extended suite")
    for case in cases:
        name = case.__class__.__module__
        _verify_current_module_origin(name, sys.modules.get(name), staging_root)


def route_extended_suite(suite, staging_root: Path, source_checkout: Path):
    verify_current_extended_suite(suite, staging_root)
    contract = _read_contract(staging_root)
    leaves = list(_flatten(suite))
    for name in EXTENDED_PINNED_TEST_IDS:
        if sum(test.id() == name for test in leaves) != 1:
            raise RuntimeError("Missing or duplicated pinned Extended assertion: " + name)
    result = [test for test in leaves if test.id() not in EXTENDED_PINNED_TEST_IDS]
    result.append(unittest.FunctionTestCase(
        lambda: _run_extended_versioned_checks(staging_root, source_checkout, contract),
        description="Exact baseline admission assertions and native V31.2 admission/filter/export regression"))
    return unittest.TestSuite(result)


def _run_extended_versioned_checks(staging_root: Path, source_checkout: Path, contract: dict) -> None:
    with tempfile.TemporaryDirectory(prefix="pqm-v312-extended-versions-") as folder:
        temp = Path(folder)
        parent = temp / "baseline"
        env = {key: os.environ[key] for key in ("PATH", "SystemRoot", "WINDIR", "COMSPEC", "TEMP", "TMP") if key in os.environ}
        _prepare_pinned_checkout(source_checkout, parent, contract["baseline_commit"], env=env,
                                 label="Pinned Extended assertion baseline")
        _verify_pinned_identity(parent, contract["baseline_commit"], contract["baseline_tree"])
        if _git(parent, "status", "--porcelain", "--untracked-files=all"):
            raise RuntimeError("Incomplete pinned Extended assertion baseline")
        env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", PQM_ENV="local", PQM_SANDBOX="0",
                   PQM_DATA_DIR=str(temp / "data"), PQM_DB_PATH=str(temp / "data/synthetic.sqlite3"),
                   PQM_AUTH_ENABLED="0", PQM_USERS_JSON="", PQM_ENABLE_GOOGLE="0",
                   PQM_ENABLE_SCHEDULER="0", PQM_DISABLE_BACKGROUND_JOBS="1", PQM_TEST_NETWORK_ISOLATION="1",
                   PYTHONPATH=str(parent / "validation/test_runtime"), PQM_RELEASE_SOURCE_ROOT=str(parent),
                   PQM_EXTENDED_PINNED_IDS=json.dumps(contract["extended_pinned_test_ids"]))
        bootstrap = r'''import os,sys,json,unittest
from pathlib import Path
root=Path.cwd();sys.path.insert(0,str(root));sys.path.insert(0,str(root/'validation/local_release_20260911'))
import server
from validation.run_local_release import install_windows_sqlite_uri_compatibility
install_windows_sqlite_uri_compatibility()
server.DB_PATH.parent.mkdir(parents=True,exist_ok=True);server.init_db();server.init_reference_tables(server.DB_PATH)
names=json.loads(os.environ['PQM_EXTENDED_PINNED_IDS']);suite=unittest.defaultTestLoader.loadTestsFromNames(names)
if suite.countTestCases()!=2:raise RuntimeError('Pinned Extended membership mismatch')
result=unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(0 if result.wasSuccessful() and result.testsRun==2 and not result.skipped else 1)
'''
        _run_command([sys.executable, "-B", "-c", bootstrap], cwd=parent, env=env,
                     label="Unchanged Extended assertions on exact baseline")
        env.update(PQM_RELEASE_SOURCE_ROOT=str(staging_root), PQM_V311_TEMP=str(temp),
                   PYTHONPATH=str(staging_root / "validation/test_runtime"))
        current = r'''import sys,unittest
from pathlib import Path
root=Path.cwd();sys.path.insert(0,str(root))
suite=unittest.defaultTestLoader.loadTestsFromName("validation.v31_2.test_v312.V312SyncTests.test_current_admission_filter_and_manager_fallback_use_linked_qualification")
if suite.countTestCases()!=1:raise RuntimeError('Current Extended membership mismatch')
result=unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(0 if result.wasSuccessful() and result.testsRun==1 and not result.skipped else 1)
'''
        _run_command([sys.executable, "-B", "-c", current], cwd=staging_root, env=env,
                     label="Native current V31.2 admission/filter/export regression")


def _require_lf_sha(path: Path, digest: str, message: str = "File SHA mismatch") -> None:
    if path.is_symlink() or not path.is_file() or not re.fullmatch(r"[0-9a-f]{64}", str(digest)) \
            or _lf_sha(path) != digest:
        raise RuntimeError(message)


def _verify_source_scope(root: Path, contract: dict) -> None:
    marker = root / ".git"
    if not (marker.is_dir() or marker.is_file()):
        raise RuntimeError("V31.2 source scope requires the authoritative Git checkout")
    base = contract["baseline_commit"]
    if _git(root, "rev-parse", "--verify", base + "^{tree}") != contract["baseline_tree"]:
        raise RuntimeError("V31.2 accepted baseline tree is unavailable or mismatched")
    changed = set(filter(None, _git(root, "diff", "--name-only", "-z", base, "--").split("\x00")))
    untracked = set(filter(None, _git(root, "ls-files", "--others", "--exclude-standard", "-z").split("\x00")))
    actual = changed | untracked
    expected = set(contract["allowed_candidate_paths"])
    if not expected or actual != expected:
        raise RuntimeError("V31.2 changed-file scope mismatch: " + repr(sorted(actual ^ expected)))


def preflight_source(source_root: Path, infrastructure_root: Path | None = None) -> dict:
    source_root = Path(source_root).resolve()
    infrastructure_root = Path(infrastructure_root or source_root).resolve()
    if source_root != infrastructure_root:
        raise RuntimeError("V31.2 source and infrastructure roots must be the same reviewed checkout")
    contract = _read_contract(source_root)
    _verify_contract_files(source_root, contract)
    _verify_source_scope(source_root, contract)
    # Reuse the established V31.1 additive trust chain for its protected files,
    # without applying V31.1 runtime pins to the intentionally changed V31.2 code.
    from validation.v31_1 import bridge as v311
    v311.read_followup(source_root)
    return contract


def stage_current_files(source_root: Path, staging_root: Path) -> None:
    source_root, staging_root = Path(source_root).resolve(), Path(staging_root).resolve()
    if source_root == staging_root or source_root in staging_root.parents or staging_root in source_root.parents:
        raise RuntimeError("V31.2 candidate and Gitless staging roots overlap")
    contract = preflight_source(source_root)
    from validation.v31_1 import bridge as v311
    followup = v311.read_followup(source_root)
    tracked_names = tuple(filter(None, _git(source_root, "ls-files", "--cached", "-z").split("\x00")))
    followup_names = tuple(followup["current_lf_sha256"])
    candidate_names = tuple(contract["candidate_lf_sha256"])
    # Stage the full tracked checkout as the current Gitless candidate. The
    # source-scope preflight authenticates its baseline and exact changed-file
    # set; overlaying the allowed paths also includes newly added candidate
    # files, while ignored evidence and .git metadata stay out.
    names = tuple(dict.fromkeys((*tracked_names, *contract["allowed_candidate_paths"],
        *STAGE_FILES, *candidate_names, *followup_names,
        *followup["staging_files"],
        "validation/v31_1/followup_manifest.json", "validation/v31_1/pins.py")))
    for name in names:
        src, dst = source_root / name, staging_root / name
        resolved_src = src.resolve()
        if src.is_symlink() or not src.is_file() or source_root not in resolved_src.parents:
            raise RuntimeError("V31.2 required staged file missing: " + name)
        data = src.read_bytes()
        expected = contract["route_lf_sha256"].get(name)
        if name == CONTRACT_PATH:
            expected = _sha(data.replace(b"\r\n", b"\n"))
        elif name in followup["current_lf_sha256"]:
            expected = followup["current_lf_sha256"][name]
        elif name in contract["candidate_lf_sha256"]:
            expected = contract["candidate_lf_sha256"][name]
        elif name in followup["staging_files"]:
            expected = _sha(data.replace(b"\r\n", b"\n"))
        elif name == "validation/v31_1/followup_manifest.json":
            from validation.v31_1 import pins as v311_pins
            expected = v311_pins.FOLLOWUP_MANIFEST_SHA256
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        if expected is not None and _lf_sha(dst) != expected:
            raise RuntimeError("V31.2 staged routing file SHA mismatch: " + name)
        if name == "validation/v31_1/pins.py" and dst.read_bytes() != src.read_bytes():
            raise RuntimeError("V31.1 pins file changed while staging")
    staged_contract = _read_contract(staging_root)
    _verify_contract_files(staging_root, staged_contract)
    if (staging_root / ".git").exists():
        raise RuntimeError("V31.2 Gitless candidate package unexpectedly contains .git")


def _module_name(test: unittest.case.TestCase) -> str:
    return test.__class__.__module__.rsplit(".", 1)[-1]


def _flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _flatten(item)
        else:
            yield item


def _verify_required_suite(suite, staging_root: Path, contract: dict) -> list:
    leaves = list(_flatten(suite))
    _verify_versioned_route_inventory(contract)
    _verify_v312_sources(staging_root, contract)
    # The current-candidate V31.1 modules are mandatory inside
    # _run_v311_candidate; some are intentionally excluded from this outer
    # host suite by selected_suite's historical routing.
    return leaves


def _run_command(command, *, cwd: Path, env: dict[str, str], label: str) -> None:
    result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True,
                            encoding="utf-8", errors="replace", check=False)
    if result.stdout:
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n", flush=True)
    if result.stderr:
        print(result.stderr, end="" if result.stderr.endswith("\n") else "\n", file=sys.stderr, flush=True)
    if result.returncode:
        raise RuntimeError(f"{label} failed with exit code {result.returncode}")


def _prepare_pinned_checkout(source_checkout: Path, checkout: Path, commit: str,
                             *, env: dict[str, str], label: str) -> None:
    """Create an isolated Git worktree using authenticated, read-only object stores."""
    source_checkout, checkout = source_checkout.resolve(), checkout.resolve()
    if source_checkout == checkout or source_checkout in checkout.parents or checkout in source_checkout.parents:
        raise RuntimeError(f"{label} temporary checkout is not isolated")
    _run_command(["git", "init", "--quiet", str(checkout)], cwd=source_checkout, env=env,
                 label=label + " Git metadata initialization")
    _run_command(["git", "-C", str(checkout), "config", "core.autocrlf", "false"],
                 cwd=source_checkout, env=env, label=label + " line-ending configuration")
    object_store = Path(_git(source_checkout, "rev-parse", "--path-format=absolute",
                             "--git-path", "objects")).resolve()
    stores = [object_store]
    configured = os.environ.get("GIT_ALTERNATE_OBJECT_DIRECTORIES", "")
    stores.extend(Path(item).resolve() for item in configured.split(os.pathsep) if item)
    unique = []
    for store in stores:
        if (not store.is_dir() or store == checkout or store in checkout.parents
                or checkout in store.parents):
            raise RuntimeError(f"{label} has an unavailable or overlapping Git object store")
        if store not in unique:
            unique.append(store)
    alternates = checkout / ".git" / "objects" / "info" / "alternates"
    alternates.parent.mkdir(parents=True, exist_ok=True)
    alternates.write_bytes(("\n".join(store.as_posix() for store in unique) + "\n").encode("utf-8"))
    _run_command(["git", "-c", "core.longpaths=true", "-C", str(checkout), "checkout", "--quiet", "--detach", commit],
                 cwd=source_checkout, env=env, label=label + " pinned checkout")


def _run_v311_candidate(staging_root: Path, contract: dict) -> None:
    with tempfile.TemporaryDirectory(prefix="pqm-v312-current-v311-") as temp_name:
        temp = Path(temp_name).resolve()
        if staging_root == temp or staging_root in temp.parents or temp in staging_root.parents:
            raise RuntimeError("V31.2 current test temporary root is not isolated")
        env = {key: os.environ[key] for key in (
            "PATH", "SystemRoot", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR",
            "LOCALAPPDATA", "HOME", "PYTHONPATH",
        ) if key in os.environ}
        env.update({
            "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1",
            "PQM_V311_SOURCE_ROOT": str(staging_root), "PQM_V311_TEMP": str(temp),
            "PQM_V311_TEMP_ROOT": str(temp), "PQM_V311_EVIDENCE": str(temp / "evidence"),
            "PQM_V311_BASELINE": "0", "PQM_ENV": "test_web", "PQM_SANDBOX": "0",
            "PQM_V311_EXCLUDED_TEST_IDS": json.dumps(contract["v311_candidate_excluded_test_ids"]),
            "PQM_ENABLE_GOOGLE": "0", "PQM_AUTH_ENABLED": "1",
            "PQM_ENABLE_SCHEDULER": "0", "PQM_ENABLE_PROZORRO_SCHEDULER": "0",
            "PQM_ENABLE_NAZK_SCHEDULER": "0", "PQM_ENABLE_VIOLATION_SCHEDULER": "0",
            "PQM_DISABLE_BACKGROUND_JOBS": "1",
        })
        runner = staging_root / "validation/v31_1/history_run.py"
        if not runner.is_file() or runner.is_symlink():
            raise RuntimeError("V31.1 candidate regression runner is unavailable in staging")
        _run_command([sys.executable, "-B", str(runner)], cwd=staging_root, env=env,
                     label="V31.1 current-candidate EDR regressions")


def _verify_pinned_checkout(checkout: Path, contract: dict, *, version: str = "v311",
                           allowed_raw_eol_sha256: dict[str, str] | None = None) -> None:
    if version == "v311":
        commit, tree = contract["history_commit"], contract["history_tree"]
        test_path = contract["history_test_path"]
        test_sha, test_blob, label, exact_raw = (
            contract["history_test_raw_sha256"], contract["history_test_blob"], "V31.1", False
        )
    elif version == "v31":
        commit, tree = contract["v31_history_commit"], contract["v31_history_tree"]
        test_path = contract["v31_history_test_path"]
        test_sha, test_blob, label, exact_raw = (
            contract["v31_history_test_raw_sha256"], contract["v31_history_test_blob"], "V31", True
        )
    else:
        raise RuntimeError("Unknown pinned history version")
    if _git(checkout, "rev-parse", "--verify", "HEAD") != commit:
        raise RuntimeError(f"Historical {label} route used the wrong pinned commit")
    if _git(checkout, "rev-parse", "--verify", "HEAD^{tree}") != tree:
        raise RuntimeError(f"Historical {label} route used the wrong pinned tree")
    status = _git(checkout, "status", "--porcelain", "--untracked-files=all")
    dirty_paths = set()
    for line in status.splitlines():
        if len(line) >= 3 and line[1] == " ":
            dirty_paths.add(line[2:])
        elif len(line) >= 4 and line[2] == " ":
            dirty_paths.add(line[3:])
        else:
            raise RuntimeError(f"Pinned {label} Git status could not be interpreted")
    allowed_raw_eol_sha256 = allowed_raw_eol_sha256 or {}
    allowed_raw_eol_paths = set(allowed_raw_eol_sha256)
    if dirty_paths - allowed_raw_eol_paths:
        raise RuntimeError(f"Pinned {label} snapshot has changes outside authenticated raw-EOL pins")
    if allowed_raw_eol_paths:
        changed = set(filter(None, _git(checkout, "diff", "--name-only").splitlines()))
        staged = set(filter(None, _git(checkout, "diff", "--cached", "--name-only").splitlines()))
        if changed - allowed_raw_eol_paths or staged:
            raise RuntimeError(f"Pinned {label} snapshot has content or index changes")
    for name, expected in allowed_raw_eol_sha256.items():
        path = checkout.joinpath(*PurePosixPath(name).parts)
        if (_sha(path.read_bytes()) != expected
                or _normalized_file_bytes(path) != _git_blob_bytes(checkout, name)):
            raise RuntimeError(f"Pinned {label} authenticated raw-EOL file mismatch: " + name)
    path = checkout / test_path
    measured_test_sha = _sha(path.read_bytes()) if exact_raw else _lf_sha(path)
    if path.is_symlink() or not path.is_file() or measured_test_sha != test_sha:
        raise RuntimeError(f"Pinned {label} protected test snapshot is corrupt or substituted")
    normalized = _normalized_file_bytes(path)
    blob = hashlib.sha1(b"blob " + str(len(normalized)).encode("ascii") + b"\0" + normalized).hexdigest()
    if blob != test_blob:
        raise RuntimeError(f"Pinned {label} protected test Git blob mismatch")


def _git_blob_bytes(checkout: Path, name: str) -> bytes:
    oid = subprocess.run(
        ["git", "-C", str(checkout), "rev-parse", "HEAD:" + name],
        capture_output=True, check=False,
    )
    if oid.returncode:
        raise RuntimeError("Pinned historical Git blob is unavailable: " + name)
    blob = subprocess.run(
        ["git", "-C", str(checkout), "cat-file", "blob", oid.stdout.decode("ascii").strip()],
        capture_output=True, check=False,
    )
    if blob.returncode:
        raise RuntimeError("Pinned historical Git blob is unreadable: " + name)
    return blob.stdout


def _normalized_file_bytes(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


def _materialize_pinned_raw_files(checkout: Path, raw_pins: dict[str, str]) -> dict[str, str]:
    for name, expected in raw_pins.items():
        relative = PurePosixPath(name) if isinstance(name, str) else None
        if (relative is None or relative.is_absolute() or "\\" in name
                or not relative.parts or any(part in {"", ".", ".."} for part in relative.parts)
                or not re.fullmatch(r"[0-9a-f]{64}", str(expected))):
            raise RuntimeError("Pinned historical raw SHA entry is unsafe")
        path = checkout.joinpath(*relative.parts)
        if path.is_symlink() or not path.is_file() or checkout not in path.resolve().parents:
            raise RuntimeError("Pinned historical raw-pinned file is missing or unsafe: " + name)
        if _sha(path.read_bytes()) == expected:
            continue
        blob = _git_blob_bytes(checkout, name)
        lf = blob.replace(b"\r\n", b"\n")
        candidates = (blob, lf, lf.replace(b"\n", b"\r\n"))
        matching = next((raw for raw in candidates if _sha(raw) == expected), None)
        if matching is None:
            raise RuntimeError("Pinned historical raw SHA cannot be reproduced from its Git blob: " + name)
        path.write_bytes(matching)
    return dict(raw_pins)


def _materialize_v311_windows_raw_pins(checkout: Path, contract: dict, git_env: dict[str, str]) -> dict[str, str]:
    """Materialize only authenticated Windows raw bytes from the pinned Git blobs."""
    if os.name != "nt":
        return {}
    manifest_path = "validation/v31_1/addendum_manifest.json"
    result = subprocess.run(
        ["git", "-C", str(checkout), "show", "HEAD:" + manifest_path],
        capture_output=True, check=False, env=git_env,
    )
    if result.returncode:
        raise RuntimeError("Pinned V31.1 addendum manifest blob is unavailable")
    try:
        manifest = json.loads(result.stdout.decode("utf-8"))
        raw_pins = manifest["protected_windows_raw_sha256"]
    except (UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise RuntimeError("Pinned V31.1 Windows raw pin inventory is invalid") from exc
    if not isinstance(raw_pins, dict) or not raw_pins:
        raise RuntimeError("Pinned V31.1 Windows raw pin inventory is empty")

    raw_pins = dict(raw_pins)
    history_test = contract["history_test_path"]
    test_expected = contract["history_test_raw_sha256"]
    if history_test in raw_pins and raw_pins[history_test] != test_expected:
        raise RuntimeError("Pinned V31.1 historical test has conflicting Windows raw pins")
    raw_pins.setdefault(history_test, test_expected)
    raw_pins.setdefault(contract["history_test_path"], contract["history_test_raw_sha256"])
    materialized = _materialize_pinned_raw_files(checkout, raw_pins)
    for name, expected in materialized.items():
        if _sha((checkout / Path(*PurePosixPath(name).parts)).read_bytes()) != expected:
            raise RuntimeError("Pinned V31.1 Windows raw file SHA mismatch: " + name)
    return materialized


def _run_pinned_v311_suite(source_checkout: Path, staging_root: Path, contract: dict) -> None:
    with tempfile.TemporaryDirectory(prefix="pqm-v312-history-v311-") as temp_name:
        temp = Path(temp_name).resolve()
        clone = temp / "checkout"
        if source_checkout == temp or source_checkout in temp.parents or temp in source_checkout.parents:
            raise RuntimeError("Pinned V31.1 checkout temp root is not isolated")
        # A local shared clone reads existing Git objects without changing them;
        # its checkout and metadata are confined to this owned temporary root.
        git_env = {key: value for key, value in os.environ.items()
                   if key not in {"GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS"}
                   and not key.startswith("GIT_CONFIG_KEY_")
                   and not key.startswith("GIT_CONFIG_VALUE_")}
        git_env["GIT_TERMINAL_PROMPT"] = "0"
        _prepare_pinned_checkout(source_checkout, clone, contract["history_commit"],
                                 env=git_env, label="Pinned V31.1")
        raw_eol_paths = _materialize_v311_windows_raw_pins(clone, contract, git_env)
        _verify_pinned_checkout(clone, contract, allowed_raw_eol_sha256=raw_eol_paths)
        runner = staging_root / "validation/v31_1/history_run.py"
        if runner.is_symlink() or not runner.is_file():
            raise RuntimeError("Authenticated current V31.1 test-route runner is missing")
        bootstrap = r'''import os,runpy,socket,sys
from pathlib import Path
root=Path.cwd().resolve();sys.path.insert(0,str(root));sys.path.insert(0,str(root/"validation/v31_1"))
import fixtures,routing
def allow_loopback(address):
 if not isinstance(address,tuple) or address[0] not in {"127.0.0.1","::1","localhost"}:
  raise PermissionError("External network is disabled in the pinned historical test")
_connect=socket.socket.connect
_connect_ex=socket.socket.connect_ex
def isolated_connect(sock,address):
 allow_loopback(address);return _connect(sock,address)
def isolated_connect_ex(sock,address):
 allow_loopback(address);return _connect_ex(sock,address)
socket.socket.connect=isolated_connect;socket.socket.connect_ex=isolated_connect_ex
runpy.run_path(os.environ["PQM_V312_CURRENT_V311_RUNNER"],run_name="__main__")
'''
        env = {key: os.environ[key] for key in (
            "PATH", "SystemRoot", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR",
            "LOCALAPPDATA", "HOME", "PYTHONPATH", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NO_LAZY_FETCH",
        ) if key in os.environ}
        env.update({"PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1",
                    "PQM_V311_TEST_IDS": json.dumps(contract["v311_pinned_runner_test_ids"]),
                    "PQM_V312_CURRENT_V311_RUNNER": str(runner),
                    "PQM_V311_SOURCE_ROOT": str(clone), "PQM_RELEASE_SOURCE_ROOT": str(clone),
                    "PQM_V311_TEMP": str(temp), "PQM_V311_TEMP_ROOT": str(temp),
                    "PQM_V311_EVIDENCE": str(temp / "evidence"), "PQM_V311_BASELINE": "0",
                    "PQM_ENV": "test_web", "PQM_SANDBOX": "0", "PQM_ENABLE_GOOGLE": "0",
                    "PQM_AUTH_ENABLED": "1", "PQM_ENABLE_SCHEDULER": "0",
                    "PQM_ENABLE_PROZORRO_SCHEDULER": "0", "PQM_ENABLE_NAZK_SCHEDULER": "0",
                    "PQM_ENABLE_VIOLATION_SCHEDULER": "0", "PQM_DISABLE_BACKGROUND_JOBS": "1",
                    "PQM_TEST_NETWORK_ISOLATION": "1"})
        _run_command([sys.executable, "-B", "-c", bootstrap], cwd=clone, env=env,
                     label="Pinned V31.1 exact-version behavioral tests")
        direct_bootstrap = r'''import json,os,socket,sys,unittest
from pathlib import Path
root=Path.cwd().resolve();sys.path.insert(0,str(root));sys.path.insert(0,str(root/"validation/local_release_20260911"))
names=json.loads(os.environ["PQM_V311_DIRECT_TEST_IDS"])
def allow_loopback(address):
 if not isinstance(address,tuple) or address[0] not in {"127.0.0.1","::1","localhost"}:
  raise PermissionError("External network is disabled in the pinned historical test")
connect=socket.socket.connect
connect_ex=socket.socket.connect_ex
def isolated_connect(sock,address):
 allow_loopback(address);return connect(sock,address)
def isolated_connect_ex(sock,address):
 allow_loopback(address);return connect_ex(sock,address)
socket.socket.connect=isolated_connect;socket.socket.connect_ex=isolated_connect_ex
suite=unittest.defaultTestLoader.loadTestsFromNames(names)
expected=int(os.environ["PQM_V311_DIRECT_TEST_COUNT"])
if suite.countTestCases()!=expected:raise SystemExit("Pinned V31.1 direct test membership mismatch")
result=unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(0 if result.wasSuccessful() and result.testsRun==expected and not result.skipped else 1)
'''
        env.update({"PQM_V311_DIRECT_TEST_IDS": json.dumps(contract["v311_pinned_direct_test_ids"]),
                    "PQM_V311_DIRECT_TEST_COUNT": str(len(contract["v311_pinned_direct_test_ids"]))})
        # These pinned HTTP fixtures explicitly disable auth and rely on the local
        # loopback role. Keep the web-only auth interlock covered by current Gate tests.
        env["PQM_ENV"] = "local"
        _run_command([sys.executable, "-B", "-c", direct_bootstrap], cwd=clone, env=env,
                     label="Pinned V31.1 reader and XLSX tests")


def _run_pinned_v311_pre_followup_test(source_checkout: Path, contract: dict) -> None:
    """Run the V31.1 bridge-workflow contract on the exact pre-follow-up tree."""
    with tempfile.TemporaryDirectory(prefix="pqm-v312-history-v311-route-") as temp_name:
        temp = Path(temp_name).resolve()
        clone = temp / "checkout"
        git_env = {key: value for key, value in os.environ.items()
                   if key not in {"GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS"}
                   and not key.startswith("GIT_CONFIG_KEY_")
                   and not key.startswith("GIT_CONFIG_VALUE_")}
        git_env["GIT_TERMINAL_PROMPT"] = "0"
        _prepare_pinned_checkout(source_checkout, clone, V311_PRE_FOLLOWUP_COMMIT,
                                 env=git_env, label="Pinned V31.1 pre-follow-up route")
        _verify_pinned_identity(clone, V311_PRE_FOLLOWUP_COMMIT, V311_PRE_FOLLOWUP_TREE)
        test_path = clone / V311_PRE_FOLLOWUP_TEST_PATH
        if (not test_path.is_file() or test_path.is_symlink()
                or _sha(test_path.read_bytes()) != V311_PRE_FOLLOWUP_TEST_RAW_SHA256
                or _git(clone, "hash-object", str(test_path)) != V311_PRE_FOLLOWUP_TEST_BLOB):
            raise RuntimeError("Pinned V31.1 pre-follow-up test snapshot is corrupt or substituted")
        bootstrap = r'''import json,os,socket,sys,unittest
from pathlib import Path
root=Path.cwd().resolve();sys.path.insert(0,str(root))
def allow_loopback(address):
 if not isinstance(address,tuple) or address[0] not in {"127.0.0.1","::1","localhost"}:
  raise PermissionError("External network is disabled in the pinned historical test")
connect=socket.socket.connect;connect_ex=socket.socket.connect_ex
def isolated_connect(sock,address):allow_loopback(address);return connect(sock,address)
def isolated_connect_ex(sock,address):allow_loopback(address);return connect_ex(sock,address)
socket.socket.connect=isolated_connect;socket.socket.connect_ex=isolated_connect_ex
test_id=os.environ["PQM_V311_PRE_FOLLOWUP_TEST_ID"]
suite=unittest.defaultTestLoader.loadTestsFromNames([test_id])
if suite.countTestCases()!=1:raise SystemExit("Pinned V31.1 pre-follow-up test membership mismatch")
result=unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(0 if result.wasSuccessful() and result.testsRun==1 and not result.skipped else 1)
'''
        env = {key: os.environ[key] for key in (
            "PATH", "SystemRoot", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR",
            "LOCALAPPDATA", "HOME", "PYTHONPATH", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NO_LAZY_FETCH",
        ) if key in os.environ}
        env.update({"PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1",
                    "PQM_RELEASE_SOURCE_ROOT": str(clone), "PQM_V311_SOURCE_ROOT": str(clone),
                    "PQM_V311_PRE_FOLLOWUP_TEST_ID": V311_PRE_FOLLOWUP_TEST_ID,
                    "PQM_ENV": "local", "PQM_ENABLE_GOOGLE": "0", "PQM_AUTH_ENABLED": "1",
                    "PQM_ENABLE_SCHEDULER": "0", "PQM_ENABLE_PROZORRO_SCHEDULER": "0",
                    "PQM_ENABLE_NAZK_SCHEDULER": "0", "PQM_ENABLE_VIOLATION_SCHEDULER": "0",
                    "PQM_DISABLE_BACKGROUND_JOBS": "1"})
        _run_command([sys.executable, "-B", "-c", bootstrap], cwd=clone, env=env,
                     label="Pinned V31.1 pre-follow-up workflow route regression")


def _run_pinned_v31_test(source_checkout: Path, contract: dict) -> None:
    with tempfile.TemporaryDirectory(prefix="pqm-v312-history-v31-") as temp_name:
        temp = Path(temp_name).resolve()
        clone = temp / "checkout"
        git_env = {key: value for key, value in os.environ.items()
                   if key not in {"GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS"}
                   and not key.startswith("GIT_CONFIG_KEY_")
                   and not key.startswith("GIT_CONFIG_VALUE_")}
        git_env["GIT_TERMINAL_PROMPT"] = "0"
        _prepare_pinned_checkout(source_checkout, clone, contract["v31_history_commit"],
                                 env=git_env, label="Pinned V31")
        raw_pins = _materialize_pinned_raw_files(
            clone, {contract["v31_history_test_path"]: contract["v31_history_test_raw_sha256"]}
        )
        _verify_pinned_checkout(clone, contract, version="v31", allowed_raw_eol_sha256=raw_pins)
        bootstrap = r'''import json,os,sys,unittest
from pathlib import Path
root=Path.cwd().resolve();sys.path.insert(0,str(root))
names=json.loads(os.environ["PQM_V312_PINNED_V31_TEST_IDS"])
suite=unittest.defaultTestLoader.loadTestsFromNames(names)
expected=int(os.environ["PQM_V312_PINNED_V31_TEST_COUNT"])
if suite.countTestCases()!=expected:raise SystemExit("Pinned V31 test membership mismatch")
result=unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(0 if result.wasSuccessful() and result.testsRun==expected and not result.skipped else 1)
'''
        env = {key: os.environ[key] for key in (
            "PATH", "SystemRoot", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR",
            "LOCALAPPDATA", "HOME", "PYTHONPATH", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NO_LAZY_FETCH",
        ) if key in os.environ}
        env.update({"PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1",
                    "PQM_V312_PINNED_V31_TEST_COUNT": str(contract["pinned_v31_test_count"]),
                    "PQM_V312_PINNED_V31_TEST_IDS": json.dumps(contract["v31_history_test_ids"])})
        _run_command([sys.executable, "-B", "-c", bootstrap], cwd=clone, env=env,
                     label="Pinned V31 candidate integrity assertion")


def _run_v312_suites(staging_root: Path, contract: dict, source_checkout: Path) -> None:
    """Run the complete current regression/routing suites in an isolated process."""
    _verify_v312_sources(staging_root, contract)
    with tempfile.TemporaryDirectory(prefix="pqm-v312-tests-") as temp_name:
        temp = Path(temp_name).resolve()
        if staging_root == temp or staging_root in temp.parents or temp in staging_root.parents:
            raise RuntimeError("V31.2 test temporary root is not isolated")
        bootstrap = r'''import sys,unittest,json
from pathlib import Path
root=Path.cwd().resolve();sys.path.insert(0,str(root))
names=["validation.v31_2.test_v312","validation.v31_2.test_release_gate"]
suite=unittest.defaultTestLoader.loadTestsFromNames(names)
def leaves(group):
 for item in group:
  if isinstance(item,unittest.TestSuite):yield from leaves(item)
  else:yield item
cases=list(leaves(suite))
expected_current=int(__import__("json").loads((root/"validation/v31_2/contract.json").read_text(encoding="utf-8"))["v312_suite_count"])
expected_route=int(__import__("json").loads((root/"validation/v31_2/contract.json").read_text(encoding="utf-8"))["routing_test_count"])
effective="validation.v31_2.test_v312.V312GoogleParsingTests.test_date_reader_uses_effective_serial_not_display_format"
current_count=sum(test.__class__.__module__==names[0] for test in cases)
route_count=sum(test.__class__.__module__==names[1] for test in cases)
if current_count!=expected_current:raise SystemExit("Mandatory V31.2 suite membership mismatch: %s != %s (total %s)"%(current_count,expected_current,suite.countTestCases()))
if route_count!=expected_route:raise SystemExit("Mandatory V31.2 routing suite membership mismatch: %s != %s (total %s)"%(route_count,expected_route,suite.countTestCases()))
if sum(test.id()==effective for test in cases)!=1:raise SystemExit("Required effectiveValue test did not load exactly once")
for module_name in names:
 module=sys.modules.get(module_name);path=Path(getattr(module,"__file__"," ")).resolve() if module else None
 try:
  from validation.v31_2.release_gate import _verify_current_module_origin
  _verify_current_module_origin(module_name,module,root)
 except Exception as error:
  failed=[(test.id(),getattr(test,"_exception", "")) for test in cases if test.__class__.__name__=="_FailedTest"]
  raise SystemExit("Mandatory test import/path mismatch: %s -> %s; failed=%r; reason=%s"%(module_name,path,failed,error))
 module_cases=[test for test in cases if test.__class__.__module__==module_name]
 if not module_cases:raise SystemExit("Mandatory current infrastructure module is empty: "+module_name)
result=unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(0 if result.wasSuccessful() and not result.skipped else 1)
'''
        env = {key: os.environ[key] for key in (
            "PATH", "SystemRoot", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR",
            "LOCALAPPDATA", "HOME", "PYTHONPATH",
        ) if key in os.environ}
        env.update({"PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1",
                    "PQM_V311_TEMP": str(temp), "PQM_V311_TEMP_ROOT": str(temp),
                    "PQM_V311_TRUSTED_SOURCE_ROOT": str(Path(source_checkout).resolve()),
                    "PQM_V311_SOURCE_ROOT": str(staging_root),
                    "PQM_RELEASE_SOURCE_ROOT": str(staging_root),
                    "PQM_V311_EVIDENCE": str(temp / "evidence"),
                    "PQM_V311_BASELINE": "0", "PQM_ENV": "test_web", "PQM_SANDBOX": "0",
                    "PQM_ENABLE_GOOGLE": "0", "PQM_AUTH_ENABLED": "1",
                    "PQM_ENABLE_SCHEDULER": "0", "PQM_ENABLE_PROZORRO_SCHEDULER": "0",
                    "PQM_ENABLE_NAZK_SCHEDULER": "0", "PQM_ENABLE_VIOLATION_SCHEDULER": "0",
                    "PQM_DISABLE_BACKGROUND_JOBS": "1"})
        _run_command([sys.executable, "-B", "-c", bootstrap], cwd=staging_root, env=env,
                     label="V31.2 current regression and fail-closed routing suites")


def _require_successful_result(result) -> None:
    if not result.wasSuccessful() or result.skipped:
        raise RuntimeError("Required Release Gate test suite failed")


def route_suite(suite, staging_root: Path, source_checkout: Path):
    staging_root, source_checkout = Path(staging_root).resolve(), Path(source_checkout).resolve()
    if (staging_root / ".git").exists():
        raise RuntimeError("V31.2 Mandatory candidate staging must remain Gitless")
    contract = _read_contract(staging_root)
    _verify_contract_files(staging_root, contract)
    # Confirm the existing V31.1 integrity and protected-file chain in the
    # Gitless candidate package before routing any tests.
    from validation.v31_1 import bridge as v311
    v311.read_followup(staging_root)
    leaves = _verify_required_suite(suite, staging_root, contract)
    pinned_v311_ids = set(contract["v311_pinned_runner_test_ids"]) | set(contract["v311_pinned_direct_test_ids"])
    pinned_v311_ids.update(contract["v311_pinned_root_alias_test_ids"])
    pinned_v311_ids.add(contract["v311_pre_followup_test_id"])
    pinned_v311_ids.add(contract["history_test"])
    pinned_v31_ids = set(contract["v31_history_test_ids"])
    result, inserted_v311 = [], False
    result.append(unittest.FunctionTestCase(
        lambda: _run_v312_suites(staging_root, contract, source_checkout),
        description="V31.2 current regression/effectiveValue and routing controls"))
    # Root discovery does not descend into all validation/ subpackages. Run
    # every pinned historical route explicitly from its authenticated snapshot.
    result.append(unittest.FunctionTestCase(
        lambda: _run_pinned_v311_suite(source_checkout, staging_root, contract),
        description="Addressed V31.1 assertions on exact V31.1 snapshot"))
    result.append(unittest.FunctionTestCase(
        lambda: _run_pinned_v311_pre_followup_test(source_checkout, contract),
        description="V31.1 bridge workflow assertion on exact pre-follow-up snapshot"))
    result.append(unittest.FunctionTestCase(
        lambda: _run_pinned_v31_test(source_checkout, contract),
        description="V31 candidate integrity assertion on exact V31 snapshot"))
    for test in leaves:
        module = _module_name(test)
        if test.id() in pinned_v311_ids:
            continue
        if test.id() in pinned_v31_ids:
            continue
        if module in ROUTED_V311_MODULES:
            if not inserted_v311:
                result.append(unittest.FunctionTestCase(
                    lambda: _run_v311_candidate(staging_root, contract),
                    description="V31.1-compatible EDR regressions on current V31.2 candidate"))
                inserted_v311 = True
            continue
        result.append(test)
    if not inserted_v311:
        raise RuntimeError("Required V31.2 current and V31.1-compatible candidate route is incomplete")
    return unittest.TestSuite(result)


def _verify_required_test_presence(suite, contract, staging_root):
    _verify_required_suite(suite, staging_root, contract)


def _verify_pinned_identity(checkout, commit, tree):
    if _git(Path(checkout), "rev-parse", "--verify", "HEAD") != commit:
        raise RuntimeError("Historical route commit mismatch")
    if _git(Path(checkout), "rev-parse", "--verify", "HEAD^{tree}") != tree:
        raise RuntimeError("Historical route tree mismatch")


def _require_suite_ok(result):
    _require_successful_result(result)


def current_oauth_suite(suite):
    # These two inherited XLSX assertions use the V31.1 fingerprint-only API.
    # The workflow executes the complete unchanged module on the verified parent
    # in the same container image, while current OAuth assertions stay here.
    historical = {name for name in V311_PINNED_DIRECT_TEST_IDS if name.startswith('test_google_oauth_hotfix.')}
    leaves = list(_flatten(suite))
    if len(historical) != 2 or len(leaves) != 15 or len({test.id() for test in leaves}) != 15 or any(
            sum(test.id() == name for test in leaves) != 1 for name in historical):
        raise RuntimeError('OAuth versioned inventory mismatch')
    if any(not test.id().startswith('test_google_oauth_hotfix.GoogleOAuthHotfixTests.') for test in leaves):
        raise RuntimeError('Foreign OAuth test selection')
    return unittest.TestSuite(test for test in leaves if test.id() not in historical)


def run_current_oauth_smoke(root):
    predeploy_preflight(root)
    suite = unittest.defaultTestLoader.loadTestsFromName('test_google_oauth_hotfix')
    _verify_current_module_origin('test_google_oauth_hotfix', sys.modules.get('test_google_oauth_hotfix'), root)
    selected = current_oauth_suite(suite)
    result = unittest.TextTestRunner(verbosity=2).run(selected)
    _require_successful_result(result)
    if result.testsRun != 13:
        raise RuntimeError('Current OAuth execution count mismatch')
    os.environ['PQM_V311_TEMP'] = tempfile.gettempdir()
    native = unittest.defaultTestLoader.loadTestsFromName(
        'validation.v31_2.test_v312.V312GoogleParsingTests.test_xlsx_http_uses_submitted_preview_cards_without_rebuilding_preview')
    _verify_current_module_origin('validation.v31_2.test_v312', sys.modules.get('validation.v31_2.test_v312'), root)
    result = unittest.TextTestRunner(verbosity=2).run(native)
    _require_successful_result(result)
    if result.testsRun != 1:
        raise RuntimeError('Current XLSX execution count mismatch')


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="V31.2 fail-closed Release Gate routes")
    parser.add_argument("--phase", choices=("history", "stage-history", "predeploy", "oauth-smoke"), required=True)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--target", type=Path)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    if args.phase == "oauth-smoke":
        if args.target is not None:
            raise RuntimeError("Unexpected OAuth target argument")
        run_current_oauth_smoke(root)
        return 0
    if args.phase == "predeploy":
        if args.target is not None:
            raise RuntimeError("Unexpected predeploy target argument")
        # The CI/image launcher authenticates and executes the validator before
        # entering the separately pinned caller; no caller receipt is evidence.
        predeploy_preflight(root)
        _run_command([sys.executable, "-B", str(root / "validation/docker_release_gate.py")],
                     cwd=root, env=dict(os.environ), label="Authenticated V31.2 predeploy entrypoint")
        return 0
    contract = preflight_source(root)
    if args.phase == "stage-history":
        if args.target is None:
            raise RuntimeError("Historical staging requires an isolated target")
        env = dict(os.environ)
        _prepare_pinned_checkout(root, args.target, contract["baseline_commit"], env=env,
                                 label="V31.2 historical audit parent")
        _verify_pinned_identity(args.target, contract["baseline_commit"], contract["baseline_tree"])
        if _git(args.target, "status", "--porcelain", "--untracked-files=all"):
            raise RuntimeError("Historical audit parent is not a complete clean checkout")
        print(json.dumps({"history_commit": contract["baseline_commit"],
                          "history_tree": contract["baseline_tree"]}), flush=True)
        return 0
    if args.target is not None:
        raise RuntimeError("Unexpected historical target argument")
    if args.phase == "history":
        _run_pinned_v311_suite(root, root, contract)
        _run_pinned_v31_test(root, contract)
        return 0
    raise RuntimeError("Unsupported V31.2 gate phase")


if __name__ == "__main__":
    raise SystemExit(main())

