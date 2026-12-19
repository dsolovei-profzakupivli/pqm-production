"""Current V32.9 overlay; preserve the historical runner, pins and isolation.

Current selectors cover additive document form and the approved seven-case /
complete-cohort contracts. The routing keeps the number of discovered cases. Unchanged assertions are retained; superseded expectations have explicit successors. Historical modes
run the original source/manifest. This file never removes a test or guard.
"""
from pathlib import Path
import os,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

LEGACY=Path(__file__).with_name('run_local_release.py')
ALIASES={'validation.test_document_check_policy':'validation.test_v329_document_check_policy',
         'validation.test_mvs_parameter_analysis':'validation.test_v329_mvs_parameter_analysis'}
EXTRA=('validation/run_v329_document_history_v1.py', 'validation/amcu_card_layout_v329.cjs', 'validation/amcu_current_protocol_v329.cjs', 'validation/appeals_declension_ui_v329.cjs', 'validation/docker_release_gate_v329.py', 'validation/drag_summary_v329.test.cjs', 'validation/external_kpi_filters_v329.cjs', 'validation/fixtures/v329_historical_closure_v1.json', 'validation/fixtures/v329_k9_original.json', 'validation/fixtures/v329_k9_original.png', 'validation/fixtures/v329_messages_execution_closure_v2.json', 'validation/framework_registry_race_v329.cjs', 'validation/nazk_evidence_ui_v329.cjs', 'validation/run_local_release_v329.py', 'validation/run_v329_messages_history_v2.py', 'validation/sandbox_appeals_declension_ui_v329.cjs', 'validation/sandbox_supplier_ux_v329.cjs', 'validation/test_v329_blockers.py', 'validation/test_v329_declension_contract.py', 'validation/test_v329_document_check_policy.py', 'validation/test_v329_docx_only.py', 'validation/test_v329_k11_form.py', 'validation/test_v329_mvs_parameter_analysis.py', 'validation/test_v329_queue_contract.py', 'validation/test_v329_queue_contract_v2.py', 'validation/test_v329_queue_http_contract.py', 'validation/test_v329_residual_b1_b3.py', 'validation/test_v329_wave2_remaining.py', 'validation/test_v329_wave2_remaining_v2.py', 'validation/test_v329_wave2_targeted.py', 'validation/v329_archive_fixture.py', 'validation/v329_completed_test_amcu_card_layout.py', 'validation/v329_completed_test_amcu_current_protocol.py', 'validation/v329_completed_test_card_declension_generation.py', 'validation/v329_completed_test_declension_overrides.py', 'validation/v329_completed_test_derived_fields.py', 'validation/v329_completed_test_document_bindings.py', 'validation/v329_completed_test_document_check_current_acceptance.py', 'validation/v329_completed_test_document_release_integrity_v1.py', 'validation/v329_completed_test_external_kpi_filters.py', 'validation/v329_completed_test_manager_rnokpp_document.py', 'validation/v329_completed_test_operational_tasks.py', 'validation/v329_completed_test_registry_profile_loading.py', 'validation/v329_completed_test_registry_ux_cleanup.py', 'validation/v329_completed_test_release_gate_infrastructure.py', 'validation/v329_completed_test_supplier_evidence_shadow_hooks_v3.py', 'validation/v329_completed_test_supplier_filter_excel.py', 'validation/v329_completed_test_task_documents.py', 'validation/v329_completed_test_termination_documents.py', 'validation/v329_completed_test_violation_reports.py', 'validation/v329_current_contracts.py', 'validation/v329_historical_closure_v1.py', 'validation/v329_python_entry.py', 'validation/v329_remaining_ui.py', 'validation/v329_remaining_ui_v2.py', 'validation/v329_result_recording.py', 'validation/v329_targeted_ui.py', 'validation/v329_targeted_ui_v2.py', 'validation/v329_ui_inputs_v2.py', 'validation/v32_9_ui_wave1.py')

def current_source():
    source=LEGACY.read_text(encoding='utf-8')
    if os.environ.get('PQM_RELEASE_MODE')=='historical_integrity':return source
    for old,new in ALIASES.items():
        token=repr(old)
        if source.count(token)!=1:raise RuntimeError('Historical release selector changed; review V32.9 overlay')
        source=source.replace(token,repr(new))
    source=source.replace("validation/run_messages_integrated_v1_history_addendum.py","validation/run_v329_messages_history_v2.py")
    source=source.replace("validation/document_release_history_v2.py","validation/run_v329_document_history_v1.py")
    token="            result=unittest.TextTestRunner(verbosity=2).run(suite)"
    if source.count(token)!=1:raise RuntimeError('Historical suite entry changed; review V32.9 routing')
    source=source.replace(token,"            from validation.v329_current_contracts import route_suite\n            suite=route_suite(suite)\n"+token)
    source=source.replace(token,"            from validation.v329_result_recording import run as run_recorded_suite\n            result=run_recorded_suite(suite)")
    return source


def main():
    from validation.v329_historical_closure_v1 import install
    install(Path(__file__).resolve().parents[1])
    scope={'__name__':'v329_current_release','__file__':str(LEGACY)}
    exec(compile(current_source(),str(LEGACY),'exec'),scope)
    if os.environ.get('PQM_RELEASE_MODE')!='historical_integrity':
        original=scope['load_package_manifest']
        def with_current_dependencies(root):
            manifest=original(root)
            for path in EXTRA:
                if not (Path(root)/path).is_file():raise FileNotFoundError('Missing V32.9 test dependency: '+path)
                if path not in manifest['infrastructure_auxiliary_files']:manifest['infrastructure_auxiliary_files'].append(path)
            return manifest
        scope['load_package_manifest']=with_current_dependencies
    return scope['main']()

if __name__=='__main__':raise SystemExit(main())
