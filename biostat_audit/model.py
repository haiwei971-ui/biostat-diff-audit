"""Internal observations may contain code. Only emit curated summaries."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import posixpath
import re

QUESTIONS = {
    "BSA-01": "Which checks are bypassed and where will they run?",
    "BSA-02": "Which environments still run this test?",
    "BSA-03": "What error budget supports this testthat tolerance?",
    "BSA-04": "Which absolute and relative errors should pass near zero and at scale?",
    "BSA-05": "Does the analysis plan allow excluding missing values at this step?",
    "BSA-06": "How do row counts and unique units change in each group?",
    "BSA-09": "Which input snapshot and manifest were approved for this run?",
    "BSA-10": "Is this write intended and how is read-only storage enforced?",
    "coverage": "Supply complete supported source context for manual review.",
}


@dataclass(frozen=True)
class Fact:
    rule: str
    key: tuple
    value: object
    start: int
    end: int


def number(literal):
    if literal is None or len(literal) > 64:
        return None
    try:
        n = Decimal(literal)
    except (ValueError, InvalidOperation):
        return None
    return n if n.is_finite() and n >= 0 else None


def path_value(path):
    """Only classify literal POSIX paths relative to the repository."""
    if not isinstance(path, str) or not path or re.search(r'[\\:\x00-\x1f]', path):
        return None
    if path.startswith(("/", "~", "$")) or ".." in path.split("/"):
        return None
    return posixpath.normpath(path)


def protected(path, roots):
    return any(path == root or path.startswith(root + "/") for root in roots)
