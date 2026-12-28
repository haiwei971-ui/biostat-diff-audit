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
    "BSA-07": "Which R seed and generator settings reproduce this step?",
    "BSA-08": "How do the generator family and seed affect repeat runs?",
    "BSA-09": "Which input snapshot and manifest were approved for this run?",
    "BSA-10": "Is this write intended and how is read-only storage enforced?",
    "BSA-11": "Which records enter or leave the analysis set and why?",
    "BSA-12": "Should this denominator count records or distinct units?",
    "BSA-13": "How do duplicate keys, unmatched rows and output counts change?",
    "BSA-14": "Which units and boundary values define this time window?",
    "BSA-15": "Which values were filled and how many original observations remain?",
    "BSA-16": "Which adjustment method and comparison family were specified?",
    "BSA-17": "Which time scale, origin, interval bounds and censoring mode were specified?",
    "BSA-18": "Which values denote events and censoring in the approved mapping?",
    "BSA-19": "Which response, covariates, strata and interactions belong in this model?",
    "scope": "Which enclosing call or function owns the edit in each complete revision?",
    "coverage": "Supply complete supported source context for manual review.",
}


@dataclass(frozen=True)
class Fact:
    rule: str
    key: tuple
    value: object
    start: int
    end: int
    # A piped input can span lines before the unresolved reader itself.
    call_line: int | None = None
    literal_source: tuple | None = None
    implicit: bool = False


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
