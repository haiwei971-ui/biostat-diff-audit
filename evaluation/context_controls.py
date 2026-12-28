"""Exercise visible context alignment using deterministic synthetic line edits."""
from dataclasses import replace
from difflib import unified_diff
from random import Random

from biostat_audit.coverage import compatible
from biostat_audit.patch import parse


def generate(old, new, n):
    lines = unified_diff(old, new, "a/case.R", "b/case.R", n=n, lineterm="")
    return list(parse(("\n".join(lines) + "\n").encode()))


def altered(hunks, side):
    """Change one unchanged line while preserving all changed coordinates and text."""
    for index, h in enumerate(hunks):
        if side == "old":
            start, edits = h.old_start, h.removed
        else:
            start, edits = h.new_start, h.added
        text = getattr(h, side)
        if not text:
            continue
        lines = text.split("\n")
        for position in range(len(lines)):
            if position + start not in edits:
                lines[position] += " changed"
                changed = replace(h, **{side: "\n".join(lines)})
                return [*hunks[:index], changed, *hunks[index+1:]]
    return None


def run():
    random = Random(713)
    accepted = 0
    rejected = dict(old=0, new=0)
    for i in range(2400):
        old = ["" if random.random() < 0.2 else f"x{j} <- {j}" for j in range(random.randint(0, 40))]
        new = old.copy()
        for _ in range(random.randint(1, 8)):
            start = random.randrange(len(new) + 1)
            inserted = ["" if random.random() < 0.25 else f"v{k} <- {k}" for k in range(random.randint(0, 4))]
            new[start:start+random.randint(0, 4)] = inserted
        if old == new:
            continue
        whole = generate(old, new, 50000)
        for n in (0, 1, 3, 6, 10):
            partial = generate(old, new, n)
            if not compatible(partial, whole):
                raise ValueError(f"Clean pair rejected at case {i}, context {n}")
            accepted += 1
            for side in rejected:
                trial = altered(partial, side)
                if trial is None:
                    continue
                if compatible(trial, whole):
                    raise ValueError(f"Altered {side} accepted at case {i}, context {n}")
                rejected[side] += 1
    if accepted < 10000 or min(rejected.values()) < 8000:
        raise ValueError("Insufficient positive or negative controls")
    return dict(accepted=accepted, rejected=rejected)


if __name__ == "__main__":
    print(run())
