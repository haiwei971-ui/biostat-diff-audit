"""Supplement the pinned code engine on visible Python test bodies only."""
import ast
import textwrap

PROMPTS = {
    "PY-01": "An added return can skip an existing assertion. Exercise the affected branch.",
    "PY-02": "An assertion has an unconditional true alternative. Verify that incorrect input fails.",
    "PY-03": "An exact comparison became a bound or non-null check. Verify the new acceptance criteria.",
    "PY-04": "A test lost an assertion. Confirm equivalent checks still run on the original inputs.",
    "PY-05": "A test definition disappeared. Compare the collected test names under the project configuration.",
}
FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)


def tests(source):
    tree = ast.parse(textwrap.dedent(source))
    for node in tree.body:
        members = node.body if isinstance(node, ast.ClassDef) else [node]
        scope = node.name if isinstance(node, ast.ClassDef) else ""
        for method in members:
            if isinstance(method, FUNCTION) and method.name.startswith("test"):
                yield (scope, method.name), method


def edited(node, start, changed):
    return any(i in changed for i in range(start + node.lineno - 1, start + node.end_lineno))


def compare(hunk):
    """Conservative advisory checks. No inferred caller or test discovery claims."""
    try:
        old, new = dict(tests(hunk.old)), dict(tests(hunk.new))
    except (SyntaxError, ValueError, RecursionError):
        return
    for key, test in old.items():
        if key not in new and hunk.old_start + test.lineno - 1 in hunk.removed:
            yield "PY-05", "old", hunk.old_start + test.lineno - 1
    for key, test in new.items():
        previous = old.get(key)
        before = [s for s in previous.body if isinstance(s, ast.Assert)] if previous else []
        after = [s for s in test.body if isinstance(s, ast.Assert)]
        prior = [s for s in before if edited(s, hunk.old_start, hunk.removed)]
        changed = [s for s in after if edited(s, hunk.new_start, hunk.added)]
        if len(before) > len(after) and prior:
            # A helper call in place of a check needs separate review by the code engine.
            helper = any(isinstance(s, ast.Expr) and isinstance(s.value, ast.Call)
                         and edited(s, hunk.new_start, hunk.added) for s in test.body)
            if not helper:
                yield "PY-04", "old", hunk.old_start + prior[0].lineno - 1
        for s in changed:
            expr = s.test
            if (isinstance(expr, ast.BoolOp) and isinstance(expr.op, ast.Or) and
                    any(isinstance(v, ast.Constant) and v.value is True for v in expr.values)):
                yield "PY-02", "new", hunk.new_start + s.lineno - 1
        if len(prior) == len(changed) == 1:
            a, b = prior[0].test, changed[0].test
            if (isinstance(a, ast.Compare) and isinstance(b, ast.Compare) and len(a.ops) == len(b.ops) == 1
                    and isinstance(a.ops[0], ast.Eq) and isinstance(b.ops[0], (ast.GtE, ast.LtE, ast.IsNot))
                    and ast.dump(a.left) == ast.dump(b.left)):
                yield "PY-03", "new", hunk.new_start + changed[0].lineno - 1
        last = max((s.lineno for s in after if s not in changed), default=0)
        for s in test.body:
            if s.lineno >= last:
                break
            if isinstance(s, ast.If) and len(s.body) == 1 and not s.orelse:
                if isinstance(s.test, ast.Constant) and not s.test.value:
                    continue
                s = s.body[0]
            if isinstance(s, ast.Return) and edited(s, hunk.new_start, hunk.added):
                yield "PY-01", "new", hunk.new_start + s.lineno - 1


def doc_lines(hunk):
    """Only classify interior lines of an actual docstring in a complete Git image."""
    if hunk.language != "py" or hunk.new_start != 1:
        return
    try:
        tree = ast.parse(hunk.new)
    except (SyntaxError, ValueError, RecursionError):
        return
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, *FUNCTION)) and ast.get_docstring(node, clean=False):
            expr = node.body[0]
            for line in range(expr.lineno + 1, expr.end_lineno):
                if line in hunk.added:
                    yield (hunk.file_id, line)
