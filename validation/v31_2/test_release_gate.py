"""Negative controls for mandatory V31.2 historical/current routing."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from validation import docker_release_gate as docker_gate
from validation.v31_2 import release_gate as gate


class V312MandatoryRoutingTests(unittest.TestCase):
    def test_gitless_staging_contains_every_current_candidate_file(self):
        with tempfile.TemporaryDirectory(prefix="pqm-v312-stage-source-") as source_name, \
                tempfile.TemporaryDirectory(prefix="pqm-v312-stage-target-") as target_name:
            source, target = Path(source_name), Path(target_name) / "gitless"
            target.mkdir()
            candidate = {
                "app.js": "current runtime\n",
                "qualification_resolution.py": "shared resolver\n",
                "validation/local_release_20260911/test_final_local_stabilization.py": "current CSV expectation\n",
            }
            routes = {
                "validation/v31_2/release_gate.py": "route\n",
                "validation/v31_2/test_release_gate.py": "route tests\n",
                "validation/v31_2/test_v312.py": "current tests\n",
            }
            contract_file = "validation/v31_2/contract.json"
            followup_file = "validation/v31_1/history_run.py"
            support_files = {
                "validation/v31_1/fixtures.py": "synthetic fixtures\n",
                "validation/v31_1/routing.py": "current EDR routing\n",
            }
            manifest_file = "validation/v31_1/followup_manifest.json"
            pins_file = "validation/v31_1/pins.py"
            files = {**candidate, **routes, contract_file: "{}\n", followup_file: "history runner\n",
                     **support_files, manifest_file: "follow-up manifest\n", pins_file: "pins\n"}
            hashes = {}
            for name, content in files.items():
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8", newline="\n")
                hashes[name] = hashlib.sha256(content.encode()).hexdigest()
            contract = {
                "candidate_lf_sha256": {name: hashes[name] for name in candidate},
                "route_lf_sha256": {name: hashes[name] for name in routes},
                "allowed_candidate_paths": sorted((*candidate, *routes, followup_file)),
            }
            followup = {"current_lf_sha256": {followup_file: hashes[followup_file]},
                        "staging_files": []}
            with patch.object(gate, "preflight_source", return_value=contract), \
                    patch.object(gate, "_git", return_value=""), \
                    patch("validation.v31_1.bridge.read_followup", return_value=followup), \
                    patch("validation.v31_1.pins.FOLLOWUP_MANIFEST_SHA256", hashes[manifest_file]), \
                    patch.object(gate, "_read_contract", return_value=contract), \
                    patch.object(gate, "_verify_contract_files"):
                gate.stage_current_files(source, target)
            self.assertFalse((target / ".git").exists())
            for name in (*candidate, *routes, contract_file, followup_file, *support_files,
                         manifest_file, pins_file):
                self.assertEqual((target / name).read_bytes(), (source / name).read_bytes(), name)

    def test_gitless_predeploy_entrypoint_authenticates_current_and_historical_contracts(self):
        source = Path(os.environ.get("PQM_V311_TRUSTED_SOURCE_ROOT")
                      or Path(__file__).resolve().parents[2]).resolve()
        with tempfile.TemporaryDirectory(prefix="pqm-v312-predeploy-") as temp_name:
            temp = Path(temp_name)
            staging = temp / "gitless-image"
            staging.mkdir()
            gate.stage_current_files(source, staging)
            self.assertFalse((staging / ".git").exists())
            entrypoint_source = (staging / "validation/docker_release_gate.py").read_text(encoding="utf-8")
            self.assertIn("run_predeploy_preflight(root, env)", entrypoint_source)
            self.assertNotIn("v311.preflight(root,'predeploy')", entrypoint_source)
            self.assertIn("--v312-predeploy-child", (staging / "validation/run_local_release.py").read_text(encoding="utf-8"))
            self.assertIn("PREDEPLOY_CHILD_TESTS", entrypoint_source)
            command = [sys.executable, "-B", str(staging / "validation/docker_release_gate.py"),
                       "--v312-preflight"]
            env = {key: os.environ[key] for key in (
                "PATH", "SystemRoot", "WINDIR", "COMSPEC", "TEMP", "TMP", "PYTHONPATH")
                if key in os.environ}
            env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1",
                       PQM_V311_TEMP=str(temp), PQM_TEST_NETWORK_ISOLATION="1")

            def run_gate():
                return subprocess.run(command, cwd=staging, env=env, capture_output=True,
                    text=True, encoding="utf-8", errors="replace", check=False)

            result = run_gate()
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            runtime = staging / "edr_sync_v2.py"
            runtime_original = runtime.read_bytes()
            try:
                runtime.write_bytes(runtime_original + b"\n# runtime tamper\n")
                tampered = run_gate()
                self.assertNotEqual(tampered.returncode, 0)
                self.assertIn("candidate file SHA mismatch", tampered.stdout + tampered.stderr)
            finally:
                runtime.write_bytes(runtime_original)

            contract_path = staging / gate.CONTRACT_PATH
            contract_original = contract_path.read_bytes()
            try:
                contract_path.write_text(contract_path.read_text(encoding="utf-8").replace(
                    '"history_commit": "36ea1776188740ded0d6bd37680386dca0ef580f"',
                    '"history_commit": "0000000000000000000000000000000000000000"'),
                    encoding="utf-8", newline="\n")
                wrong_route = run_gate()
                self.assertNotEqual(wrong_route.returncode, 0)
                self.assertIn("contract SHA mismatch", wrong_route.stdout + wrong_route.stderr)
            finally:
                contract_path.write_bytes(contract_original)

            archive = staging / "validation/v31_1/baseline_v31.zip"
            unavailable = archive.with_suffix(".zip.unavailable")
            archive.replace(unavailable)
            try:
                missing_history = run_gate()
                self.assertNotEqual(missing_history.returncode, 0)
                self.assertIn("Missing or unsafe package dependency", missing_history.stdout + missing_history.stderr)
            finally:
                unavailable.replace(archive)

            archive_original = archive.read_bytes()
            try:
                archive.write_bytes(archive_original + b"corrupt-history-archive")
                corrupted_history = run_gate()
                self.assertNotEqual(corrupted_history.returncode, 0,
                                    corrupted_history.stdout + corrupted_history.stderr)
            finally:
                archive.write_bytes(archive_original)

            predeploy = staging / "validation/docker_release_gate.py"
            predeploy_original = predeploy.read_bytes()
            try:
                invocation = b"preflight_receipt = run_predeploy_preflight(root, env)"
                self.assertGreaterEqual(predeploy_original.count(invocation), 2)
                predeploy.write_bytes(predeploy_original.replace(invocation, b"pass", 1))
                missing_validator = run_gate()
                self.assertNotEqual(missing_validator.returncode, 0,
                                    missing_validator.stdout + missing_validator.stderr)

                predeploy.write_bytes(predeploy_original.replace(
                    invocation, b'preflight_receipt = {"gate": "v31.2-predeploy"}', 1))
                fake_success = run_gate()
                self.assertNotEqual(fake_success.returncode, 0, fake_success.stdout + fake_success.stderr)
                self.assertIn("entrypoint integrity mismatch", fake_success.stdout + fake_success.stderr)

                # Exact independent-acceptance attack, including the modified
                # entrypoint's own SHA: the caller cannot authorize itself.
                forged = (b'preflight_receipt = {"gate": "v31.2-predeploy", '
                          b'"entrypoint_lf_sha256": hashlib.sha256('
                          b'Path(__file__).read_bytes().replace(b"\\r\\n", b"\\n")).hexdigest()}')
                predeploy.write_bytes(predeploy_original.replace(invocation, forged))
                forged_with_files = run_gate()
                self.assertNotEqual(forged_with_files.returncode, 0,
                                    forged_with_files.stdout + forged_with_files.stderr)
                self.assertIn("entrypoint integrity mismatch",
                              forged_with_files.stdout + forged_with_files.stderr)
                launcher = [sys.executable, "-B", str(staging / "validation/v31_2/release_gate.py"),
                            "--phase", "predeploy"]
                external_reject = subprocess.run(launcher, cwd=staging, env=env, capture_output=True,
                    text=True, encoding="utf-8", errors="replace", timeout=180)
                self.assertNotEqual(external_reject.returncode, 0,
                                    external_reject.stdout + external_reject.stderr)
                self.assertIn("candidate file SHA mismatch",
                              external_reject.stdout + external_reject.stderr)
                contract_path.unlink()
                runtime.unlink()
                try:
                    forged_without_files = run_gate()
                    self.assertNotEqual(forged_without_files.returncode, 0,
                                        forged_without_files.stdout + forged_without_files.stderr)
                    self.assertIn("contract is missing", forged_without_files.stdout + forged_without_files.stderr)
                    external_missing = subprocess.run(launcher, cwd=staging, env=env, capture_output=True,
                        text=True, encoding="utf-8", errors="replace", timeout=180)
                    self.assertNotEqual(external_missing.returncode, 0,
                                        external_missing.stdout + external_missing.stderr)
                finally:
                    contract_path.write_bytes(contract_original)
                    runtime.write_bytes(runtime_original)

            finally:
                predeploy.write_bytes(predeploy_original)

            release_gate_file = staging / "validation/v31_2/release_gate.py"
            release_gate_original = release_gate_file.read_bytes()
            try:
                release_gate_file.write_bytes(release_gate_original.replace(
                    b'    "test_nazk_workflow.py",\n', b'', 1))
                missing_child = run_gate()
                self.assertNotEqual(missing_child.returncode, 0, missing_child.stdout + missing_child.stderr)
                self.assertIn("routing file SHA mismatch", missing_child.stdout + missing_child.stderr)
            finally:
                release_gate_file.write_bytes(release_gate_original)

            docker_entrypoint = staging / "validation/docker_release_gate.py"
            docker_original = docker_entrypoint.read_bytes()
            line_ending = b"\r\n" if b"\r\n" in docker_original else b"\n"
            child_invocation = b"".join((
                b'        *[[sys.executable, str(root / "validation/run_local_release.py"),\n'
                b'           "--v312-predeploy-child", test_name]\n'
                b'          for test_name in v312.PREDEPLOY_CHILD_TESTS],\n'
            ).splitlines(keepends=True)).replace(b"\n", line_ending)
            try:
                self.assertIn(child_invocation, docker_original)
                docker_entrypoint.write_bytes(docker_original.replace(child_invocation, b"", 1))
                skipped_child = run_gate()
                self.assertNotEqual(skipped_child.returncode, 0,
                                    skipped_child.stdout + skipped_child.stderr)
                self.assertIn("entrypoint integrity mismatch",
                              skipped_child.stdout + skipped_child.stderr)
            finally:
                docker_entrypoint.write_bytes(docker_original)

    def test_gitless_predeploy_child_commands_use_v312_current_route(self):
        docker_source = Path(docker_gate.__file__).read_text(encoding="utf-8")
        runner_source = (Path(gate.__file__).resolve().parents[1] / "run_local_release.py").read_text(encoding="utf-8")
        self.assertEqual(gate.PREDEPLOY_CHILD_TESTS, (
            "test_nazk_workflow.py",
            "test_release_gate_infrastructure.py",
            "test_nazk_task_relevance.py",
            "test_historical_applications_read_only.py",
        ))
        self.assertIn("for test_name in v312.PREDEPLOY_CHILD_TESTS", docker_source)
        self.assertIn('"--v312-predeploy-child", test_name', docker_source)
        self.assertIn("v312.predeploy_preflight(ROOT)", runner_source)
        self.assertIn("not v312_predeploy_child", runner_source)
        self.assertNotIn("v311.preflight(ROOT,'local')", runner_source.split(
            "if v312_predeploy_child:", 1)[1].split("elif mandatory_requested", 1)[0])

    def test_actual_child_entrypoints_discover_and_execute_only_the_pinned_modules(self):
        source = Path(os.environ.get("PQM_V311_TRUSTED_SOURCE_ROOT")
                      or Path(__file__).resolve().parents[2]).resolve()
        contract = gate._read_contract(source)
        with tempfile.TemporaryDirectory(prefix="pqm-v312-addressed-") as folder:
            temp = Path(folder)
            stage = temp / "gitless"
            stage.mkdir()
            gate.stage_current_files(source, stage)
            env = {key: os.environ[key] for key in (
                "PATH", "SystemRoot", "WINDIR", "COMSPEC", "TEMP", "TMP") if key in os.environ}
            env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1",
                       PYTHONPATH=str(stage / "validation/test_runtime"),
                       PQM_V311_TEMP=str(temp), PQM_TEST_NETWORK_ISOLATION="1")
            expected_counts = {"test_nazk_workflow.py": (77, 77),
                               "test_release_gate_infrastructure.py": (17, 15),
                               "test_nazk_task_relevance.py": (15, 15),
                               "test_historical_applications_read_only.py": (4, 4)}
            for name in gate.PREDEPLOY_CHILD_TESTS:
                with self.subTest(child=name):
                    result = subprocess.run([sys.executable, "-B", str(stage / "validation/run_local_release.py"),
                        "--v312-predeploy-child", name], cwd=stage, env=env,
                        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
                    if os.environ.get("PQM_V312_INFRA_EVIDENCE"):
                        evidence = Path(os.environ["PQM_V312_INFRA_EVIDENCE"])
                        evidence.mkdir(parents=True, exist_ok=True)
                        (evidence / (Path(name).stem + ".log")).write_text(
                            result.stdout + result.stderr, encoding="utf-8")
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    records = [json.loads(line.removeprefix("V312_CHILD_RESULT "))
                               for line in result.stdout.splitlines() if line.startswith("V312_CHILD_RESULT ")]
                    self.assertEqual(len(records), 1)
                    record = records[0]
                    self.assertEqual(record["pattern"], name)
                    self.assertEqual(record["discovered"], contract["predeploy_child_inventory"][name]["discovered"])
                    self.assertEqual(record["selected"], contract["predeploy_child_inventory"][name]["selected"])
                    self.assertEqual(record["executed"], record["selected"])
                    self.assertEqual((len(record["discovered"]), len(record["executed"])), expected_counts[name])
                    self.assertEqual((record["failures"], record["errors"], record["skipped"]), (0, 0, 0))

    def test_actual_child_entrypoint_rejects_missing_invalid_and_unknown_selection(self):
        runner = Path(__file__).resolve().parents[1] / "run_local_release.py"
        for args in ([], ["test_missing.py"], ["test_*.py"], ["../test_nazk_workflow.py"],
                     ["--mandatory"], ["test_nazk_workflow.py", "test_nazk_task_relevance.py"]):
            with self.subTest(args=args):
                result = subprocess.run([sys.executable, "-B", str(runner),
                    "--v312-predeploy-child", *args], capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=180)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Unknown V31.2 predeploy child test", result.stdout + result.stderr)
                self.assertNotIn("V312_CHILD_RESULT", result.stdout)
                self.assertNotIn("Ran ", result.stderr)

    def test_actual_history_staging_uses_exact_clean_parent(self):
        source = Path(os.environ.get("PQM_V311_TRUSTED_SOURCE_ROOT")
                      or Path(__file__).resolve().parents[2]).resolve()
        contract = gate._read_contract(source)
        with tempfile.TemporaryDirectory(prefix="pqm-v312-ci-parent-") as folder:
            target = Path(folder) / "history"
            result = subprocess.run([sys.executable, "-B", str(source / "validation/v31_2/release_gate.py"),
                "--phase", "stage-history", "--root", str(source), "--target", str(target)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(json.loads(result.stdout.splitlines()[-1]), {
                "history_commit": contract["baseline_commit"], "history_tree": contract["baseline_tree"]})
            gate._verify_pinned_identity(target, contract["baseline_commit"], contract["baseline_tree"])
            self.assertEqual(gate._git(target, "status", "--porcelain", "--untracked-files=all"), "")

    def test_extended_route_rejects_noncurrent_modules_and_empty_suite(self):
        from types import ModuleType
        with tempfile.TemporaryDirectory(prefix="pqm-v312-extended-origin-") as folder:
            root = Path(folder)
            path = root / "test_current.py"
            path.write_text("# current test module\n", encoding="utf-8")
            name = "v312_extended_origin_fixture"
            module = ModuleType(name)
            module.__file__ = str(path)
            case = type("CurrentCase", (unittest.TestCase,), {
                "__module__": name, "test_current": lambda self: None})
            with patch.dict(sys.modules, {name: module}), patch.object(gate, "_read_contract", return_value={}), \
                    patch.object(gate, "_verify_contract_files"):
                gate.verify_current_extended_suite(unittest.TestSuite([case("test_current")]), root)
                with self.assertRaisesRegex(RuntimeError, "Empty V31.2 extended suite"):
                    gate.verify_current_extended_suite(unittest.TestSuite(), root)
                with self.assertRaisesRegex(RuntimeError, "current Gitless staging"):
                    gate.verify_current_extended_suite(unittest.TestSuite([case("test_current")]), root / "other")

    def test_extended_route_requires_each_historical_assertion_exactly_once(self):
        class Leaf(unittest.TestCase):
            def __init__(self, identity):
                super().__init__('runTest');self.identity=identity
            def runTest(self):pass
            def id(self):return self.identity
        names=gate.EXTENDED_PINNED_TEST_IDS
        with patch.object(gate, 'verify_current_extended_suite'), patch.object(gate, '_read_contract', return_value={}):
            for ids in ([], [names[0]], [*names, names[0]]):
                with self.subTest(ids=ids), self.assertRaisesRegex(RuntimeError, 'Missing or duplicated'):
                    gate.route_extended_suite(unittest.TestSuite(Leaf(name) for name in ids), Path('.'), Path('.'))
            routed=gate.route_extended_suite(unittest.TestSuite([*(Leaf(name) for name in names), Leaf('current.unchanged')]), Path('.'), Path('.'))
            self.assertEqual(routed.countTestCases(), 2)
            with patch.object(gate, '_run_extended_versioned_checks', side_effect=RuntimeError('synthetic baseline/current route failure')) as run:
                result=unittest.TestResult();routed.run(result)
            run.assert_called_once()
            self.assertEqual(len(result.errors), 1)
            self.assertFalse(result.wasSuccessful())

    def test_container_oauth_route_rejects_missing_duplicate_or_foreign_tests(self):
        class Leaf(unittest.TestCase):
            def __init__(self, identity):super().__init__('runTest');self.identity=identity
            def runTest(self):pass
            def id(self):return self.identity
        old=[name for name in gate.V311_PINNED_DIRECT_TEST_IDS if name.startswith('test_google_oauth_hotfix.')]
        current=['test_google_oauth_hotfix.GoogleOAuthHotfixTests.test_fixture_'+str(i) for i in range(13)]
        valid=[*old,*current]
        selected=gate.current_oauth_suite(unittest.TestSuite(Leaf(name) for name in valid))
        self.assertEqual([case.id() for case in selected],current)
        for ids in ([], valid[1:], [*old,*current[:-1],current[0]], [old[0],old[0],*current], [*old,*current[:-1],'foreign.test']):
            with self.subTest(ids=ids), self.assertRaisesRegex(RuntimeError,'OAuth'):
                gate.current_oauth_suite(unittest.TestSuite(Leaf(name) for name in ids))

    def test_actual_docker_entrypoint_propagates_nonzero_child_exit(self):
        from types import SimpleNamespace
        from subprocess import CalledProcessError

        def fail_child(command, **kwargs):
            if kwargs.get("check"):
                raise CalledProcessError(23, command)
            return SimpleNamespace(returncode=23)

        with patch.object(docker_gate, "run_predeploy_preflight", return_value={
                "gate": "v31.2-predeploy",
                "entrypoint_lf_sha256": hashlib.sha256(
                    Path(docker_gate.__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()}), \
             patch.object(docker_gate.subprocess, "run", side_effect=fail_child), \
             patch.object(sys, "argv", [docker_gate.__file__]):
            with self.assertRaises(CalledProcessError) as raised:
                docker_gate.main()
        self.assertEqual(raised.exception.returncode, 23)

    def test_skipped_historical_test_blocks_suite(self):
        result = unittest.TestResult()
        result.skipped.append((object(), "synthetic pinned-history skip"))
        with self.assertRaisesRegex(RuntimeError, "Required Release Gate test suite failed"):
            gate._require_successful_result(result)

    def test_missing_any_required_versioned_route_blocks_suite(self):
        contract = {
            "v311_candidate_excluded_test_ids": list(gate.V311_CANDIDATE_EXCLUDED_TEST_IDS),
            "v311_pinned_runner_test_ids": list(gate.V311_PINNED_RUNNER_TEST_IDS),
            "v311_pinned_direct_test_ids": list(gate.V311_PINNED_DIRECT_TEST_IDS[:-1]),
            "v311_pinned_root_alias_test_ids": list(gate.V311_PINNED_ROOT_ALIAS_TEST_IDS),
            "v311_candidate_suite_count": 113,
            "v311_pinned_runner_test_count": len(gate.V311_PINNED_RUNNER_TEST_IDS),
            "pinned_historical_test_count": len(gate.V311_PINNED_RUNNER_TEST_IDS) + len(gate.V311_PINNED_DIRECT_TEST_IDS),
            "pinned_v31_test_count": len(gate.V31_PINNED_TEST_IDS),
        }
        with self.assertRaisesRegex(RuntimeError, "Explicit version-routing inventory mismatch"):
            gate._verify_versioned_route_inventory(contract)

    def test_pinned_routes_are_scheduled_without_outer_suite_placeholders(self):
        class Candidate(unittest.TestCase):
            def test_current(self):
                pass
        class GoogleRuntimeTests(unittest.TestCase):
            def test_conflict_xlsx_real_preview_matches_sheet_and_row_identity(self):
                pass
        Candidate.__module__ = "test_edr_sync_v2"
        GoogleRuntimeTests.__module__ = "test_google_runtime"
        contract = {
            "v311_pinned_runner_test_ids": list(gate.V311_PINNED_RUNNER_TEST_IDS),
            "v311_pinned_direct_test_ids": list(gate.V311_PINNED_DIRECT_TEST_IDS),
            "v311_pinned_root_alias_test_ids": list(gate.V311_PINNED_ROOT_ALIAS_TEST_IDS),
            "v311_pre_followup_test_id": gate.V311_PRE_FOLLOWUP_TEST_ID,
            "history_test": "validation.local_release_20260911.test_sandbox_edr_review.SandboxEdrReviewTests.test_google_grid_requires_kyiv_timezone_and_preserves_cell_presence",
            "v31_history_test_ids": list(gate.V31_PINNED_TEST_IDS),
        }
        staging = Path(tempfile.gettempdir()) / "pqm-v312-route-staging"
        with patch.object(gate, "_read_contract", return_value=contract), \
                patch.object(gate, "_verify_contract_files"), \
                patch("validation.v31_1.bridge.read_followup"), \
                patch.object(gate, "_verify_required_suite", return_value=[Candidate("test_current"),
                    GoogleRuntimeTests("test_conflict_xlsx_real_preview_matches_sheet_and_row_identity")]):
            routed = gate.route_suite(unittest.TestSuite([Candidate("test_current"),
                GoogleRuntimeTests("test_conflict_xlsx_real_preview_matches_sheet_and_row_identity")]),
                                      staging, Path(tempfile.gettempdir()) / "pinned-source")
        descriptions = [test.shortDescription() for test in routed]
        self.assertIn("V31.2 current regression/effectiveValue and routing controls", descriptions)
        self.assertIn("Addressed V31.1 assertions on exact V31.1 snapshot", descriptions)
        self.assertIn("V31.1 bridge workflow assertion on exact pre-follow-up snapshot", descriptions)
        self.assertIn("V31 candidate integrity assertion on exact V31 snapshot", descriptions)
        self.assertIn("V31.1-compatible EDR regressions on current V31.2 candidate", descriptions)
        leaves = []
        def collect(group):
            for item in group:
                if isinstance(item, unittest.TestSuite):
                    collect(item)
                else:
                    leaves.append(item.id())
        collect(routed)
        self.assertNotIn(
            "test_google_runtime.GoogleRuntimeTests.test_conflict_xlsx_real_preview_matches_sheet_and_row_identity",
            leaves)

    def test_wrong_historical_tree_blocks(self):
        with patch.object(gate, "_git", side_effect=["expected-commit", "wrong-tree"]):
            with self.assertRaisesRegex(RuntimeError, "tree mismatch"):
                gate._verify_pinned_identity(Path("."), "expected-commit", "expected-tree")

    def test_wrong_historical_commit_blocks_checkout(self):
        contract = {
            "history_commit": "expected-commit", "history_tree": "expected-tree",
            "history_test_path": "validation/test_protected.py",
            "history_test_raw_sha256": "0" * 64, "history_test_blob": "expected-blob",
        }
        with patch.object(gate, "_git", return_value="wrong-commit"):
            with self.assertRaisesRegex(RuntimeError, "wrong pinned commit"):
                gate._verify_pinned_checkout(Path("."), contract)

    def test_missing_historical_snapshot_blocks_checkout(self):
        contract = {
            "history_commit": "expected-commit", "history_tree": "expected-tree",
            "history_test_path": "validation/test_protected.py",
            "history_test_raw_sha256": "0" * 64, "history_test_blob": "expected-blob",
        }
        with tempfile.TemporaryDirectory(prefix="pqm-v312-missing-snapshot-") as temp:
            with self.assertRaisesRegex(RuntimeError, "Git verification failed"):
                gate._verify_pinned_checkout(Path(temp), contract)

    def test_incomplete_gitless_staging_blocks_current_candidate(self):
        contract = {
            "candidate_lf_sha256": {name: "0" * 64 for name in gate.CURRENT_REQUIRED_FILES},
            "route_lf_sha256": {name: "0" * 64 for name in gate.ROUTE_FILES},
        }
        with tempfile.TemporaryDirectory(prefix="pqm-v312-incomplete-staging-") as temp:
            with self.assertRaisesRegex(RuntimeError, "candidate file is missing"):
                gate._verify_contract_files(Path(temp), contract)

    def test_current_suite_imported_from_pinned_tree_is_rejected(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory(prefix="pqm-v312-current-origin-") as temp:
            historical = Path(temp) / "historical" / "test_v312.py"
            historical.parent.mkdir()
            historical.write_text("# pinned copy", encoding="utf-8")
            module = SimpleNamespace(__file__=str(historical))
            with self.assertRaisesRegex(RuntimeError, "not imported from current Gitless staging"):
                gate._verify_current_module_origin("validation.v31_2.test_v312", module,
                                                   Path(temp) / "current")

    def test_missing_effective_value_test_blocks(self):
        with tempfile.TemporaryDirectory(prefix="pqm-v312-missing-effective-") as temp:
            test_path = Path(temp) / "test_v312.py"
            test_path.write_text("import unittest\nclass V312GoogleParsingTests(unittest.TestCase):\n    pass\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "effectiveValue test is missing"):
                gate._verify_effective_value_source(test_path)

    def test_skipped_effective_value_test_blocks(self):
        with tempfile.TemporaryDirectory(prefix="pqm-v312-skipped-effective-") as temp:
            test_path = Path(temp) / "test_v312.py"
            test_path.write_text(
                "import unittest\nclass V312GoogleParsingTests(unittest.TestCase):\n"
                "    @unittest.skip('synthetic mutation')\n"
                "    def test_date_reader_uses_effective_serial_not_display_format(self): pass\n",
                encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "marked skipped"):
                gate._verify_effective_value_source(test_path)

    def test_empty_effective_value_replacement_blocks_by_content_hash(self):
        with tempfile.TemporaryDirectory(prefix="pqm-v312-empty-test-") as temp:
            empty = Path(temp) / "test_v312.py"
            empty.write_bytes(b"")
            with self.assertRaisesRegex(RuntimeError, "effectiveValue test content was substituted"):
                gate._require_lf_sha(empty, "0" * 64, "effectiveValue test content was substituted")

    def test_failing_v312_regression_result_blocks(self):
        result = unittest.TestResult()
        result.failures.append((object(), "synthetic failure"))
        with self.assertRaisesRegex(RuntimeError, "Required Release Gate test suite failed"):
            gate._require_suite_ok(result)

    def test_skipped_current_or_historical_result_blocks(self):
        result = unittest.TestResult()
        result.skipped.append((object(), "synthetic skip"))
        with self.assertRaisesRegex(RuntimeError, "Required Release Gate test suite failed"):
            gate._require_suite_ok(result)

    def test_failed_historical_route_propagates_nonzero_exit(self):
        failed = subprocess.CompletedProcess(["python", "pinned-test"], 23, "", "synthetic failure")
        with patch.object(gate.subprocess, "run", return_value=failed):
            with self.assertRaisesRegex(RuntimeError, "failed with exit code 23"):
                gate._run_command(["python", "pinned-test"], cwd=Path("."), env={}, label="Historical route")

    def test_corrupted_historical_test_blob_blocks(self):
        contract = {
            "history_commit": "expected-commit", "history_tree": "expected-tree",
            "history_test_path": "validation/test_protected.py",
            "history_test_raw_sha256": "0" * 64, "history_test_blob": "expected-blob",
        }
        with tempfile.TemporaryDirectory(prefix="pqm-v312-corrupt-snapshot-") as temp:
            checkout = Path(temp)
            target = checkout / contract["history_test_path"]
            target.parent.mkdir(parents=True)
            target.write_bytes(b"corrupted snapshot")
            with patch.object(gate, "_git", side_effect=["expected-commit", "expected-tree", "", "wrong-blob"]):
                with self.assertRaisesRegex(RuntimeError, "corrupt or substituted"):
                    gate._verify_pinned_checkout(checkout, contract)


if __name__ == "__main__":
    unittest.main()
