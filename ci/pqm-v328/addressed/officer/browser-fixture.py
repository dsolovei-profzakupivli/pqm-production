from datetime import date
from pathlib import Path
import sys
from unittest.mock import patch

root = Path.cwd()
sys.path[:0] = [str(root / "validation"), str(root)]
import edr_classification_browser_fixture as fixture
import uo_work_queue

original = fixture.prepare_work_queue


class FixedDate(date):
    @classmethod
    def today(cls):
        return cls(2026, 12, 6)


def seed(server):
    original(server)
    with server.db() as con:
        con.execute("""INSERT INTO framework_service_directory(pretty_id,framework_id,responsible_officer,source,synced_at)
          SELECT f.pretty_id,f.id,COALESCE(af.protocol_officer,''),'PQM','fixture' FROM frameworks f
          LEFT JOIN application_fields af ON af.submission_id='queue-'||substr(f.id,8)||'-pending'
          WHERE f.id LIKE 'queue-f%'""")
        con.execute("""UPDATE application_fields SET protocol_officer='' WHERE submission_id IN
          ('queue-0-pending','queue-0-current','queue-6-pending','queue-6-current')""")
        con.execute("UPDATE framework_officers SET officer='Інше Джерело' WHERE framework_id IN ('queue-f0','queue-f6')")


with patch.object(fixture,"prepare_work_queue",seed), patch.object(uo_work_queue,"date",FixedDate):
    fixture.serve(Path(sys.argv[1]),"start-work-queue")
