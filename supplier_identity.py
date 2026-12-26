"""Canonical supplier identity values used by document contexts."""
import re
import nazk_v33


def _digits(value):
    return re.sub(r"\D", "", str(value or ""))


def _normalized_person(value):
    return " ".join(re.sub(r"[’'`\-]+", " ", str(value or "").casefold()).split())


def current_manager_rnokpp(con, supplier_code, manager):
    """Resolve a current person's RNOKPP from identity-proven canonical data.

    A saved manager-level value has priority. A ten-digit supplier identifier is
    usable only when the EDR profile explicitly identifies the supplier as FOP
    and its person is the same current manager. Nothing is persisted here.
    """
    code = str(supplier_code or '') if nazk_v33.enabled() else _digits(supplier_code)
    manager_id = (manager or {}).get("id")
    manager_name = str((manager or {}).get("manager_name") or "")
    if not code or manager_id is None or not manager_name:
        return {"value": "", "source": "", "identity_confirmed": False}
    row = con.execute(
        f"""SELECT id,manager_name,manager_tax_id,manager_tax_id_source
           FROM supplier_managers
           WHERE id=? AND {('supplier_code' if nazk_v33.enabled() else 'DIGITS(supplier_code)')}=? AND is_current=1""",
        (manager_id, code),
    ).fetchone()
    if not row or _normalized_person(row["manager_name"]) != _normalized_person(manager_name):
        return {"value": "", "source": "", "identity_confirmed": False}
    saved = _digits(row["manager_tax_id"])
    if saved:
        if len(saved) != 10 or len(set(saved)) == 1:
            return {"value": "", "source": "invalid_manager_value", "identity_confirmed": True}
        return {
            "value": saved,
            "source": row["manager_tax_id_source"] or "supplier_managers.manager_tax_id",
            "identity_confirmed": True,
        }
    if row["manager_tax_id_source"] == "operational_unknown":
        return {"value":"","source":"explicit_unknown","identity_confirmed":True}
    return _fop_identifier(con, code, row["manager_name"])


def _fop_identifier(con, code, manager_name):
    """Existing document fallback, shared without storing a manager-level copy."""
    if len(code) != 10:
        return {"value": "", "source": "", "identity_confirmed": True}
    columns = {item[1] for item in con.execute("PRAGMA table_info(supplier_edr_profiles)")}
    if not {"supplier_code", "manager_name", "source_sheet"} <= columns:
        return {"value": "", "source": "", "identity_confirmed": True}
    edr = con.execute(
        f"""SELECT manager_name,source_sheet FROM supplier_edr_profiles
           WHERE {('supplier_code' if nazk_v33.enabled() else 'DIGITS(supplier_code)')}=?""",
        (code,),
    ).fetchone()
    if not edr or str(edr["source_sheet"] or "").strip().casefold() != "фоп":
        return {"value": "", "source": "", "identity_confirmed": True}
    if _normalized_person(edr["manager_name"]) != _normalized_person(manager_name):
        return {"value": "", "source": "", "identity_confirmed": False}
    return {
        "value": code,
        "source": "supplier_edr_profiles.fop_identifier",
        "identity_confirmed": True,
    }


def trusted_nazk_rnokpp(con, manager):
    """Verified manager identity or independently established current FOP identity.

    Never promotes an arbitrary ten-digit value or manufactures verification
    markers. A contradictory manager value/explicit unknown fails closed.
    """
    if not manager:
        return {"value": "", "source": "missing_person"}
    verified = nazk_v33.trusted_tax(manager)
    code = str(manager.get("supplier_code") or "")
    if not manager.get("is_current") or not nazk_v33.tax(code) or len(set(code)) == 1:
        return {"value": verified, "source": "verified_manager" if verified else "identity_unconfirmed"}
    import supplier_classification
    import supplier_manual_classification
    classification = supplier_manual_classification.apply_effective(
        supplier_classification.resolve_one(con, code),
        supplier_manual_classification.current_record(con, code))
    if (classification.get("entity_type") != "individual_entrepreneur"
            or classification.get("classification_status") != "resolved"):
        return {"value": verified, "source": "verified_manager" if verified else "fop_not_established"}
    own = _fop_identifier(con, code, manager.get("manager_name"))
    if not own.get("value") or not own.get("identity_confirmed"):
        return {"value": verified, "source": "verified_manager" if verified else "fop_identity_unconfirmed"}
    raw = str(manager.get("manager_tax_id") or "").strip()
    if manager.get("manager_tax_id_source") == "operational_unknown" or (raw and raw != own["value"]):
        return {"value": "", "source": "conflicting_or_unknown_identity"}
    return {"value": own["value"], "source": own["source"]}


def current_name(con, supplier_code):
    """Current EDR full name, otherwise the latest submission name.

    The materialized supplier registry summary is deliberately not a source:
    its supplier name is an aggregate display value rather than current
    document identity data.
    """
    code = re.sub(r"\D", "", str(supplier_code or ""))
    profile_columns = {row[1] for row in con.execute("PRAGMA table_info(supplier_edr_profiles)")}
    if "full_name" in profile_columns:
        row = con.execute("""SELECT NULLIF(TRIM(full_name),'')
          FROM supplier_edr_profiles WHERE supplier_code=?""", (code,)).fetchone()
        if row and row[0]:
            return row[0]
    row = con.execute("""SELECT NULLIF(TRIM(supplier_name),'')
      FROM submissions
      WHERE supplier_code=? AND TRIM(COALESCE(supplier_name,''))<>''
           ORDER BY CASE WHEN julianday(NULLIF(date_published,'')) IS NULL THEN 1 ELSE 0 END,
               julianday(NULLIF(date_published,'')) DESC,id DESC LIMIT 1""", (code,)).fetchone()
    return row[0] if row and row[0] else None


def document_name(con, supplier_code):
    """Backward-compatible document entry point for the shared current identity."""
    return current_name(con, supplier_code)


def document_short_name(con, supplier_code):
    """Current EDR short name; canonical document name is the sole fallback."""
    code = re.sub(r"\D", "", str(supplier_code or ""))
    row = con.execute("""SELECT NULLIF(TRIM(short_name),'')
      FROM supplier_edr_profiles WHERE DIGITS(supplier_code)=?""", (code,)).fetchone()
    return row[0] if row and row[0] else document_name(con, code)
