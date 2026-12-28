"""Name inference: policy names are hints, not gates.

Real analysis code rarely calls its frame ``df`` or its denominator
``denom``. These conventions let the scanner recognize common shapes —
reader assignments, ADaM dataset names, population flags and count-like
targets — without a hand-authored policy file. Anything still unrecognized
degrades to ``needs_context`` at the rule layer instead of silence.
"""
import re

# ADaM/SDTM dataset names commonly used as frame variables.
DATASET_NAMES = {
    "adsl", "adae", "adlb", "advs", "adtte", "adrs", "adex", "adcm", "admh",
    "adqs", "adpc", "adpp", "dm", "ae", "lb", "vs", "ex", "cm", "mh", "qs",
    "ADSL", "ADAE", "ADLB", "ADVS", "ADTTE", "ADRS", "ADEX", "ADCM", "ADMH",
    "ADQS", "ADPC", "ADPP", "DM", "AE", "LB", "VS", "EX", "CM", "MH", "QS",
}

# Population / analysis-set flag columns (CDISC conventions).
POPULATION_FLAGS = {
    "SAFFL", "FASFL", "PPROTFL", "ITTFL", "EFFFL", "RANDFL", "ENRLFL",
    "COMPLFL", "PKFL", "PDFl", "ANLFL", "TRTEMFL", "BASEFL",
}

# Assignment targets that conventionally hold a selection predicate.
FILTER_NAMES = {
    "keep", "eligible", "analysis_set", "pop", "population", "in_population",
    "pop_fl", "safety_pop", "fas", "pps", "itt", "evaluable", "included",
}

_DENOMINATOR = re.compile(
    r"^(n|N|denom\w*|denominator\w*|total\w*|n_\w+|count|nsubj\w*|"
    r"subjects|patients|denominator_n)$")


def is_denominator_name(name):
    return bool(name) and bool(_DENOMINATOR.match(name))


def is_filter_name(name):
    return name in FILTER_NAMES or name.endswith(("_fl", "_flag", "_pop"))


def is_population_flag(column):
    return column in POPULATION_FLAGS or (column.isupper() and column.endswith("FL")
                                          and len(column) >= 4)
