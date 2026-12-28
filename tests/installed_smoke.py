"""Run with the isolated Python interpreter of a fresh wheel installation."""
import hashlib
from importlib.metadata import distribution
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import biostat_audit


def verify():
    if sys.prefix == sys.base_prefix or not sys.flags.isolated or not __debug__:
        raise RuntimeError("Run the installed virtual environment's Python with -I and assertions enabled")
    dist = distribution("biostat-diff-audit")
    package = Path(biostat_audit.__file__).resolve()
    assert package.is_relative_to(Path(sys.prefix).resolve())
    assert package == dist.locate_file("biostat_audit/__init__.py").resolve()
    assert dist.version == biostat_audit.__version__
    cli = Path(sys.executable).parent / ("biostat-diff-audit.exe" if sys.platform == "win32" else "biostat-diff-audit")
    raw = (Path(__file__).resolve().parents[1] / "examples/survival.diff").read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        def run(*args, data=raw, code=0, program=cli):
            result = subprocess.run([str(program), *args], input=data, capture_output=True, cwd=tmp, timeout=20)
            assert result.returncode == code, (args, result.returncode)
            assert not result.stderr, args
            return result.stdout.decode("utf-8")
        assert run("--version").strip() == f"biostat-diff-audit {dist.version}"
        report = json.loads(run("-", "--format", "json"))
        assert report["patch_sha256"] == hashlib.sha256(raw).hexdigest()
        assert report["status"] == "review" and report["reviewer_decision"] is None
        assert report["hunks"] == report["parsed_hunks"] == 1
        assert report["unverified_callers"] == 0 and report["attention_required"] is True
        rules = [row["rule"] for row in report["observations"]]
        assert sorted(rules) == ["BSA-17", "BSA-18", "BSA-19"]
        md = run("--format", "markdown")
        doc, = json.loads(run("--format", "sarif"))["runs"]
        assert [v["ruleId"] for v in doc["results"]] == rules
        for key in ("policy_sha256", "patch_sha256"):
            assert report[key] in md and report[key] == doc["properties"][key]
        assert doc["properties"]["attention_required"] is True and "Attention required · yes" in md
        assert "## QC checklist" in md and all(rule in md for rule in rules)
        for data in (b"", b"invalid patch", b"\xff"):
            error = json.loads(run("--format", "json", data=data, code=2))
            assert error["status"] == "error"
        message = run("--report-dir", "trial", "--patch-sha256", report["patch_sha256"],
                      "--fail-on", "attention", code=1)
        assert "review 3" in message and "Saved report.html" in message
        root = Path(tmp) / "trial"
        html = (root / "report.html").read_text(encoding="utf-8")
        assert html.count("<article") == 3 and report["patch_sha256"] in html
        for name in ("report.json", "report.sarif", "qc.md", "SHA256SUMS"):
            assert (root / name).is_file()
        assert "new report directory" in run("--report-dir", "trial", code=2)
        assert "mismatch" in run("--patch-sha256", "0" * 64, code=2)
        verify_cli = cli.with_name("biostat-verify" + cli.suffix)
        def loop(*flags, code=1):
            return json.loads(run("-", *flags, code=code, program=verify_cli))
        created = loop("--out", "evidence")
        assert created["operation"] == "created" and created["reviewer_decision"] is None
        assert created["schema"] == "biostat-verification/2"
        assert created["observations_and_callers_match"] is None
        overview_html = (Path(tmp) / "evidence/REVIEW.html").read_text(encoding="utf-8")
        assert 'href="primary/report.html"' in overview_html and "<script" not in overview_html.lower()
        check = ("--check", "evidence", "--receipt-sha256", created["receipt_sha256"])
        assert loop(*check)["operation"] == "verified"
        damaged = Path(tmp) / "evidence/primary/qc.md"
        damaged.write_bytes(b"synthetic change")
        assert loop(*check, code=2)["code"] == "damaged"
        assert loop(*check, "--repair-to", "rebuilt")["operation"] == "rebuilt"
        assert (Path(tmp) / "rebuilt/REVIEW.html").read_text(encoding="utf-8") == overview_html
        assert loop("--check", "rebuilt", *check[2:])["operation"] == "verified"
        assert damaged.read_bytes() == b"synthetic change"
        gap = b"--- a/old.R\n+++ b/old.R\n@@ -1 +1 @@\n-x <- (\n+x <- 1\n"
        receipt = json.loads(run("-", "--out", "gap", data=gap, code=1, program=verify_cli))
        assert receipt["passes"]["primary"]["gap_directions"] == {"patch_only": 1}
        gap_file = Path(tmp) / "gap/primary/gaps.json"
        assert json.loads(gap_file.read_bytes())[0]["direction"] == "patch_only"
        verify_gap = run("-", "--check", "gap", "--receipt-sha256", receipt["receipt_sha256"],
                         data=gap, code=1, program=verify_cli)
        assert json.loads(verify_gap)["operation"] == "verified"
        print("Installed CLI verified across four reports, replay, damage detection and guarded recovery.")


if __name__ == "__main__":
    verify()
