import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import check_export_allowlist as c  # noqa: E402


def write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def test_repo_is_clean():
    assert c.check(c.ROOT) == []


def test_allowed_formats_pass(tmp_path):
    write(tmp_path, "services/x/routes.py",
          'R = {"/v1/exports/invoices": Route(own_content_type="text/csv", filename="invoices.csv"),\n'
          '     "/v1/exports/ledger": Route(own_content_type="application/pdf", filename="ledger.pdf")}\n')
    assert c.check(tmp_path) == []


def test_planted_backup_route_fails(tmp_path):
    write(tmp_path, "services/x/routes.py", 'R = {"/v1/sites/backup": 1}\n')
    out = c.check(tmp_path)
    assert len(out) == 1 and "backup" in out[0]


def test_planted_dump_content_type_fails(tmp_path):
    write(tmp_path, "services/x/routes.py", 'Route(own_content_type="application/gzip", filename="x.sql.gz")\n')
    assert len(c.check(tmp_path)) == 2


def test_planted_filename_extension_fails(tmp_path):
    write(tmp_path, "services/x/routes.py", 'Route(own_content_type="text/csv", filename="site.tar")\n')
    assert len(c.check(tmp_path)) == 1


def test_planted_web_route_fails(tmp_path):
    write(tmp_path, "web/app/src/app/api/bench/route.ts", "export async function GET() {}\n")
    assert len(c.check(tmp_path)) == 1


def test_planted_next_rewrite_fails(tmp_path):
    write(tmp_path, "web/app/next.config.mjs", 'rewrites: [{source: "/files/:p", destination: "/private/files/site_backup"}]\n')
    assert c.check(tmp_path)


def test_tests_and_node_modules_are_skipped(tmp_path):
    write(tmp_path, "services/x/tests/test_a.py", 'R = {"/v1/backup": 1}\n')
    write(tmp_path, "web/app/node_modules/p/route.ts", "x\n")
    assert c.check(tmp_path) == []
