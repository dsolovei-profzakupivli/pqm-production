"""Pre-deploy STOP/GO on the built image, using disposable synthetic data only.

Never inherits live PQM config/secrets or opens persistent storage. A failure
exits nonzero so Render keeps the previous maintenance instance running.
"""
import os
from pathlib import Path
import subprocess
import sys


def isolated_test_environment(source=None):
    """Keep the synthetic gate isolated while forwarding only pinned history archives."""
    source = os.environ if source is None else source
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "PYTHONUNBUFFERED": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": str(Path(__file__).resolve().parent / "test_runtime"),
        "PQM_TEST_NETWORK_ISOLATION": "1",
        "PQM_RELEASE_SCHEMA_ONLY": "1",
        "PQM_ENABLE_NAZK_WORKFLOW": "0",
    }
    for version in (*range(10, 31),127,128):
        for suffix in ("SNAPSHOT_ARCHIVE", "SNAPSHOT_ARCHIVE_SHA256"):
            key = f"PQM_INTEGRATED_V{version}_{suffix}"
            value = str(source.get(key, "")).strip()
            if value:
                env[key] = value
    return env


def main():
    root = Path(__file__).resolve().parents[1]
    env = isolated_test_environment()
    commands = [
        [sys.executable, str(root / "validation/test_sandbox_theme.py")],
        [sys.executable, str(root / "validation/sandbox_smoke.py")],
        [sys.executable, str(root / "validation/sandbox_editable_smoke.py")],
        [sys.executable, str(root / "validation/sandbox_documents_smoke_v329.py")],
        [sys.executable, str(root / "validation/sandbox_amcu_smoke.py")],
        [sys.executable, str(root / "validation/sandbox_prozorro_smoke.py")],
        [sys.executable, str(root / "validation/sandbox_scheduler_smoke.py")],
        ["node", "validation/sandbox_prozorro_ui.cjs"],
        ["node", "validation/sandbox_appeals_refresh_ui.cjs"],
        ["node", "validation/sandbox_appeals_declension_ui_v329.cjs"],
        ["node", "validation/sandbox_appeals_contract_controls_ui.cjs"],
        ["node", "validation/appeals_p2_chronology_ui.cjs"],
        ["node", "validation/appeals_p3_justification_ui.cjs"],
        ["node", "validation/appeals_admin_deadline_ui.cjs"],
        ["node", "validation/navigation_back_slot_ui.cjs"],
        ["node", "validation/sandbox_supplier_ux_v329.cjs"],
        [sys.executable, str(root / "validation/release_0916_smoke.py")],
        [sys.executable, str(root / "validation/nazk_scheduler_failure_smoke.py")],
        [sys.executable, str(root / "validation/nazk_recovery_unit_smoke.py")],
        [sys.executable, str(root / "validation/nazk_evidence_migration_smoke.py")],
        [sys.executable, "-m", "unittest", "discover", "-s",
         "validation/local_release_20260911", "-p", "test_nazk_registry_evidence.py", "-v"],
        ["node", "validation/nazk_evidence_ui_v329.cjs"],
        ["node", "validation/nazk_application_presentation.cjs"],
        ["node", "validation/appeals_refresh_ui.cjs"],
        ["node", "validation/appeals_declension_ui_v329.cjs"],
        ["node", "validation/supplier_ux_current.cjs"],
        [sys.executable, "validation/run_local_release_v329.py", "test_nazk_workflow.py"],
        [sys.executable, "validation/run_local_release_v329.py", "test_release_gate_infrastructure.py"],
        [sys.executable, "validation/run_local_release_v329.py", "test_nazk_task_relevance.py"],
        [sys.executable, "validation/run_local_release_v329.py", "test_historical_applications_read_only.py"],
    ]
    commands.append([sys.executable, str(root / "validation/csv_ui_gate_history.py"), "--supplier-history"])
    commands.extend([
        [sys.executable, str(root / "validation/document_release_history_v2.py"), "--accepted-node"],
        ["node", "validation/document_partial_selection.test.cjs"],
        ["node", "validation/sandbox_functionality_partial_ui.cjs"],
        [sys.executable, "validation/run_local_release_v329.py", "test_document_release_integrity_v1.py"],
        [sys.executable, "-m", "unittest", "validation.test_document_partial_selection",
         "validation.test_document_partial_http", "validation.test_mvs_parameter_statuses",
         "validation.test_v329_mvs_parameter_analysis", "validation.test_v329_document_check_policy"],
    ])
    commands.extend([[sys.executable,str(root/'validation/test_v329_k11_form.py')],[sys.executable,str(root/'validation/test_v329_wave2_targeted.py')]])
    commands.extend([[sys.executable,'validation/test_v329_wave2_remaining_v2.py'],[sys.executable,'-m','unittest','validation.test_v329_declension_contract','validation.test_v329_queue_contract_v2','validation.test_v329_queue_http_contract']])
    commands.append([sys.executable,'validation/test_v329_blockers.py'])
    commands.append([sys.executable,'validation/test_v329_residual_b1_b3.py'])
    commands.append(['node','--test','validation/drag_summary_v329.test.cjs'])
    commands.append(['node','--test','validation/document_check_ui_v329.test.cjs'])
    commands.append(['node','--test','validation/queue_statistics_ui_v329.test.cjs'])
    for command in commands:
        print("DOCKER GATE: synthetic check", command[-1], flush=True)
        if command[0]==sys.executable:command=[sys.executable,'-B','validation/v329_python_entry.py',*command[1:]]
        subprocess.run(command, cwd=root, env=env, check=True, timeout=180)

    env['PQM_V329_ACCEPTED_FIXTURE']=str(root/'ci/pqm-v329-independent/accepted_fixture_v1.py')
    subprocess.run([sys.executable,'-B','validation/v329_python_entry.py','validation/test_v329_docx_only.py'],cwd=root,env=env,check=True,timeout=180)
    print("DOCKER GATE V32.9: GO — DOCX, stored artifacts, HTTP/evidence/UI; PDF conversion N/A; live DB writes=0",flush=True)


if __name__ == "__main__":
    main()
