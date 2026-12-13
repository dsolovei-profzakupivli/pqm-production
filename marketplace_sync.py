"""Conditional marketplace projection from a proven qualification in the sync transaction."""
import json

def apply(con, framework_id, qualification, stamp):
    status=qualification.get('status')
    target={'active':'admit','unsuccessful':'reject'}.get(status)
    qid=qualification.get('id');sid=qualification.get('submissionID')
    if not target or not qid or not sid:return 'not_applicable'
    row=con.execute("""SELECT af.marketplace_decision FROM submissions s
      JOIN application_fields af ON af.submission_id=s.id
      JOIN qualifications q ON q.id=s.qualification_id AND q.submission_id=s.id AND q.framework_id=s.framework_id
      WHERE s.id=? AND s.framework_id=? AND s.qualification_id=? AND q.status=?""",(sid,framework_id,qid,status)).fetchone()
    if row is None:return 'unproven_relation'
    old=row[0] or ''
    if not old:
        changed=con.execute("UPDATE application_fields SET marketplace_decision=? WHERE submission_id=? AND COALESCE(marketplace_decision,'')=''",(target,sid)).rowcount
        if changed:
            con.execute("INSERT INTO audit_log(submission_id,changed_at,changed_by,field_name,old_value,new_value) VALUES (?,?,?,?,?,?)",(sid,stamp,'PQM auto: Prozorro sync · '+status,'marketplace_decision','',target))
            return 'filled'
        return 'concurrent_change'
    if old==target:return 'preserved'
    field='marketplace_decision_conflict:'+str(qid)
    evidence=json.dumps({'source':'Prozorro sync','official_status':status,'expected':target},sort_keys=True)
    if not con.execute('SELECT 1 FROM audit_log WHERE submission_id=? AND field_name=? AND old_value=? AND new_value=?',(sid,field,old,evidence)).fetchone():
        con.execute("INSERT INTO audit_log(submission_id,changed_at,changed_by,field_name,old_value,new_value) VALUES (?,?,?,?,?,?)",(sid,stamp,'PQM auto: Prozorro sync',field,old,evidence))
    return 'conflict_preserved'
