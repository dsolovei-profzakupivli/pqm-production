"""Sandbox-only presentation and bounded immutable export snapshots. No DB/network/policy."""
import copy
from io import BytesIO
import edr_json_stream
import hashlib
import json
import secrets
import threading
import time

TIME_PRECISION_LABEL = ('Перевірки мають однакову календарну дату, але різну точність часу; '
                        'автоматично визначити пріоритет неможливо')
REASONS = {
    'same_day_precision_mismatch': TIME_PRECISION_LABEL,
    'same_day_verification_precision_conflict': TIME_PRECISION_LABEL,
    'actual_database_value': 'Підтверджене значення після Apply',
}
TECHNICAL = {'conflict', 'row_status', 'synced_at'}
VERIFICATION = {'verification_pair', 'edr_checked_at', 'edr_officer'}
AVAILABLE = {'update', 'clear', 'restore_current_manager', 'accept_google_pair', 'applied'}
FIELD_METRICS = {
    'full_name': 'full_name_change_suppliers', 'short_name': 'short_name_change_suppliers',
    'edr_status': 'edr_status_change_suppliers', 'manager_name': 'manager_name_change_suppliers',
}
FACET_FIELDS = {**FIELD_METRICS, 'verification_pair':'verification_pair_updates',
                'termination_decision_details':'termination_details_changes',
                'termination_record_date':'termination_date_changes',
                'termination_record_number':'termination_number_changes', 'edr_notes':'edr_note_changes'}


def field_changes(card):
    return [d for d in card.get('changes', []) if d.get('field') not in TECHNICAL]


def decorate(cards, *, actual=False, owned=False):
    """Copy only presentation. Never alter decisions, write_fields or database results."""
    result = cards if owned else copy.deepcopy(cards)
    for card in result:
        details = field_changes(card)
        card['changes'] = details
        available = [d for d in details if d.get('action') in ({'applied'} if actual else AVAILABLE)]
        blocked = [d for d in details if d.get('action') == 'blocked']
        skipped = [d for d in details if d.get('action') in {'skipped', 'skip'}]
        # A date/officer pair is two physical columns, one UI decision.
        def fields(rows):
            return {f for d in rows for f in
                    (('edr_checked_at', 'edr_officer') if d.get('field') == 'verification_pair'
                     else (d.get('field'),))}
        card['review_counts'] = {'available': len(fields(available)),
                                 'blocked': len(fields(blocked)), 'skipped': len(fields(skipped))}
        if available:
            card['result_label'] = ('Частково оновлено' if actual else 'Буде частково оновлено') if (
                blocked or card.get('conflicts')) else ('Оновлено' if actual else 'Буде оновлено')
            if actual and card.get('actual_result') == 'inserted' and not (blocked or card.get('conflicts')):
                card['result_label'] = 'Додано · Вперше отримано дані GOOGLE → PQM'
        elif card.get('conflicts'):
            card['result_label'] = 'Пропущено через конфлікт' if actual else 'Буде пропущено через конфлікт'
        elif card.get('bucket') in {'skipped', 'conflict_skipped'}:
            card['result_label'] = 'Не підлягає синхронізації'
        else:
            card['result_label'] = 'Без змін'
        if actual:
            # Only evidence emitted after Apply is used; blocked values remain unchanged.
            if available:
                business = any(d.get('field') not in VERIFICATION for d in available)
                first = card.get('actual_result') == 'inserted'
                card['actual_bucket'] = 'first_google' if first else 'business_changes' if business else 'verification_only'
                card['actual_result'] = 'partial_updated' if card.get('conflicts') else 'inserted' if first else 'updated'
                card['bucket'] = card['actual_result']
            card['business_changed'] = any(d.get('field') not in VERIFICATION for d in available)
            card['verification_changed'] = any(d.get('field') in VERIFICATION for d in available)
        keys = set()
        if card.get('matched'): keys.add('matched_suppliers')
        else: keys.add('unmatched_suppliers')
        if card.get('invalid'): keys.add('invalid_suppliers')
        if card.get('ready_to_apply'): keys.update(('ready_to_apply', 'technical_receipt_suppliers'))
        if card.get('conflicts'): keys.add('conflicts_unique_suppliers')
        bucket = card.get('actual_bucket') if actual else card.get('bucket')
        business = any(d.get('field') not in VERIFICATION for d in available)
        pair = any(d.get('field') in VERIFICATION for d in available)
        if bucket == 'first_google' or not actual and card.get('ready_to_apply') and not card.get('existing_profile'):
            keys.add('first_google_suppliers')
        if business:
            keys.update(('business_change_suppliers', 'planned_business_field_changes'))
            if card.get('existing_profile') or actual and bucket != 'first_google':
                keys.add('existing_business_change_suppliers')
        if pair: keys.add('verification_pair_updates')
        if pair and business: keys.add('business_and_verification_suppliers')
        if pair and not business: keys.add('verification_only_suppliers')
        if not available and not card.get('conflicts') and bucket not in {'skipped', 'conflict_skipped'}:
            keys.add('no_business_change_suppliers')
        if bucket == 'skipped': keys.add('non_syncable_suppliers')
        if any(d.get('action') == 'clear' for d in available): keys.add('clears')
        for field, metric in FACET_FIELDS.items():
            subset = [d for d in details if d.get('field') == field]
            for verdict in ('all', 'available', 'blocked', 'skipped'):
                chosen = subset if verdict == 'all' else [d for d in subset if (
                    d in available if verdict == 'available' else d in blocked if verdict == 'blocked' else d in skipped)]
                if chosen: keys.add(field + '__' + verdict)
            if any(d.get('field') == field for d in available):
                keys.add(metric)
                if field in {'full_name', 'short_name', 'edr_status'} and any(not str(d.get('current_pqm_value') or '').strip()
                                                  for d in available if d.get('field') == field):
                    keys.add(field + '_first_obtained_suppliers')
        manager_kind = card.get('manager_change_kind')
        if any(d.get('field') == 'manager_name' for d in available):
            mapped = {'real_identity_change':'manager_identity_change_suppliers',
                      'representation_enrichment':'manager_enrichment_suppliers',
                      'missing_current_manager':'manager_first_set_suppliers'}.get(manager_kind)
            if mapped: keys.add(mapped)
        if any(d.get('field') == 'full_name' for d in available) and card.get('current_name') != card.get('incoming_name'):
            keys.add('current_supplier_name_change_suppliers')
        if any(d.get('field') not in {*FIELD_METRICS, 'current_supplier_name', *VERIFICATION} for d in available):
            keys.add('other_business_field_changes')
        card['review_keys'] = sorted(keys)
        card['review_search'] = ' '.join(str(card.get(k) or '') for k in (
            'supplier_code','supplier_name','current_name','incoming_name',
            'current_short_name','incoming_short_name','current_manager','incoming_manager')).lower()
    return result


def metrics(cards, original):
    result = dict(original)
    known = {'ready_to_apply', 'technical_receipt_suppliers', 'matched_suppliers', 'unmatched_suppliers',
             'invalid_suppliers', 'conflicts_unique_suppliers', 'first_google_suppliers',
             'business_change_suppliers', 'existing_business_change_suppliers', 'verification_pair_updates',
             'business_and_verification_suppliers', 'verification_only_suppliers', 'no_business_change_suppliers',
             'non_syncable_suppliers', 'manager_identity_change_suppliers', 'manager_enrichment_suppliers',
             'manager_first_set_suppliers', 'current_supplier_name_change_suppliers', *FIELD_METRICS.values()}
    known.update(field + '_first_obtained_suppliers' for field in ('full_name', 'short_name', 'edr_status'))
    for key in known:
        result[key] = sum(key in c['review_keys'] for c in cards)
    # These KPIs count unique supplier/field pairs, not cards or technical markers.
    for key, exclude in [('planned_business_field_changes', VERIFICATION),
                         ('other_business_field_changes', {*VERIFICATION, *FIELD_METRICS, 'current_supplier_name'})]:
        result[key] = len({(c['supplier_code'], d['field']) for c in cards for d in field_changes(c)
                          if d.get('action') in AVAILABLE and d['field'] not in exclude})
    result['unique_suppliers'] = len(cards)
    return result


def select(cards, category='all', search=''):
    query = str(search).strip().lower()
    result = []
    for card in cards:
        if category not in {'all', 'unique_suppliers', 'total_rows'} and category not in card['review_keys']:
            continue
        values = [card.get(k, '') for k in ('supplier_code', 'supplier_name', 'current_name', 'incoming_name',
                  'current_short_name', 'incoming_short_name', 'current_manager', 'incoming_manager')]
        if query and query not in card.get('review_search', ' '.join(map(str, values)).lower()):
            continue
        result.append(card)
    return result


class SnapshotUnavailable(ValueError):
    pass


class Snapshots:
    """Absolute expiry, byte/count bounds, opaque tokens and user+session ownership.

    JSON bytes are immutable; exports decode isolated copies. Capacity eviction may
    invalidate an old token, never substitutes another Preview. Process restarts
    invalidate all tokens. No database/schema changes or disk persistence.
    """
    def __init__(self, ttl=1800, max_bytes=128*1024*1024, max_items=8, clock=time.monotonic):
        self.ttl, self.max_bytes, self.max_items, self.clock = ttl, max_bytes, max_items, clock
        self._lock = threading.Lock()
        self._items = {}

    def put(self, cards, owner, kind='preview'):
        buffer = BytesIO()
        for part in edr_json_stream.encode(cards, ensure_ascii=False, separators=(',', ':')):
            if buffer.tell() + len(part) > self.max_bytes:
                raise SnapshotUnavailable('Знімок перевищує доступний обсяг експорту')
            buffer.write(part)
        raw = buffer.getvalue()
        buffer.close()
        now = self.clock()
        with self._lock:
            self._items = {k:v for k,v in self._items.items() if v[0] > now}
            while self._items and (len(self._items) >= self.max_items or
                                   sum(len(v[3]) for v in self._items.values()) + len(raw) > self.max_bytes):
                self._items.pop(next(iter(self._items)))
            token = secrets.token_urlsafe(32)
            self._items[token] = (now+self.ttl, owner, kind, raw)
        return token

    def _raw(self, token, owner, kind):
        with self._lock:
            now = self.clock()
            self._items = {key: value for key, value in self._items.items() if value[0] > now}
            value = self._items.get(token)
            if not value or value[0] <= self.clock() or value[1] != owner or value[2] != kind:
                raise SnapshotUnavailable('Знімок фактичного результату Apply недоступний: строк дії завершився, знімок міг бути витіснений або сеанс змінився. Повторно Apply для експорту не запускайте; збережіть відкритий звіт і зверніться до адміністратора.' if kind == 'actual' else 'Знімок Preview недоступний: строк дії завершився, знімок міг бути витіснений або сеанс змінився. Перевірте сеанс адміністратора; за потреби сформуйте новий Preview вручну та звірте його перед подальшими діями. Автоматичне оновлення не виконується.')
            raw = value[3]
        return raw

    def get(self, token, owner, kind):
        return json.loads(self._raw(token, owner, kind))

    def for_export(self, token, owner, mode):
        if mode not in {'conflicts', 'actual'}:
            raise ValueError('Невідомий режим XLSX')
        raw = self._raw(token, owner, 'actual' if mode == 'actual' else 'preview')
        return [card for card in edr_json_stream.array_objects(raw)
                if export_includes(card, mode)]


def export_includes(card, mode):
    if mode == 'conflicts':
        return bool(card.get('conflicts'))
    if mode == 'actual':
        return any(change.get('action') == 'applied' and 'actual_value' in change
                   and 'current_pqm_value' in change
                   and change.get('field') in {'manager_name', 'edr_status', 'full_name', 'short_name',
                       'edr_checked_at', 'edr_officer', 'verification_pair', 'current_supplier_name',
                       'termination_decision_details', 'termination_record_date',
                       'termination_record_number', 'edr_notes'}
                   and str(change.get('current_pqm_value') or '') != str(change.get('actual_value') or '')
                   for change in card.get('changes', []))
    return False


SNAPSHOTS = Snapshots()
SESSION_SECRET = secrets.token_bytes(32)
