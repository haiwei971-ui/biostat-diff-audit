"""Extract facts from Python syntax trees without importing candidate code."""
import ast
import textwrap
import warnings

from .inference import DATASET_NAMES, is_denominator_name, is_population_flag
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


def _path_parts(node, aliases):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left = _path_parts(node.left, aliases)
        right = _path_parts(node.right, aliases)
        if left is not None and right is not None:
            return left + right
        return None
    if isinstance(node, ast.Call) and not node.keywords and len(node.args) >= 1:
        func_name = ast.unparse(node.func)
        root, dot, rest = func_name.partition(".")
        resolved = aliases.get(root, root) + dot + rest
        if resolved in ("pathlib.Path", "Path", "pathlib.PurePosixPath", "PurePosixPath"):
            parts = []
            for item in node.args:
                seg = literal(item)
                if not isinstance(seg, str):
                    return None
                parts.append(seg)
            return parts
    return None


def path_arg(node, aliases):
    if node is None:
        return None
    direct = literal(node)
    if isinstance(direct, str):
        return path_value(direct)
    if isinstance(node, ast.Call) or isinstance(node, ast.BinOp):
        parts = _path_parts(node, aliases)
        if parts:
            if any(p.startswith(("/", "~", "$")) for p in parts[1:]):
                return None
            return path_value("/".join(parts))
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


def unpacked(call):
    return any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords)


def generator(call, family):
    node = arg(call, "seed", 0)
    if len(call.args) + len(call.keywords) > 1 or any(k.arg != "seed" for k in call.keywords):
        return None
    if node is None or isinstance(node, ast.Constant) and node.value is None:
        return (family, "unseeded")
    n = literal(node)
    if type(n) is int and n >= 0 and (family != "RandomState" or n < 2**32):
        return (family, n)
    return None


def column(node, frames):
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id in frames:
        field = literal(node.slice)
        if isinstance(field, str):
            return node.value.id, field
    return None


def denominator(node, frames):
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute):
        obj = node.value.value
        if (node.value.attr == "shape" and type(literal(node.slice)) is int and literal(node.slice) == 0
                and isinstance(obj, ast.Name) and obj.id in frames):
            return ("rows", obj.id)
    if not isinstance(node, ast.Call) or unpacked(node):
        return None
    if isinstance(node.func, ast.Name) and node.func.id == "len" and len(node.args) == 1 and not node.keywords:
        obj = node.args[0]
        if isinstance(obj, ast.Name) and obj.id in frames:
            return ("rows", obj.id)
        if (isinstance(obj, ast.Call) and isinstance(obj.func, ast.Attribute)
                and obj.func.attr == "unique" and not obj.args and not obj.keywords):
            field = column(obj.func.value, frames)
            if field:
                return ("unique", *field, False)
    if isinstance(node.func, ast.Attribute) and node.func.attr == "nunique":
        field = column(node.func.value, frames)
        drop = literal(arg(node, "dropna", 0), True)
        if (field and type(drop) is bool and len(node.args) + len(node.keywords) <= 1
                and all(k.arg == "dropna" for k in node.keywords)):
            return ("unique", *field, drop)
    if isinstance(node.func, ast.Attribute) and node.func.attr == "count":
        field = column(node.func.value, frames)
        if field and not node.args and not node.keywords:
            return ("non_null", *field)
    return None


CARDINALITY = {
    "1:1": 3, "one_to_one": 3, "1:m": 1, "one_to_many": 1,
    "m:1": 2, "many_to_one": 2, "m:m": 0, "many_to_many": 0, None: 0,
}


def merge_policy(call, module):
    # Track only explicit key joins. Infer neither index semantics nor implicit common columns.
    offset = 1 if module else 0
    if len(call.args) > offset + 3 or any(arg(call, k) is not None for k in
                                        ("left_index", "right_index", "left_on", "right_on")):
        return None
    keys = arg(call, "on", 2 + offset)
    names = tuple(literal(n) for n in keys.elts) if isinstance(keys, ast.List) else (literal(keys),)
    how = literal(arg(call, "how", 1 + offset), "inner")
    validate = arg(call, "validate")
    if validate is not None and not isinstance(validate, ast.Constant):
        return None
    check = CARDINALITY.get(literal(validate))
    if (not names or not all(isinstance(s, str) for s in names) or len(set(names)) != len(names)
            or how not in ("inner", "left", "right", "outer", "left_anti", "right_anti")
            or check is None):
        return None
    return (frozenset(names), how, check)


def _numeric_fill(value_node):
    sign = 1
    if isinstance(value_node, ast.UnaryOp) and isinstance(value_node.op, (ast.USub, ast.UAdd)):
        sign = -1 if isinstance(value_node.op, ast.USub) else 1
        value_node = value_node.operand
    n = literal(value_node)
    if type(n) in (int, float) and number(str(n)) is not None:
        return sign * n
    return None


def fill_policy(call, method, used):
    inplace = literal(arg(call, "inplace"), False)
    if type(inplace) is not bool or inplace:
        return None  # Chained assignment depends on pandas version.
    if not used:
        return "inactive"
    limit = arg(call, "limit")
    if limit is not None and (type(literal(limit)) is not int or literal(limit) < 1):
        return None
    allowed = {"limit", "inplace"}
    if method == "fillna":
        allowed.add("value")
    if any(k.arg not in allowed for k in call.keywords):
        return None
    if method != "fillna":
        return (method, literal(limit)) if not call.args else None
    if len(call.args) + sum(k.arg == "value" for k in call.keywords) != 1:
        return None
    num = _numeric_fill(arg(call, "value", 0))
    return (method, num, literal(limit)) if num is not None else None


def parse_fragment(source):
    try:
        return ast.parse(textwrap.dedent(source))
    except IndentationError:
        # A column-zero comment can prevent dedenting an otherwise complete function body.
        # Only retry when the tokenizer confirms there are no multiline strings.
        import io
        import tokenize
        try:
            tokens = tokenize.generate_tokens(io.StringIO(source).readline)
            if any(t.type == tokenize.STRING and t.start[0] != t.end[0] for t in tokens):
                raise SyntaxError("unsupported indentation")
        except tokenize.TokenError as exc:
            raise SyntaxError("partial fragment") from exc
        lines = ["" if s.lstrip().startswith("#") else s for s in source.split("\n")]
        return ast.parse(textwrap.dedent("\n".join(lines)))


def extract(source, first, frames, denominators, columns, preset=None):
    if not source.strip():
        return []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = parse_fragment(source)
    aliases = {"np": "numpy", "pd": "pandas"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for n in node.names:
                aliases[n.asname or n.name.split('.')[0]] = n.name if n.asname else n.name.split('.')[0]
        elif isinstance(node, ast.ImportFrom) and node.module:
            for n in node.names:
                aliases[n.asname or n.name] = node.module + "." + n.name
    facts = []
    # Name inference: frames assigned from readers/DataFrame constructors or
    # carrying conventional dataset names join the configured frame hints.
    inferred = set(frames) | DATASET_NAMES
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            lhs = node.targets[0] if isinstance(node, ast.Assign) else node.target
            if isinstance(lhs, ast.Name) and isinstance(node.value, ast.Call):
                called = ast.unparse(node.value.func)
                root, dot, rest = called.partition(".")
                called = aliases.get(root, root) + dot + rest
                if called.rsplit(".", 1)[-1] in ("read_csv", "read_parquet", "read_sas",
                                                 "read_excel", "read_table", "DataFrame",
                                                 "read_xport", "read_sas7bdat"):
                    inferred.add(lhs.id)
    frames = tuple(sorted(inferred))

    def visit(node, parent=None, scope=(), target=""):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            scope = (*scope, node.name)
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            lhs = node.targets[0] if isinstance(node, ast.Assign) else node.target
            target = ast.dump(lhs)
            if isinstance(lhs, ast.Name) and node.value is not None and (
                    lhs.id in denominators or is_denominator_name(lhs.id)):
                value = denominator(node.value, frames)
                # Inferred targets only count when the value looks like a
                # count; explicit policy targets keep the unresolved signal.
                if value is not None or lhs.id in denominators:
                    facts.append(Fact("BSA-12", (*scope, target), value,
                                      first + node.lineno - 1, first + node.end_lineno - 1))
        if isinstance(node, ast.Call):
            def add(rule, key, value):
                if unpacked(node):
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
            elif name in ("numpy.random.default_rng", "numpy.random.RandomState"):
                add("BSA-08", (), generator(node, name.rsplit(".", 1)[1]))
            elif name in ("default_rng", "RandomState"):
                add("BSA-08", (), None)
            elif name == "pandas.merge" or isinstance(func, ast.Attribute) and func.attr == "merge":
                module = name == "pandas.merge"
                left = arg(node, "left", 0) if module else func.value
                right = arg(node, "right", 1 if module else 0)
                if isinstance(left, ast.Name) and isinstance(right, ast.Name):
                    add("BSA-13", (left.id, right.id), merge_policy(node, module))
                else:
                    add("BSA-13", (), None)
            elif isinstance(func, ast.Attribute) and func.attr in ("fillna", "ffill", "bfill"):
                field = column(func.value, frames)
                if field and (field[1] in columns or is_population_flag(field[1])):
                    add("BSA-15", field, fill_policy(node, func.attr, not isinstance(parent, ast.Expr)))
                elif (func.attr == "fillna" and isinstance(func.value, ast.Name)
                      and func.value.id in frames):
                    val = arg(node, "value", 0)
                    used = not isinstance(parent, ast.Expr)
                    inplace = literal(arg(node, "inplace"), False)
                    limit = arg(node, "limit")
                    limit_ok = limit is None or (type(literal(limit)) is int and literal(limit) >= 1)
                    if isinstance(val, ast.Dict):
                        for k_node, v_node in zip(val.keys, val.values):
                            col = literal(k_node)
                            if isinstance(col, str) and (col in columns or is_population_flag(col)):
                                if not used and inplace is False:
                                    pol = "inactive"
                                elif type(inplace) is not bool or inplace or not limit_ok:
                                    pol = None
                                else:
                                    num = _numeric_fill(v_node)
                                    pol = ("fillna", num, literal(limit)) if num is not None else None
                                add("BSA-15", (func.value.id, col), pol)
            elif preset == "cdisc" and name in ("pandas.read_sas", "pandas.read_parquet",
                                                "pyreadstat.read_sas7bdat", "pyreadstat.read_xport"):
                keyword = {"pandas.read_sas": "filepath_or_buffer", "pandas.read_parquet": "path"}.get(
                    name, "filename_path")
                path = path_arg(arg(node, keyword, 0), aliases)
                add("BSA-09", (), (name, path) if path else None)
            elif preset == "cdisc" and name in ("read_sas", "read_parquet", "read_xport", "read_sas7bdat"):
                add("BSA-09", (), None)
            elif name == "pandas.read_csv":
                add("BSA-09", (), path_arg(arg(node, "filepath_or_buffer", 0), aliases))
            elif isinstance(func, ast.Attribute) and func.attr in ("to_csv", "to_parquet"):
                kw = "path_or_buf" if func.attr == "to_csv" else "path"
                dest = arg(node, kw, 0)
                if dest is not None:
                    add("BSA-10", (func.attr,), path_arg(dest, aliases))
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
