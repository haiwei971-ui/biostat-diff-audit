"""Compare two independent notes files without exposing identities or free text."""
from collections import Counter
import json
import unicodedata
from .worklist import check_notes, unique
from hashlib import sha256


def digest(data):
    return sha256(data).hexdigest()



BUCKETS = ("confirmed", "cleared", "conflict", "follow_up", "pending")


def compare_reviews(first, second, template):
    docs = []
    for raw in (first, second):
        check_notes(raw, template)
        docs.append(json.loads(raw.decode("utf-8"), object_pairs_hook=unique))
    codes = ["".join(unicodedata.normalize("NFKC", v["reviewer"]).casefold().split()) for v in docs]
    if not all(codes) or codes[0] == codes[1]:
        raise ValueError("Two distinct reviewer codes required")
    counts, rows = Counter(), []
    for a, b in zip(docs[0]["entries"], docs[1]["entries"], strict=True):
        statuses = {a["status"], b["status"]}
        if "follow_up" in statuses:
            decision = "follow_up"
        elif "open" in statuses:
            decision = "pending"
        elif a["outcome"] != b["outcome"]:
            decision = "conflict"
        else:
            decision = a["outcome"]
        counts[decision] += 1
        rows.append(dict(task=a["id"], first=a["outcome"] or a["status"],
                         second=b["outcome"] or b["status"], comparison=decision))
    return dict(schema="harvey-comparison/1", review_sha256=template["review_sha256"],
                first_sha256=digest(first), second_sha256=digest(second),
                counts={k: counts[k] for k in BUCKETS}, items=rows,
                outstanding=sum(counts[k] for k in ("conflict", "follow_up", "pending")),
                reviewer_decision=None)
