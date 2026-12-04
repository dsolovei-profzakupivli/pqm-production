"""Shared read-only projections for protocol and review officer assignments."""

from __future__ import annotations


UNDEFINED_OFFICER = "Не визначено"


def _literal(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def protocol_officer_sql(*, submission_alias: str = "s", qualification_alias: str = "q",
                         application_alias: str = "af",
                         undefined: str = UNDEFINED_OFFICER) -> str:
    """Return the agreed effective protocol officer without changing stored data.

    The service directory is authoritative for the current framework default.
    A stored application value always wins. Only pending applications may use
    the current framework default when the stored value is empty.
    """
    fallback = _literal(undefined)
    status = f"COALESCE({qualification_alias}.status,'pending')"
    stored = f"NULLIF(TRIM({application_alias}.protocol_officer),'')"
    assigned = (
        "(SELECT NULLIF(TRIM(fsd.responsible_officer),'') "
        "FROM framework_service_directory fsd "
        f"WHERE fsd.framework_id={submission_alias}.framework_id "
        "ORDER BY CASE WHEN fsd.source='PQM' THEN 0 ELSE 1 END, "
        "fsd.synced_at DESC, fsd.pretty_id LIMIT 1)"
    )
    return (
        f"CASE WHEN {status}='pending' THEN COALESCE({stored},{assigned},{fallback}) "
        f"WHEN {status} IN ('active','unsuccessful') THEN COALESCE({stored},{fallback}) "
        f"ELSE {fallback} END"
    )


def review_officer_sql(*, application_alias: str = "af",
                       undefined: str = UNDEFINED_OFFICER) -> str:
    """Return the independent review/audit officer, never protocol assignment."""
    return f"COALESCE(NULLIF(TRIM({application_alias}.review_officer),''),{_literal(undefined)})"


PROTOCOL_OFFICER_SQL = protocol_officer_sql()
REVIEW_OFFICER_SQL = review_officer_sql()


def _protocol_card_name(value: str) -> str:
    return " ".join(value.split()).casefold()


def protocol_card_keys(con):
    """Resolve text assignments against the full roster, including former officers."""
    roster = {}
    for officer_id, name in con.execute("SELECT id, full_name FROM authorized_officers"):
        roster.setdefault(_protocol_card_name(name), []).append((officer_id, name.strip()))

    def key(value, *, legacy_label=False):
        raw = (value or UNDEFINED_OFFICER).strip() or UNDEFINED_OFFICER
        name = _protocol_card_name(raw)
        if name == _protocol_card_name(UNDEFINED_OFFICER):
            return "unassigned"
        candidates = roster.get(name, [])
        if not candidates:
            return f"name:{name}"
        if len(candidates) == 1:
            return f"id:{candidates[0][0]}"
        if legacy_label:
            # A rendered label cannot identify which roster entry the card refers to.
            return None
        exact = [officer_id for officer_id, stored in candidates if stored == raw]
        return f"id:{exact[0]}" if len(exact) == 1 else f"ambiguous:{raw}"

    return key


def register_protocol_card_scope(con, params):
    if not (params.get("protocol_card_officer_key", [""])[0]
            or params.get("protocol_card_officer", [""])[0].strip()):
        return
    key = protocol_card_keys(con)
    con.create_function("PROTOCOL_CARD_KEY", 1, key, deterministic=True)
    con.create_function("PROTOCOL_CARD_LABEL_KEY", 1,
                        lambda label: key(label, legacy_label=True), deterministic=True)
