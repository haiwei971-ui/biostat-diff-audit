"""Render a single scan as a terminal summary or a private report directory."""
from contextlib import suppress
import hashlib
import json
import os
from pathlib import Path

from .inputs import read_local
from .report_html import html_report


def counts(report):
    review = sum(o["status"] == "review" for o in report["observations"])
    context = len(report["observations"]) - review
    return review, context, report["unverified_callers"]


def summary(report):
    review, context, callers = counts(report)
    action = "Attention required" if report["attention_required"] else "No flagged items"
    if report.get("suppressed") and not report["attention_required"]:
        action = "No pending flags after suppression"
    first = (f"{action} | review {review} | context {context} | unverified callers {callers} | "
             f"parsed {report['parsed_hunks']}/{report['hunks']} hunks")
    if report["parsed_hunks"] < report["hunks"]:
        step = "Inspect incomplete hunks against both revisions before sign-off."
    elif callers:
        step = "Open the QC checklist and inspect the linked callers."
    elif context:
        step = "Review the unresolved checks against complete functions."
    elif review:
        step = "Review the flagged changes against the analysis plan."
    else:
        step = "Check unsupported changes separately. No automatic approval."
    if report.get("suppressed") or report.get("expired_waivers"):
        first += (f" | suppressed {len(report.get('suppressed', []))}"
                  f" | expired waivers {len(report.get('expired_waivers', []))}")
    return first + "\n" + step


def as_json(obj):
    return json.dumps(obj, allow_nan=False, indent=2)


def bundle_files(report, markdown, sarif_doc, *, gaps=None, caller_rows=None):
    """Produce the exact byte contract, including the final newline on every file."""
    files = {}
    for name, text in (("report.json", as_json(report)), ("qc.md", markdown),
                       ("report.sarif", as_json(sarif_doc)), ("report.html", html_report(report))):
        files[name] = (text + "\n").encode("utf-8")
    if caller_rows:
        files["callers.json"] = (as_json(caller_rows) + "\n").encode("utf-8")
    if gaps is not None:
        files["gaps.json"] = (as_json(gaps) + "\n").encode("utf-8")
    files["SHA256SUMS"] = "".join(
        hashlib.sha256(data).hexdigest() + "  " + name + "\n" for name, data in files.items()
    ).encode("ascii")
    return files


def write_new(path, data):
    """Use exclusive creation and read the saved bytes back without following links."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        if read_local(path, len(data), follow_links=False) != data:
            raise OSError("Report readback failed")
    except BaseException:
        with suppress(OSError):
            path.unlink()
        raise


def write_bundle(directory, report, markdown, sarif_doc):
    """Create once. Write the manifest last and roll back only files created here."""
    root = Path(directory)
    root.mkdir(mode=0o700, exist_ok=False)
    created = []
    try:
        for name, data in bundle_files(report, markdown, sarif_doc).items():
            write_new(root / name, data)
            created.append(root / name)
    except BaseException:
        for path in created:
            with suppress(OSError):
                path.unlink()
        with suppress(OSError):
            root.rmdir()
        raise
