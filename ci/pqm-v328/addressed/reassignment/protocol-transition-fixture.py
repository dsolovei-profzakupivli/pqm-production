from pathlib import Path
import sys
import tempfile

root = Path.cwd()
data = Path(sys.argv[1]).resolve()
lab = Path(__file__).resolve().parent
synthetic = lab / "synthetic-data"
assert data != synthetic and data.is_relative_to(synthetic)
tempfile.tempdir = str(synthetic)
sys.path.insert(0, str(root))
fixture = lab / "candidate" / "validation" / "edr_classification_browser_fixture.py"
source = fixture.read_text(encoding="utf-8").split("if __name__ == '__main__':", 1)[0]
source = source.replace("from test_production_supplier_classification import PASSWORD, request",
                        "PASSWORD = 'Pqm-local-only-protocol-fixture'")
exec(compile(source, str(fixture), "exec"), globals())
original = prepare_work_queue

def prepare_work_queue(server):
    original(server)
    with server.db() as connection:
        rows = connection.execute("SELECT id,full_name FROM authorized_officers").fetchall()
        for officer_id, name in rows:
            connection.execute("UPDATE authorized_officers SET full_name=? WHERE id=?",
                               (server.formatted_officer_name(name), officer_id))
        connection.executemany(
            "INSERT INTO authorized_officers (full_name,active,created_at,updated_at) VALUES (?, ?, '', '')",
            [("Ірина КОЛІЗІЯ", 1), ("Ірина  КОЛІЗІЯ", 0), ("Богдан НЕАКТИВНИЙ", 0)])

serve(data, "start-work-queue")
