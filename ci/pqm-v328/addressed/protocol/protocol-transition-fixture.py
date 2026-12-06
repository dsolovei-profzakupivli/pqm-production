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
        fixture_mode = os.environ.get("PQM_TEST_OFFICER_NAMES")
        if fixture_mode:
            rows = connection.execute("SELECT id,full_name FROM authorized_officers").fetchall()
            for officer_id, name in rows:
                form = name.upper() if fixture_mode == "uppercase" else server.formatted_officer_name(name)
                connection.execute("UPDATE authorized_officers SET full_name=? WHERE id=?", (form, officer_id))
        connection.execute("UPDATE application_fields SET protocol_officer=? WHERE submission_id=?",
                           ("ОЛЕКСАНДРА ПРИКЛАДОВА", "queue-0-pending"))

serve(data, "start-work-queue")
