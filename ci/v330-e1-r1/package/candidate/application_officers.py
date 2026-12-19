"""Shared read-only projections for protocol and review officer assignments."""

from __future__ import annotations
import unicodedata


UNDEFINED_OFFICER = "Не визначено"


def _literal(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _name_sql(value: str) -> str:
    return f"NULLIF(TRIM({value},char(9,10,11,12,13,32,160,8239)),'')"


STORED_PROTOCOL_OFFICER_SQL = _name_sql("af.protocol_officer")
PROTOCOL_STATUS_SQL = "COALESCE(q.status,'pending')"
FRAMEWORK_RESPONSIBLE_OFFICER_SQL = (
    f"(SELECT {_name_sql('fsd.responsible_officer')} "
    "FROM framework_service_directory fsd WHERE fsd.framework_id=s.framework_id "
    "ORDER BY CASE WHEN fsd.source='PQM' THEN 0 ELSE 1 END, "
    "fsd.synced_at DESC, fsd.pretty_id LIMIT 1)"
)
PROTOCOL_OFFICER_SOURCE_SQL = (
    f"CASE WHEN {STORED_PROTOCOL_OFFICER_SQL} IS NOT NULL THEN "
    f"CASE WHEN {PROTOCOL_STATUS_SQL}='pending' THEN 'stored' ELSE 'fixed' END "
    f"WHEN {PROTOCOL_STATUS_SQL}='pending' AND {FRAMEWORK_RESPONSIBLE_OFFICER_SQL} IS NOT NULL THEN 'framework' "
    "ELSE 'undefined' END"
)


def protocol_officer_sql() -> str:
    """Project the current owner without persisting the framework default."""
    return (
        f"COALESCE({STORED_PROTOCOL_OFFICER_SQL},"
        f"CASE WHEN {PROTOCOL_STATUS_SQL}='pending' THEN {FRAMEWORK_RESPONSIBLE_OFFICER_SQL} END,"
        f"{_literal(UNDEFINED_OFFICER)})"
    )


def review_officer_sql(*, application_alias: str = "af",
                       undefined: str = UNDEFINED_OFFICER) -> str:
    """Return the independent review/audit officer, never protocol assignment."""
    return f"COALESCE({_name_sql(f'{application_alias}.review_officer')},{_literal(undefined)})"


PROTOCOL_OFFICER_SQL = protocol_officer_sql()
REVIEW_OFFICER_SQL = review_officer_sql()


def normalized_officer_name(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value or "").split()).casefold()

def officer_label(value: str) -> str:
    parts = (value or "").split()
    if normalized_officer_name(value) in {"", "не визначено", "не призначено", "__unassigned__"}:
        return UNDEFINED_OFFICER
    return " ".join([*(part.lower().capitalize() for part in parts[:-1]), parts[-1].upper()])


def protocol_card_keys(con, *, label=False):
    """Resolve text assignments against the full roster, including former officers."""
    roster = {}
    names = {}
    for officer_id, name in con.execute("SELECT id, full_name FROM authorized_officers"):
        names[f"id:{officer_id}"] = name
        roster.setdefault(normalized_officer_name(name), []).append((officer_id, name.strip()))

    def key(value, *, legacy_label=False):
        raw = (value or UNDEFINED_OFFICER).strip() or UNDEFINED_OFFICER
        name = normalized_officer_name(raw)
        if name in {"не визначено", "не призначено", "__unassigned__"}:
            return "unassigned"
        candidates = roster.get(name, [])
        if not candidates:
            return f"name:{name}"
        if len(candidates) == 1:
            return f"id:{candidates[0][0]}"
        if legacy_label:
            return None
        exact = [officer_id for officer_id, stored in candidates if stored == raw]
        return f"id:{exact[0]}" if len(exact) == 1 else f"ambiguous:{raw}"

    if label:
        return lambda value: officer_label(names.get(key(value), value))
    return key


PROTOCOL_OFFICER_KEY_SQL = f"PROTOCOL_CARD_KEY({PROTOCOL_OFFICER_SQL})"
PROTOCOL_FILTER_PARAMETERS = ("protocol_card_officer_key", "protocol_card_officer", "protocol_officer", "officer", "queue_officer")


def protocol_filter(params):
    """Prefer the exact key; older URLs resolve by the same roster identity."""
    for name in PROTOCOL_FILTER_PARAMETERS:
        value = str(params.get(name, [""])[0] or "").strip()
        if value:
            if name == "protocol_card_officer_key":
                return f"{PROTOCOL_OFFICER_KEY_SQL}=?", [value]
            return f"{PROTOCOL_OFFICER_KEY_SQL}=PROTOCOL_CARD_LABEL_KEY(?)", [value]
    return "", []


def register_protocol_card_scope(con, params):
    if any(params.get(name, [""])[0] for name in PROTOCOL_FILTER_PARAMETERS):
        register_protocol_identity(con)


def register_protocol_identity(con):
    key = protocol_card_keys(con)
    con.create_function("PROTOCOL_CARD_KEY", 1, key, deterministic=True)
    con.create_function("PROTOCOL_CARD_LABEL_KEY", 1,
                        lambda label: key(label, legacy_label=True), deterministic=True)


def effective_officer(con, submission_id):
    row = con.execute(f"""SELECT {PROTOCOL_OFFICER_SQL} FROM submissions s
      LEFT JOIN qualifications q ON q.id=s.qualification_id
      LEFT JOIN application_fields af ON af.submission_id=s.id WHERE s.id=?""", (submission_id,)).fetchone()
    return row[0] if row else UNDEFINED_OFFICER


def assigned_officer(con, framework_id: str) -> str:
    """Read the current assigned officer from the authoritative service directory."""
    row = con.execute(
        """SELECT NULLIF(TRIM(responsible_officer),'') FROM framework_service_directory
           WHERE framework_id=? ORDER BY CASE WHEN source='PQM' THEN 0 ELSE 1 END,
             synced_at DESC,pretty_id LIMIT 1""",
        (framework_id,),
    ).fetchone()
    return str(row[0] or "") if row else ""


def assign_default_protocol_officer(con, submission_id: str, framework_id: str,
                                    changed_at: str, changed_by: str = "PQM default from framework") -> bool:
    """Fill a blank application field once; any stored/manual value is immutable here."""
    value = assigned_officer(con, framework_id)
    if not value:
        return False
    cursor = con.execute(
        """UPDATE application_fields SET protocol_officer=?,updated_at=?,updated_by=?
           WHERE submission_id=? AND TRIM(COALESCE(protocol_officer,''))=''""",
        (value, changed_at, changed_by, submission_id),
    )
    return bool(cursor.rowcount)
