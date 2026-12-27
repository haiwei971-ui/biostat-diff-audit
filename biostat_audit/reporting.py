"""Render a single scan as a terminal summary or a private report directory."""
from contextlib import suppress
import hashlib
import json
import os
from pathlib import Path

from .report_html import html_report


def counts(report):
    review = sum(o["status"] == "review" for o in report["observations"])
    context = len(report["observations"]) - review
    return review, context, report["unverified_callers"]


def summary(report):
    review, context, callers = counts(report)
    action = "Attention required" if report["attention_required"] else "No flagged items"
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
    return first + "\n" + step


def as_json(obj):
    return json.dumps(obj, allow_nan=False, indent=2)


def write_bundle(directory, report, markdown, sarif_doc):
    """Create once. Write the manifest last and roll back only files created here."""
    root = Path(directory)
    root.mkdir(mode=0o700, exist_ok=False)
    created = []

    def write(name, text):
        path = root / name
        data = (text + "\n").encode("utf-8")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        created.append(path)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        return hashlib.sha256(data).hexdigest() + "  " + name

    try:
        hashes = [write("report.json", as_json(report)), write("qc.md", markdown),
                  write("report.sarif", as_json(sarif_doc)), write("report.html", html_report(report))]
        write("SHA256SUMS", "\n".join(hashes))
    except BaseException:
        for path in created:
            with suppress(OSError):
                path.unlink()
        with suppress(OSError):
            root.rmdir()
        raise
