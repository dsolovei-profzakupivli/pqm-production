"""Pre-deploy STOP/GO on the built image, using disposable synthetic data only.

Never inherits live PQM config/secrets or opens persistent storage. A failure
exits nonzero so Render keeps the previous maintenance instance running.
"""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def run_predeploy_preflight(root, env):
    """Use the authenticated V31.2 runner as the image's external trust check."""
    command = [sys.executable, str(root / "validation/run_local_release.py"),
               "--v312-predeploy-check"]
    result = subprocess.run(command, cwd=root, env=env, capture_output=True,
                            text=True, encoding="utf-8", errors="replace",
                            check=False, timeout=180)
    if result.returncode:
        raise RuntimeError("V31.2 predeploy check failed: " + (result.stdout + result.stderr)[-4000:])
    try:
        receipt = __import__("json").loads(result.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError) as exc:
        raise RuntimeError("V31.2 predeploy check returned no authenticated receipt") from exc
    require_preflight_receipt(receipt)
    return receipt


def require_preflight_receipt(receipt):
    raw = Path(__file__).read_bytes().replace(b"\r\n", b"\n")
    expected = hashlib.sha256(raw).hexdigest()
    if receipt != {"gate": "v31.2-predeploy", "entrypoint_lf_sha256": expected}:
        raise RuntimeError("V31.2 predeploy receipt does not authenticate this entrypoint")
    return True


def isolated_test_environment(source=None):
    """Keep the synthetic predeploy gate isolated from live configuration."""
    source = os.environ if source is None else source
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "PYTHONUNBUFFERED": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": str(Path(__file__).resolve().parent / "test_runtime"),
        "PQM_TEST_NETWORK_ISOLATION": "1",
        "PQM_RELEASE_SCHEMA_ONLY": "1",
        "PQM_ENABLE_NAZK_WORKFLOW": "0",
        "PQM_V311_TEMP": tempfile.gettempdir(),
    }
    return env


def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root))
    from validation.v31_2 import release_gate as v312
    v312.authenticate_predeploy_entrypoint(root, Path(__file__))
    env = isolated_test_environment()
    if sys.argv[1:]==['--v312-preflight']:
        preflight_receipt = run_predeploy_preflight(root, env)
        require_preflight_receipt(preflight_receipt)
        return 0
    if sys.argv[1:]:raise RuntimeError('Unknown predeploy Gate arguments')
    preflight_receipt = run_predeploy_preflight(root, env)
    require_preflight_receipt(preflight_receipt)
    commands = [
        [sys.executable, "-B", "-m", "unittest", "-v", "validation.v31_2.test_v312"],
        [sys.executable, str(root / "validation/test_sandbox_theme.py")],
        [sys.executable, str(root / "validation/sandbox_smoke.py")],
        [sys.executable, str(root / "validation/sandbox_editable_smoke.py")],
        [sys.executable, str(root / "validation/sandbox_documents_smoke.py")],
        [sys.executable, str(root / "validation/sandbox_amcu_smoke.py")],
        [sys.executable, str(root / "validation/sandbox_prozorro_smoke.py")],
        [sys.executable, str(root / "validation/sandbox_scheduler_smoke.py")],
        ["node", "validation/sandbox_prozorro_ui.cjs"],
        ["node", "validation/sandbox_appeals_refresh_ui.cjs"],
        ["node", "validation/sandbox_appeals_declension_ui.cjs"],
        ["node", "validation/sandbox_appeals_contract_controls_ui.cjs"],
        ["node", "validation/appeals_p2_chronology_ui.cjs"],
        ["node", "validation/appeals_p3_justification_ui.cjs"],
        ["node", "validation/appeals_admin_deadline_ui.cjs"],
        ["node", "validation/navigation_back_slot_ui.cjs"],
        ["node", "validation/sandbox_supplier_ux_current.cjs"],
        [sys.executable, str(root / "validation/release_0916_smoke.py")],
        [sys.executable, str(root / "validation/nazk_scheduler_failure_smoke.py")],
        [sys.executable, str(root / "validation/nazk_recovery_unit_smoke.py")],
        [sys.executable, str(root / "validation/nazk_evidence_migration_smoke.py")],
        [sys.executable, "-m", "unittest", "discover", "-s",
         "validation/local_release_20260911", "-p", "test_nazk_registry_evidence.py", "-v"],
        ["node", "validation/nazk_evidence_ui.cjs"],
        ["node", "validation/nazk_application_presentation.cjs"],
        ["node", "validation/appeals_refresh_ui.cjs"],
        ["node", "validation/appeals_declension_ui.cjs"],
        ["node", "validation/supplier_ux_current.cjs"],
        *[[sys.executable, str(root / "validation/run_local_release.py"),
           "--v312-predeploy-child", test_name]
          for test_name in v312.PREDEPLOY_CHILD_TESTS],
    ]
    for command in commands:
        print("DOCKER GATE: synthetic check", command[-1], flush=True)
        timeout = 600 if command[:4] == [sys.executable, "-B", "-m", "unittest"] else 180
        subprocess.run(command, cwd=root, env=env, check=True, timeout=timeout)

    # Converter smoke cannot generate or replace any operational document.
    from docx import Document
    exe = shutil.which("soffice", path=env["PATH"]) or shutil.which("libreoffice", path=env["PATH"])
    if not exe:
        raise RuntimeError("STOP: DOCX/PDF converter unavailable in image")
    with tempfile.TemporaryDirectory(prefix="pqm-docker-pdf-gate-") as tmp:
        folder = Path(tmp)
        source = folder / "synthetic.docx"
        doc = Document()
        doc.add_paragraph("PQM — синтетична перевірка PDF; без робочих даних.")
        doc.save(source)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        subprocess.run([exe, "-env:UserInstallation=" + (folder / "profile").as_uri(),
                        "--headless", "--convert-to", "pdf", "--outdir", tmp, str(source)],
                       env=env, check=True, timeout=120)
        if not (folder / "synthetic.pdf").read_bytes().startswith(b"%PDF-"):
            raise RuntimeError("STOP: invalid PDF output")
        if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
            raise RuntimeError("STOP: converter altered source DOCX")
    print("DOCKER GATE: GO — HTTP, evidence, UI and PDF fixture passed; live DB writes=0", flush=True)


if __name__ == "__main__":
    main()
