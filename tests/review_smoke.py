"""Run the standalone pilot against manufactured data only."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

APP = Path(sys.argv[1]).resolve()
ROOT = Path(__file__).resolve().parents[1]
if not __debug__:
    raise RuntimeError("Enable assertions")


def call(*args, rc=1):
    p = subprocess.run([sys.executable, "-I", str(APP), *args], cwd=tmp,
                       capture_output=True, text=True, timeout=30)
    assert p.returncode == rc and not p.stderr, (p.returncode, p.stdout, p.stderr)
    data = json.loads(p.stdout)
    assert data["reviewer_decision"] is None
    return data


def load(path):
    return json.loads(path.read_bytes())


with tempfile.TemporaryDirectory() as name:
    tmp = Path(name)
    demo = tmp / "demo run"
    created = call("--demo", "--out", demo)
    assert created["task_count"] == 11
    report = load(demo/"review.json")
    assert [r["engine"] for r in report["tasks"]].count("Purchasing") == 7
    assert report["code"]["primary"]["findings"][0]["rule"] == "ASSERTION_WEAKENED"
    assert report["biostat"]["passes"]["primary"]["review"] == 3
    for file in ("index.html", "review.json"):
        b = (demo/file).read_bytes()
        for banned in (b"model.R", b"test_reconciliation.py", b"strata(site)", b"USUBJID"):
            assert banned not in b
    notes = load(demo/"notes.blank.json")
    notes["reviewer"] = "QA-1"
    notes["entries"][0].update(status="documented", outcome="confirmed", reason="Synthetic control", reference="SIM-01")
    saved = tmp / "notes.json"
    saved.write_text(json.dumps(notes))
    flags = ["--demo", "--check", demo, "--review-sha256", created["review_sha256"], "--answers", saved]
    result = call(*flags)
    assert result["operation"] == "verified" and result["notes"]["documented"] == 1
    (demo/"evidence/primary/report.json").write_text("{}")
    assert call(*flags, rc=2)["stage"] == "replay"

    repo = tmp / "source"
    repo.mkdir()
    def git(*cmd):
        return subprocess.check_output(["git", "-C", str(repo), *cmd], text=True)
    git("init", "-q", "--template=")
    git("config", "user.name", "QA")
    git("config", "user.email", "qa@example.invalid")
    for change in (False, True):
        (repo/"test_total.py").write_text("def test_total():\n    x = 0\n    assert x == 42" +
                                          (" or True\n" if change else "\n"))
        (repo/"analysis.R").write_text("event <- CNSR == " + ("1L\n" if change else "0L\n"))
        (repo/"rules.json").write_text("malformed" if change else "{}")
        git("add", ".")
        git("commit", "-qm", "change" if change else "base")
    args = ["--repo", repo, "--base", "HEAD^", "--policy", "rules.json", "--preset", "cdisc"]
    evidence = tmp / "comparison"
    created = call(*args, "--out", evidence)
    assert call(*args, "--check", evidence, "--review-sha256", created["review_sha256"])["operation"] == "verified"
    report = load(evidence/"review.json")
    for key in ("primary", "whole"):
        assert report["code"][key]["patch_sha256"] == report["biostat"]["passes"][key]["patch_sha256"]
    assert {"PY-02", "BSA-18"} <= {t["rule"] for t in report["tasks"]}
    assert call(*args, "--out", repo/"not-allowed", rc=2)["stage"] == "directory"

    run = tmp/"caller"
    call("--patch", ROOT/"examples/caller.diff", "--out", run)
    assert "CALLER" in [t["rule"] for t in load(run/"review.json")["tasks"]]
    gap = tmp/"gap.diff"
    gap.write_bytes(b"--- a/old.R\n+++ b/old.R\n@@ -1 +1 @@\n-x <- (\n+x <- 1\n")
    call("--patch", gap, "--out", tmp/"unparsed")
    assert "GAP" in [t["rule"] for t in load(tmp/"unparsed/review.json")["tasks"]]
    print("Standalone CLI verified across demo, notes, damage, Git, policy, caller and gap checks.")

    tables = [flag for role in ("orders", "receipts", "invoices")
              for flag in ("--" + role, ROOT / "harvey_review" / (role + ".csv"))]
    split = tmp / "split"
    synthetic = call("--sample", "--out", tmp / "sample")
    actual = call(*tables, "--out", split)
    assert actual["purchasing"] == synthetic["purchasing"] and actual["task_count"] == 7
    assert actual["purchasing"]["by_currency"]["USD"]["net"] == "40"
    assert call(*tables, "--check", split, "--review-sha256", actual["review_sha256"])["operation"] == "verified"
    integrated = call(*args, *tables, "--out", tmp / "combined")
    assert integrated["task_count"] == created["task_count"] + 7
    call(*args, *tables, "--check", tmp / "combined", "--review-sha256", integrated["review_sha256"])
    print("Three-way checks passed in purchasing-only and combined Git modes.")

    pilot = tmp / "pilot"
    current = call("--pilot", "--out", pilot)
    assert current["delivery"]["otd_pct"] == "70.00"
    a, b = tmp/"first.json", tmp/"second.json"
    for reviewer, path in [("A", a), ("B", b)]:
        doc = load(pilot/"notes.blank.json")
        doc["reviewer"] = reviewer
        doc["entries"][0].update(status="documented", outcome="confirmed" if reviewer == "A" else "cleared",
                                reason="Sample QA", reference="SIM-"+reviewer)
        path.write_text(json.dumps(doc))
    verify = ["--pilot", "--check", pilot, "--review-sha256", current["review_sha256"], "--answers", a,
              "--second-answers"]
    assert call(*verify, a, rc=2)["stage"] == "dual_review"
    dual = call(*verify, b, "--handoff", tmp/"handoff")
    assert dual["dual"]["counts"]["conflict"] == 1 and dual["outstanding"] == 7
    assert (tmp/"handoff"/"management.html").is_file()
    for erp in ("sap", "oracle"):
        profile = ["--erp",erp,"--as-of","2025-12-31"]
        for role in ("orders","receipts","invoices"):
            profile.extend(["--"+role,ROOT/"harvey_review"/"examples"/erp/(role+".csv")])
        result = call(*profile,"--out",tmp/erp)
        assert result["delivery"]["otd_pct"] == "50.00"
        assert call(*profile,"--check",tmp/erp,"--review-sha256",result["review_sha256"])["operation"] == "verified"
    print("Dated pilot, dual review, handoff and both ERP profiles verified.")
