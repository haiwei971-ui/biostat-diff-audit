"""Convenience scopes, configurable by reviewers. No dataset or standard validation."""
DEFAULTS = dict(roots=("inputs",), frames=("frame", "df"), denominators=("denom", "denominator"),
                columns=("score",), filters=("keep", "eligible"), windows=("in_window",))
CDISC = dict(
    roots=("inputs", "data", "raw", "sdtm", "adam", "SDTM", "ADaM"),
    frames=("frame", "df", "adsl", "adae", "adlb", "advs", "adtte", "adrs",
            "ADSL", "ADAE", "ADLB", "ADVS", "ADTTE", "ADRS"),
    denominators=("denom", "denominator", "N", "n_subjects", "n_subj"),
    columns=("score", "AVAL", "BASE", "CHG"),
    filters=("keep", "eligible"), windows=("in_window", "in_visit_window"),
)


def scope(preset, **overrides):
    if preset not in (None, "cdisc"):
        raise ValueError("Unknown preset")
    defaults = CDISC if preset == "cdisc" else DEFAULTS
    return tuple(defaults[k] if v is None else v for k, v in overrides.items())
