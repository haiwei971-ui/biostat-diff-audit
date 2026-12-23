"""Extract facts from Python syntax trees without importing candidate code."""
import ast
import textwrap
import warnings

from .model import Fact, number, path_value


def arg(call, name, pos=None):
    for kw in call.keywords:
        if kw.arg == name:
            return kw.value
    if pos is not None and pos < len(call.args):
        return call.args[pos]
    return None


def literal(node, default=None):
    if node is None:
        return default
    if isinstance(node, ast.Constant):
        return node.value
    return None


def tolerance(node):
    if node is None:
        return "default"
    n = literal(node)
    return number(str(n)) if type(n) in (float, int) else None


def drop_policy(call, used):
    axis = literal(arg(call, "axis", 0), 0)
    inplace = literal(arg(call, "inplace"), False)
    if axis in (1, "columns") or (not used and inplace is False):
        return "inactive"
    if axis not in (0, "index") or type(inplace) is not bool:
        return None
    how = literal(arg(call, "how"), "any")
    if how not in ("any", "all") or arg(call, "thresh") is not None:
        return None
    subset = arg(call, "subset")
    if subset is None or isinstance(subset, ast.Constant) and subset.value is None:
        return (how, "*")
    fields = subset.elts if isinstance(subset, (ast.List, ast.Tuple)) else [subset]
    names = [literal(v) for v in fields]
    if not names or not all(isinstance(v, str) for v in names):
        return None
    return (how, frozenset(names))


def extract(source, first, frames):
    if not source.strip():
        return []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = ast.parse(textwrap.dedent(source))
    aliases = {"np": "numpy", "pd": "pandas"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for n in node.names:
                aliases[n.asname or n.name.split('.')[0]] = n.name if n.asname else n.name.split('.')[0]
        elif isinstance(node, ast.ImportFrom) and node.module:
            for n in node.names:
                aliases[n.asname or n.name] = node.module + "." + n.name
    facts = []

    def visit(node, parent=None, scope=(), target=""):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            scope = (*scope, node.name)
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            target = ast.dump(node.targets[0] if isinstance(node, ast.Assign) else node.target)
        if isinstance(node, ast.Call):
            def add(rule, key, value):
                if any(isinstance(z, ast.Starred) for z in node.args) or any(k.arg is None for k in node.keywords):
                    value = None
                facts.append(Fact(rule, (*scope, target, *key), value,
                                  first + node.lineno - 1, first + node.end_lineno - 1))
            func = node.func
            name = ast.unparse(func)
            root, dot, rest = name.partition(".")
            name = aliases.get(root, root) + dot + rest
            if name == "numpy.testing.assert_allclose":
                actual, desired = arg(node, "actual", 0), arg(node, "desired", 1)
                if actual is None or desired is None:
                    add("BSA-04", (), None)
                else:
                    limits = tuple(tolerance(arg(node, k, i)) for k, i in (("rtol", 2), ("atol", 3)))
                    add("BSA-04", (ast.dump(actual), ast.dump(desired)), None if None in limits else limits)
            elif name == "pandas.read_csv":
                add("BSA-09", (), path_value(literal(arg(node, "filepath_or_buffer", 0))))
            elif isinstance(func, ast.Attribute) and func.attr == "dropna":
                receiver = ast.unparse(func.value)
                policy = drop_policy(node, not isinstance(parent, ast.Expr))
                if receiver not in frames and policy != "inactive":
                    policy = None
                add("BSA-06", (receiver,), policy)
            elif name.endswith((".assert_allclose", ".read_csv")) or name in ("read_csv", "assert_allclose"):
                add("BSA-04" if name.endswith("assert_allclose") else "BSA-09", (), None)
        for child in ast.iter_child_nodes(node):
            visit(child, node, scope, target)

    visit(tree)
    return facts
