"""Exercise the frozen EDR population SQL with intentional pending/manual-decision conflicts."""
import json
import sqlite3

import edr_sync_v2


with sqlite3.connect(":memory:") as db:
    db.executescript("""
        CREATE TABLE qualifications(id TEXT PRIMARY KEY, status TEXT);
        CREATE TABLE submissions(id TEXT PRIMARY KEY, supplier_code TEXT, date_published TEXT, qualification_id TEXT);
        CREATE TABLE application_fields(submission_id TEXT PRIMARY KEY, protocol_decision TEXT);
        INSERT INTO qualifications VALUES ('pending-only','pending'),('pending-shared','pending'),
          ('active','active'),('rejected','unsuccessful');
        INSERT INTO submissions VALUES
          ('pending-only','00000001','2026-12-06','pending-only'),
          ('pending-shared','00000002','2026-12-06','pending-shared'),
          ('active','00000002','2026-12-04','active'),('rejected','00000003','2026-12-04','rejected');
        INSERT INTO application_fields VALUES ('pending-only','admit'),('pending-shared','reject');
    """)
    rows = sorted((item[0], item[1]) for item in db.execute(edr_sync_v2.DECIDED_APPLICATIONS_SQL))
    assert rows == [("active", "00000002"), ("rejected", "00000003")], rows
    population = edr_sync_v2.monitoring_population_codes(db)
    assert population == {"00000002", "00000003"}, population
    assert {row[0] for row in db.execute(edr_sync_v2.MONITORING_POPULATION_SQL)} == population
    print("EDR_PENDING_POPULATION=PASS " + json.dumps({"decided_ids": rows, "population": sorted(population)}))
