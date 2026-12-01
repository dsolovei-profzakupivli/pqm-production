"""Resolve the effective qualification belonging to one submission.

The submissions.qualification_id column is a denormalized pointer and can lag
the qualification records linked by submission_id. Resolve by the native
submission relation first, rank those records with the established status and
decision-date order, and use an unambiguous legacy pointer only when no native
submission relation exists for that row.
"""


def _columns(con, table):
    if con is None:
        return None
    try:
        return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
    except Exception:
        return set()


def table_exists(con, table):
    if con is None:
        return False
    try:
        return bool(con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone())
    except Exception:
        return False


def qualification_id_expression(submission_alias="s", qualification_alias="q", *, con=None):
    """Return a correlated, fail-closed effective qualification ID expression."""
    s = submission_alias
    q = qualification_alias
    if con is not None and not table_exists(con, "qualifications"):
        return "NULL"
    sc = _columns(con, "submissions")
    qc = _columns(con, "qualifications")
    has = lambda columns, name, default=True: default if columns is None else name in columns
    if not has(qc, "id"):
        return "NULL"
    native_link = has(qc, "submission_id")
    pointer_link = has(sc, "qualification_id") and has(qc, "id")
    if native_link:
        relation = f"qx.submission_id={s}.id"
        if pointer_link:
            relation += f" OR (NOT EXISTS (SELECT 1 FROM qualifications native_q WHERE native_q.submission_id={s}.id) AND COALESCE(qx.submission_id,'')='' AND COALESCE({s}.qualification_id,'')=qx.id AND NOT EXISTS (SELECT 1 FROM submissions other_s WHERE other_s.id<>{s}.id AND other_s.qualification_id=qx.id))"
    elif pointer_link:
        relation = f"qx.id={s}.qualification_id AND NOT EXISTS (SELECT 1 FROM submissions other_s WHERE other_s.id<>{s}.id AND other_s.qualification_id=qx.id)"
    else:
        return "NULL"
    framework_guard = (f" AND (COALESCE(qx.framework_id,'')='' OR COALESCE({s}.framework_id,'')='' OR qx.framework_id={s}.framework_id)"
                       if has(qc, "framework_id") and has(sc, "framework_id") else "")
    has_decision_date = has(qc, "decision_date")
    has_synced_at = has(qc, "synced_at")
    outcome_order = ("COALESCE(NULLIF(qx.decision_date,''),qx.synced_at,'')"
                     if has_decision_date and has_synced_at else
                     "COALESCE(NULLIF(qx.decision_date,''),'')" if has_decision_date else
                     "COALESCE(qx.synced_at,'')" if has_synced_at else "''")
    return f"""(
      SELECT qx.id FROM qualifications qx
      WHERE ({relation}){framework_guard}
      ORDER BY CASE qx.status WHEN 'active' THEN 3 WHEN 'unsuccessful' THEN 2 ELSE 1 END DESC,
        {outcome_order} DESC,qx.id DESC
      LIMIT 1
    )"""


def qualification_join(submission_alias="s", qualification_alias="q", *, left=False, con=None):
    """Join exactly one effective qualification without trusting a stale pointer."""
    if con is not None and not table_exists(con, "qualifications"):
        return ""
    keyword = "LEFT JOIN" if left else "JOIN"
    return (f" {keyword} qualifications {qualification_alias} ON "
            f"{qualification_alias}.id={qualification_id_expression(submission_alias, qualification_alias, con=con)}")

