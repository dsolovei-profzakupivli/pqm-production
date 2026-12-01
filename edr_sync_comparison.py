"""EDR comparison/decision view. No writes, caches, network or startup hooks."""
import edr_sync_v2 as policy

FIELDS = ('manager_name', 'edr_status', 'full_name', 'short_name',
          'termination_decision_details', 'termination_record_date',
          'termination_record_number', 'edr_notes')


def finalize(preview):
    """Finalize one field/row plan, shared by Preview/details/XLSX/Apply."""
    detected = available = blocked = skipped = 0
    business_codes = set()
    field_counts = {field: {'detected': 0, 'available': 0, 'blocked': 0, 'skipped': 0}
                    for field in (*FIELDS, 'verification_pair')}
    available_field_codes = {field: set() for field in field_counts}
    ready_changes = ready_noop = 0
    ready_supplier_codes = set()
    ready_changed_codes = set()
    ready_unchanged_codes = set()
    ready_business_codes = set()
    ready_existing_business_codes = set()
    ready_buckets = {key: set() for key in (
        'first_google', 'business_changes', 'verification_only', 'no_business_changes',
        'business_and_verification')}
    supplier_codes = set()
    matched_codes = set()
    unmatched_codes = set()
    invalid_codes = set()
    conflict_codes = set()
    manager_identity_codes = set()
    manager_enrichment_codes = set()
    manager_first_set_codes = set()
    current_supplier_name_codes = set()
    first_edr_status_codes = set()
    first_full_name_codes = set()
    first_short_name_codes = set()
    business_field_codes = {}
    skipped_codes = set()
    verification_codes = set()
    helpers = {key:0 for key in ('m_note_updates','m_note_clears','google_mirror_updates',
        'google_mirror_clears','verification_event_changes','termination_changes','current_supplier_name_changes',
        'manager_changes','manager_identity_changes','manager_representation_enrichments',
        'manager_reestablishments','newly_established_managers','technical_manager_restorations','available_write_actions')}
    mirrors = set(policy.INDEPENDENT_GOOGLE_MIRROR_FIELDS)
    manager_counters = {'real_identity_change':('manager_changes','manager_identity_changes'),
        'representation_enrichment':('manager_representation_enrichments',),
        'manager_reestablished':('manager_reestablishments',),'missing_current_manager':('newly_established_managers',)}
    for plan in preview['items']:
        code = str(plan.get('supplier_code') or '')
        if code:
            supplier_codes.add(code)
            (matched_codes if plan.get('matched') else unmatched_codes).add(code)
        if not code or 'google_edr_status_required' in plan.get('conflicts', []) or 'duplicate_supplier_code' in plan.get('conflicts', []):
            if code: invalid_codes.add(code)
        if code and plan.get('conflicts'):
            conflict_codes.add(code)
        view, incoming = plan['current_table_values'], plan['incoming']
        candidates = set(plan['changed_fields'])
        # A source row may be blocked before a proposed change is admitted by a gate.
        decisions = []
        write_fields = set()
        plan['manager_restoration_allowed'] = False
        row_blocked = bool(plan.get('blocking_conflicts', plan['conflicts']))
        independent_mirrors = bool(not preview['sandbox_mode'] and plan.get('independent_mirror_only'))
        row_skipped = plan['row_state'] == 'skipped' or not plan['apply_allowed']
        manager = plan['current_manager_evidence']
        manual = str(manager.get('source') or '').startswith('Підтверджено УО')
        manual_wins = False
        if manual:
            manual_at = policy.verification_instant(manager.get('updated_at'))
            incoming_at = policy.verification_instant(incoming.get('edr_checked_at'))
            manual_wins = bool(manual_at['kind']=='datetime' and
                incoming_at['kind']=='datetime' and manual_at['value'] >= incoming_at['value'])
        for field in FIELDS:
            current = view.get(field, '')
            if field == 'edr_status' and plan.get('factual_status_changed') and plan.get('datetime_gate', {}).get('accepted'):
                current = plan.get('current_profile', {}).get('edr_status', '') or ''
            google = incoming.get('edr_status_source', '') if field == 'edr_status' else incoming.get(field, '')
            if field in {'full_name', 'short_name'}:
                name_decision = plan.get('name_field_decisions', {}).get(field)
                if not name_decision:
                    continue
                different = not policy._same(field, current, google)
                restoration = False
                if name_decision['verdict'] == 'blocked':
                    verdict = 'blocked'
                elif row_blocked and not (independent_mirrors and field in mirrors):
                    verdict = 'blocked'
                elif row_skipped or field not in candidates:
                    verdict = 'skipped'
                else:
                    verdict = 'available'
                if verdict == 'available':
                    write_fields.add(field)
                decisions.append({'field': field, 'current': current, 'google': google,
                    'planned': google if verdict == 'available' else current,
                    'verdict': verdict, 'is_difference': different,
                    'reason': name_decision.get('reason') or ('approved_field_plan' if verdict == 'available' else '')})
                continue
            # Empty names/managers are not destructive source proposals.
            different = current != google and not policy._same(field, current, google)
            restoration = (field=='manager_name' and not different and field in candidates and
                plan['manager_change_kind'] in {'manager_reestablished','missing_current_manager'})
            if not different and not restoration:
                continue
            verdict = ('blocked' if row_blocked and not (independent_mirrors and field in mirrors) else 'skipped' if row_skipped or field not in candidates
                       or (field=='manager_name' and manual_wins)
                       else 'available')
            if verdict == 'available' and not restoration:
                write_fields.add(field)
            if restoration and verdict=='available':plan['manager_restoration_allowed']=True
            decisions.append({'field': field, 'current': current, 'google': google,
                              'planned': google if verdict == 'available' else current,
                              'verdict': verdict,
                              'is_difference':different,
                              'reason': 'newer_manual_value_preserved' if field=='manager_name' and manual_wins else ''})
        pair_changed = bool(plan['verification_event_change'])
        pair_different = (bool(view.get('edr_checked_at') or incoming['edr_checked_at']) and
            plan['datetime_gate']['reason'] != 'equal') or not policy._same(
                'manager_name',view.get('edr_officer',''),incoming['edr_officer'])
        if pair_changed or pair_different:
            verdict = 'blocked' if row_blocked else 'skipped' if row_skipped or not pair_changed else 'available'
            if verdict == 'available':
                write_fields.update(('edr_checked_at', 'edr_officer'))
            current_pair = {'date':view.get('edr_checked_at',''),'officer':view.get('edr_officer',''),
                'precision':plan['current_verification_precision']}
            google_pair = {'date':incoming['edr_checked_at'],'officer':incoming['edr_officer'],
                'precision':policy.decision_datetime_precision(incoming['edr_checked_at'])}
            decisions.append({'field': 'verification_pair',
                'current':current_pair,'google':google_pair,
                'planned':google_pair if verdict=='available' else current_pair,
                'verdict': verdict,'reason':plan['datetime_gate']['reason'] if not pair_changed else ''})
        plan['field_decisions'] = decisions
        plan['write_fields'] = sorted(write_fields)
        plan['changed_fields'] = sorted(write_fields - {'edr_checked_at', 'edr_officer'})
        raw = plan['current_profile']
        profile_delta = any(str(raw.get(f) or '') != str(incoming.get(f) or '') for f in write_fields)
        business_fields = {decision['field'] for decision in decisions
                           if decision['verdict'] == 'available' and decision['field'] != 'verification_pair'}
        has_business = bool(business_fields)
        safe_name_conflict = bool(plan.get('field_conflicts'))
        has_independent_available = any(decision['verdict'] == 'available' and
            decision['field'] not in plan.get('field_conflicts', {}) for decision in decisions)
        ready = bool((not row_blocked or independent_mirrors) and not row_skipped and plan['apply_allowed']
                     and (not safe_name_conflict or has_independent_available))
        plan['ready_to_apply'] = ready
        first_google = bool(ready and not plan['existing_profile'])
        if ready:
            if code:
                ready_supplier_codes.add(code)
            if first_google:
                ready_buckets['first_google'].add(code)
            elif has_business:
                ready_buckets['business_changes'].add(code)
            elif pair_changed:
                ready_buckets['verification_only'].add(code)
            else:
                ready_buckets['no_business_changes'].add(code)
            if code and (has_business or pair_changed or first_google):
                ready_changed_codes.add(code)
            elif code:
                ready_unchanged_codes.add(code)
            if code and (has_business or first_google):
                ready_business_codes.add(code)
                if plan['existing_profile'] and has_business:
                    ready_existing_business_codes.add(code)
            if has_business and pair_changed:
                ready_buckets['business_and_verification'].add(code)
        for field in business_fields:
            business_field_codes.setdefault(field, set()).add(code)
        if code and plan.get('manager_change_kind') == 'real_identity_change' and 'manager_name' in write_fields:
            manager_identity_codes.add(code)
        if code and plan.get('manager_change_kind') == 'representation_enrichment' and (
                'manager_name' in write_fields or plan.get('manager_restoration_allowed')):
            manager_enrichment_codes.add(code)
        if code and plan.get('manager_change_kind') == 'missing_current_manager' and (
                'manager_name' in write_fields or plan.get('manager_restoration_allowed')):
            manager_first_set_codes.add(code)
        if code and 'full_name' in write_fields and plan['current_supplier_name'] != plan['planned_supplier_name']:
            current_supplier_name_codes.add(code)
        if code:
            for decision in decisions:
                if decision.get('field') == 'edr_status' and decision.get('verdict') == 'available' and not str(decision.get('current') or '').strip():
                    first_edr_status_codes.add(code)
                elif decision.get('field') == 'full_name' and decision.get('verdict') == 'available' and not str(decision.get('current') or '').strip():
                    first_full_name_codes.add(code)
                elif decision.get('field') == 'short_name' and decision.get('verdict') == 'available' and not str(decision.get('current') or '').strip():
                    first_short_name_codes.add(code)
        if code and (row_skipped or not plan['apply_allowed']) and not row_blocked:
            skipped_codes.add(code)
        if pair_changed and ready:
            verification_codes.add(code)
        plan['preview_bucket'] = ('conflict' if row_blocked or safe_name_conflict else 'skipped' if row_skipped or not plan['apply_allowed']
                                  else 'first_google' if first_google else 'business_changes' if has_business
                                  else 'verification_only' if pair_changed else 'no_business_changes')
        plan['business_change_expected'] = bool(has_business or pair_changed or first_google)
        if (not row_blocked or independent_mirrors) and not row_skipped:
            if plan['business_change_expected']:
                ready_changes += 1;business_codes.add(plan['supplier_code'])
            else:
                ready_noop += 1
            helpers['verification_event_changes'] += int(pair_changed)
            helpers['termination_changes'] += int(bool(write_fields & (mirrors-{'edr_notes'})))
            helpers['current_supplier_name_changes'] += int('full_name' in write_fields and
                plan['current_supplier_name'] != plan['planned_supplier_name'])
            if 'manager_name' in write_fields or plan['manager_restoration_allowed']:
                for key in manager_counters.get(plan['manager_change_kind'],()):helpers[key] += 1
        for decision in decisions:
            if decision['verdict']=='available':helpers['available_write_actions'] += 1
            if decision.get('is_difference') is False:
                if decision['verdict']=='available':helpers['technical_manager_restorations'] += 1
                continue
            detected += 1;field_counts[decision['field']]['detected'] += 1
            field_counts[decision['field']][decision['verdict']] += 1
            if decision['verdict'] == 'available':
                available += 1
                if code:
                    available_field_codes[decision['field']].add(code)
                suffix='updates' if str(decision['google'] or '').strip() else 'clears'
                if decision['field'] in mirrors:helpers['google_mirror_'+suffix] += 1
                if decision['field']=='edr_notes':helpers['m_note_'+suffix] += 1
            elif decision['verdict'] == 'blocked': blocked += 1
            else: skipped += 1
    summary = preview['summary']
    summary.update(detected_differences=detected, available_changes=available,
        blocked_changes=blocked, skipped_changes=skipped,
        ready_to_apply=ready_changes + ready_noop, ready_with_changes=ready_changes,
        ready_unchanged=ready_noop, changed_suppliers=len(business_codes),
        no_op_suppliers=ready_noop, technical_receipts=ready_changes + ready_noop,
        field_counts=field_counts)
    ready_bucket_total = sum(len(ready_buckets[key]) for key in (
        'first_google', 'business_changes', 'verification_only', 'no_business_changes'))
    business_field_counts = {field:len(codes) for field,codes in business_field_codes.items()}
    summary.update(
        unique_suppliers=len(supplier_codes), matched_suppliers=len(matched_codes),
        unmatched_suppliers=len(unmatched_codes), invalid_suppliers=len(invalid_codes),
        first_google_suppliers=len(ready_buckets['first_google']),
        business_change_suppliers=len(ready_buckets['business_changes']) + len(ready_buckets['first_google']),
        existing_business_change_suppliers=len(ready_buckets['business_changes']),
        verification_only_suppliers=len(ready_buckets['verification_only']),
        no_business_change_suppliers=len(ready_buckets['no_business_changes']),
        business_and_verification_suppliers=len(ready_buckets['business_and_verification']),
        ready_unique_suppliers=len(ready_supplier_codes),
        planned_business_field_changes=sum(len(codes) for codes in business_field_codes.values()),
        non_syncable_suppliers=len(skipped_codes),
        verification_pair_updates=len(verification_codes),
        technical_receipt_suppliers=len(ready_supplier_codes),
        conflicts_unique_suppliers=len(conflict_codes),
        business_field_counts=business_field_counts,
        initially_received_name_suppliers=sum(1 for item in preview['items']
            if item.get('preview_bucket') == 'first_google' and 'full_name' in item.get('changed_fields', [])),
        initially_received_short_name_suppliers=sum(1 for item in preview['items']
            if item.get('preview_bucket') == 'first_google' and 'short_name' in item.get('changed_fields', [])),
        manager_identity_change_suppliers=len(manager_identity_codes),
        manager_enrichment_suppliers=len(manager_enrichment_codes),
        manager_first_set_suppliers=len(manager_first_set_codes),
        edr_status_change_suppliers=len(available_field_codes['edr_status']),
        full_name_change_suppliers=len(available_field_codes['full_name']),
        short_name_change_suppliers=len(available_field_codes['short_name']),
        current_supplier_name_change_suppliers=len(current_supplier_name_codes),
        other_business_field_changes=sum(count for field, count in business_field_counts.items()
                                         if field not in {'edr_status','full_name','short_name','manager_name'}),
        edr_status_first_obtained_suppliers=len(first_edr_status_codes),
        full_name_first_obtained_suppliers=len(first_full_name_codes),
        short_name_first_obtained_suppliers=len(first_short_name_codes),
    )
    # These are unique supplier counts, independent of the number of changed cells.
    summary['ready_to_apply'] = len(ready_supplier_codes)
    summary['ready_with_changes'] = len(ready_changed_codes)
    summary['ready_unchanged'] = len(ready_unchanged_codes)
    summary['changed_suppliers'] = len(ready_changed_codes)
    summary['no_op_suppliers'] = len(ready_unchanged_codes)
    summary['business_change_suppliers'] = len(ready_business_codes)
    summary['existing_business_change_suppliers'] = len(ready_existing_business_codes)
    # Legacy displayed helper counters now describe executable changes only.
    for field in ('edr_status','full_name','short_name'):
        summary[field + '_changes'] = field_counts[field]['available']
    summary.update(helpers)
    return preview


def details(preview):
    categories = {'edr_status':'edr_status', 'verification_pair':'verification',
                  'manager_name':'names_manager','full_name':'names_manager','short_name':'names_manager'}
    rows=[]
    for plan in preview['items']:
        base={'supplier_code':plan['supplier_code'],'supplier_name':plan['current_supplier_name']
              or plan['incoming']['full_name'],'source_sheet':plan['source_sheet'],
              'source_row':plan['source_row'],'row_state':plan['row_state']}
        for d in plan['field_decisions']:
            action = ('restore_current_manager' if d.get('is_difference') is False else 'clear' if not str(d['google'] or '').strip() else
                      'accept_google_pair' if d['field']=='verification_pair' else 'update')
            reason = d.get('reason')
            if d['verdict'] == 'blocked' and not reason:
                reason = plan['conflicts']
            elif d['verdict'] == 'skipped' and not reason:
                reason = plan['skip_reasons']
            rows.append({**base,'field':d['field'],'category':categories.get(d['field'],'gjkm'),
                'current_pqm_value':d['current'],'google_value':d['google'],
                'planned_pqm_value':d['planned'],'action':action if d['verdict']=='available' else d['verdict'],
                'reason':reason or ('approved_field_plan' if d['verdict']=='available' else '')})
        if plan['conflicts']:
            rows.append({**base,'field':'conflict','category':'conflicts','current_pqm_value':'',
                'google_value':'','planned_pqm_value':'','action':'blocked','reason':plan['conflicts']})
        elif plan['row_state']=='skipped':
            rows.append({**base,'field':'row_status','category':'skipped','current_pqm_value':'',
                'google_value':'','planned_pqm_value':'','action':'skip','reason':plan['skip_reasons']})
    return rows
