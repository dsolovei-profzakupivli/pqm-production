"""Read-only review progress projections used by the УО work queue API."""

from __future__ import annotations

import supplier_classification
import supplier_manual_classification
from uo_work_queue import _officer_label
from application_officers import (
    UNDEFINED_OFFICER,
    PROTOCOL_OFFICER_SQL,
    REVIEW_OFFICER_SQL,
    protocol_card_keys,
)


STATUS_SQL = "CASE WHEN q.id IS NULL OR q.status IS NULL THEN 'pending' ELSE q.status END"


def work_queue_application_statistics(con, clause: str, args: list, *, review_progress: bool,
                                     group_by: str = "review_officer",
                                     entity_type: str = "", filters: dict | None = None) -> list[dict]:
    if entity_type:
        if entity_type not in supplier_classification.ENTITY_TYPES:
            raise ValueError("Невідомий тип постачальника")
        supplier_manual_classification.register_effective_entity_type_sql(con)
        clause = f"({clause}) AND SUPPLIER_ENTITY_TYPE(s.supplier_code)=?"
        args = [*args, entity_type]
    source = f''' FROM submissions s JOIN frameworks f ON f.id=s.framework_id
        LEFT JOIN qualifications q ON q.id=s.qualification_id
        LEFT JOIN application_fields af ON af.submission_id=s.id
        LEFT JOIN framework_officers fo ON fo.framework_id=s.framework_id WHERE {clause}'''
    if review_progress:
        if group_by == "protocol_officer":
            group_expr = PROTOCOL_OFFICER_SQL
            group_key = "protocol_officer"
        else:
            # Preserve the existing response field and default grouping.
            group_expr = REVIEW_OFFICER_SQL
            group_key = "review_officer"
        sql = f"""SELECT {group_expr} {group_key},
            COUNT(DISTINCT s.id) total,
            COUNT(DISTINCT CASE WHEN af.protocol_decision IN ('admit','reject') THEN s.id END) reviewed,
            COUNT(DISTINCT CASE WHEN COALESCE(af.protocol_decision,'')='' THEN s.id END) pending"""
        rows = [dict(row) for row in con.execute(sql + source + ' GROUP BY 1 ORDER BY 1', args)]
        if group_by != "protocol_officer":
            return rows
        officer_key = protocol_card_keys(con)
        merged = {}
        for row in rows:
            label = _officer_label(row[group_key])
            key = officer_key(row[group_key])
            target = merged.setdefault(key, {
                group_key: label, "protocol_card_officer_key": key, "total": 0, "reviewed": 0, "pending": 0,
            })
            for field in ("total", "reviewed", "pending"):
                target[field] += int(row[field] or 0)
        return sorted(merged.values(), key=lambda item: item[group_key].casefold())
    officers = f"{REVIEW_OFFICER_SQL} review_officer, {PROTOCOL_OFFICER_SQL} protocol_officer"
    status = STATUS_SQL
    where = []
    values = list(args)
    filters = filters or {}
    dimensions = {
        "category": "COALESCE(fo.category,'')",
        "review_officer": REVIEW_OFFICER_SQL,
        "protocol_officer": PROTOCOL_OFFICER_SQL,
    }
    for key, expression in dimensions.items():
        value = str(filters.get(key) or "").strip()
        if value:
            where.append(f"{expression}=?")
            values.append(UNDEFINED_OFFICER if key.endswith("_officer") and value == "__unassigned__"
                          else "" if key == "category" and value == "__missing__" else value)
    dk_codes = list(dict.fromkeys(str(value) for value in filters.get("dk_code", []) if str(value)))
    if dk_codes:
        where.append(f"COALESCE(f.dk_code,'') IN ({','.join('?' for _ in dk_codes)})")
        values.extend('' if code == '__missing__' else code for code in dk_codes)
    filtered_source = source + (" AND " + " AND ".join(where) if where else "")
    sql = f"SELECT {officers}, COALESCE(f.dk_code,'') dk_code, COALESCE(fo.category,'') category, {status} status, COUNT(DISTINCT s.id) total"
    return [dict(row) for row in con.execute(sql + filtered_source + ' GROUP BY 1,2,3,4,5', values)]


def work_queue_statistics_payload(con, clause: str, args: list, *, entity_type: str = "",
                                  filters: dict | None = None,
                                  decision_statuses: list[str] | None = None) -> dict:
    """Return one filtered snapshot for the statistics cards, table and trend."""
    supplier_manual_classification.register_effective_entity_type_sql(con)
    if entity_type:
        if entity_type not in supplier_classification.ENTITY_TYPES:
            raise ValueError("Невідомий тип постачальника")
        clause = f"({clause}) AND SUPPLIER_ENTITY_TYPE(s.supplier_code)=?"
        args = [*args, entity_type]

    source = """ FROM submissions s JOIN frameworks f ON f.id=s.framework_id
        LEFT JOIN qualifications q ON q.id=s.qualification_id
        LEFT JOIN application_fields af ON af.submission_id=s.id
        LEFT JOIN framework_officers fo ON fo.framework_id=s.framework_id WHERE """ + clause
    status = STATUS_SQL
    dimensions = {
        "category": "COALESCE(fo.category,'')",
        "review_officer": REVIEW_OFFICER_SQL,
        "protocol_officer": PROTOCOL_OFFICER_SQL,
    }

    # Filter options are computed from the same date/type cohort, before the
    # individual dimension filters, so choices do not disappear while editing.
    options = {}
    for key, expression in dimensions.items():
        options[key] = [row[0] or "" for row in con.execute(
            f"SELECT DISTINCT {expression} value" + source + f" GROUP BY {expression} ORDER BY value", args)]
    options["dk_code"] = [row[0] or "" for row in con.execute(
        "SELECT DISTINCT COALESCE(f.dk_code,'') value" + source + " GROUP BY value ORDER BY value", args)]

    filters = filters or {}
    where, values = [], list(args)
    for key, expression in dimensions.items():
        value = str(filters.get(key) or "").strip()
        if value:
            where.append(f"{expression}=?")
            values.append(UNDEFINED_OFFICER if key.endswith("_officer") and value == "__unassigned__"
                          else "" if key == "category" and value == "__missing__" else value)
    dk_codes = list(dict.fromkeys(str(value) for value in filters.get("dk_code", []) if str(value)))
    if dk_codes:
        where.append(f"COALESCE(f.dk_code,'') IN ({','.join('?' for _ in dk_codes)})")
        values.extend('' if code == '__missing__' else code for code in dk_codes)
    filtered_source = source + (" AND " + " AND ".join(where) if where else "")

    officers = f"{REVIEW_OFFICER_SQL} review_officer, {PROTOCOL_OFFICER_SQL} protocol_officer"
    sql = f"SELECT {officers}, COALESCE(f.dk_code,'') dk_code, COALESCE(fo.category,'') category, {status} status, SUPPLIER_ENTITY_TYPE(s.supplier_code) entity_type, COUNT(DISTINCT s.id) total"
    items = [dict(row) for row in con.execute(sql + filtered_source + ' GROUP BY 1,2,3,4,5,6 ORDER BY 1,2,3,4', values)]
    kpi_totals = dict.fromkeys(("total", "active", "unsuccessful", "pending"), 0)
    for item in items:
        kpi_totals["total"] += item["total"]
        if item["status"] in ("active", "unsuccessful", "pending"):
            kpi_totals[item["status"]] += item["total"]
    selected = set(decision_statuses or [])
    if selected:
        if not selected <= {"active", "unsuccessful", "pending"}:
            raise ValueError("Невідомий статус рішення")
        items = [item for item in items if item["status"] in selected]
        placeholders = ",".join("?" for _ in selected)
        filtered_source += f" AND {status} IN ({placeholders})"
        values.extend(sorted(selected))
    dk_names = dict(con.execute("""
        SELECT f.dk_code, MAX(CASE WHEN json_valid(f.raw_json)
            THEN NULLIF(json_extract(f.raw_json,'$.classification.description'),'') END)
        """ + filtered_source + " GROUP BY f.dk_code", values).fetchall())

    trend_sql = f"""SELECT SUBSTR(s.date_published,1,10) date,
        COUNT(DISTINCT s.id) submitted,
        COUNT(DISTINCT CASE WHEN {status}='active' THEN s.id END) active,
        COUNT(DISTINCT CASE WHEN {status}='unsuccessful' THEN s.id END) unsuccessful,
        COUNT(DISTINCT CASE WHEN {status}='pending' THEN s.id END) pending,
        COUNT(DISTINCT CASE WHEN q.id IS NOT NULL AND q.status IS NULL THEN s.id END) null_status,
        COUNT(DISTINCT CASE WHEN q.id IS NULL THEN s.id END) missing_qualification,
        COUNT(DISTINCT CASE WHEN q.id IS NOT NULL AND q.status='' THEN s.id END) empty_status,
        COUNT(DISTINCT CASE WHEN q.id IS NOT NULL AND q.status IS NOT NULL AND q.status<>''
          AND q.status NOT IN ('active','unsuccessful','pending') THEN s.id END) unknown_status
        """ + filtered_source + " GROUP BY SUBSTR(s.date_published,1,10) ORDER BY date"
    trend = [dict(row) for row in con.execute(trend_sql, values)]

    status_totals = {key: 0 for key in ("active", "unsuccessful", "pending")}
    totals = 0
    empty_status = 0
    unknown_status = 0
    unknown_values = {}
    for item in items:
        count = int(item["total"] or 0)
        totals += count
        if item["status"] in status_totals:
            status_totals[item["status"]] += count
        elif item["status"] == "":
            empty_status += count
        elif item["status"] is not None:
            unknown_status += count
            unknown_values[item["status"]] = unknown_values.get(item["status"], 0) + count
    diagnostics = {
        "empty_status": empty_status,
        "unknown_status": unknown_status,
        "unknown_values": [{"status": key, "total": value} for key, value in sorted(unknown_values.items())],
        "null_status": sum(int(row["null_status"] or 0) for row in trend),
        "missing_qualification": sum(int(row["missing_qualification"] or 0) for row in trend),
    }
    return {
        "items": items,
        "dk_names": dk_names,
        "totals": {"total": totals, **status_totals},
        "kpi_totals": kpi_totals,
        "trend": trend,
        "diagnostics": diagnostics,
        "filter_options": options,
    }
