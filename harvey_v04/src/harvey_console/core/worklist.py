"""Combine redacted evidence without changing the native decisions."""
from datetime import date
import json
from .matching import REASONS, DELIVERY_REASONS, locations

from .purchasing import PROMPTS

GUIDANCE = {**REASONS, **DELIVERY_REASONS}
RECORD = "harvey-notes/3"
MAX_ITEMS = 2000
MAX_NOTES = 10_000_000
MAX_TEXT = {"reviewer": 64, "reason": 600, "reference": 160, "owner": 64, "due": 10}
STATES = ("open", "follow_up", "documented")


class ReviewLimit(ValueError):
    """The review would be incomplete. No partial queue is allowed."""


def canonical(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()


def collect(purchases):
    items = []

    def add(engine, scope, rule, where, title, detail):
        if len(items) >= MAX_ITEMS:
            raise ReviewLimit("复核任务超过 2,000 项，请先核对重复数据，不能遗漏关联单据。")
        items.append(dict(engine=engine, scope=scope, rule=rule, where=where,
                          title=title, detail=detail))

    if purchases and purchases.get("mode") == "three_way":
        for group in purchases["groups"]:
            perf = group.get("performance", {})
            rule = {"late": "D01", "overdue": "D02", "unknown": "D03"}.get(perf.get("delivery"))
            rules = list(group["rules"])
            if rule and (rule != "D03" or perf.get("due")):
                rules.append(rule)
            if not rules:
                continue
            title = " · ".join(GUIDANCE[rule][0] for rule in rules)
            if group["variance"] and group["rules"]:
                v = group["variance"]
                title = f"{v['currency']} +{v['above']} / −{v['below']} · " + title
            add("Purchasing", "three_way", " · ".join(rules), group["id"] + " · " + locations(group),
                title, " ".join(GUIDANCE[rule][1] for rule in rules))
            items[-1]["group_id"] = group["id"]
            if perf:
                items[-1]["where"] += " · " + perf["supplier"] + " · " + perf["item"]
    elif purchases:
        for row in purchases["flags"]:
            title = "Reconcile purchase line"
            if "price_variance" in row:
                title = f"Price variance · {row['currency']} {row['price_variance']}"
            add("Purchasing", "csv", " · ".join(row["rules"]), f"CSV row {row['row']}",
                title, " ".join(PROMPTS[r] for r in row["rules"]))
    for n, item in enumerate(items, 1):
        item["id"] = f"T{n:04d}"
    return items


def blank(report, pin):
    return dict(schema=RECORD, review_sha256=pin, reviewer="", entries=[
        dict(id=task["id"], status="open", outcome="", reason="", reference="", owner="", due="") for task in report["tasks"]])


def unique(pairs):
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError("Duplicate key")
    return result


def check_text(s, key):
    if (not isinstance(s, str) or len(s.encode("utf-16-le")) // 2 > MAX_TEXT[key]
            or any(not ch.isprintable() and (key != "reason" or ch != "\n") for ch in s)):
        raise ValueError("Invalid note field")


def check_notes(data, expected):
    obj = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
    if (not isinstance(obj, dict) or obj.keys() != expected.keys() or obj["schema"] != RECORD
            or obj["review_sha256"] != expected["review_sha256"] or not isinstance(obj["entries"], list)
            or len(obj["entries"]) != len(expected["entries"])):
        raise ValueError("Wrong review")
    check_text(obj["reviewer"], "reviewer")
    counts = dict.fromkeys(STATES, 0)
    for row, template in zip(obj["entries"], expected["entries"]):
        if (not isinstance(row, dict) or row.keys() != template.keys() or row["id"] != template["id"]
                or row["status"] not in STATES):
            raise ValueError("Invalid entry")
        if row["outcome"] not in (("confirmed", "cleared") if row["status"] == "documented" else ("",)):
            raise ValueError("Document the disposition or keep the outcome blank")
        for field in ("reason", "reference", "owner", "due"):
            check_text(row[field], field)
        if row["status"] != "open" and not all(x.strip() for x in
                                                (row["reason"], row["reference"], obj["reviewer"])):
            raise ValueError("Missing evidence or reviewer")
        if row["due"] and date.fromisoformat(row["due"]).isoformat() != row["due"]:
            raise ValueError("Expected YYYY-MM-DD")
        if row["status"] == "follow_up" and not (row["owner"].strip() and row["due"]):
            raise ValueError("Missing follow-up owner or due date")
        counts[row["status"]] += 1
    return counts
