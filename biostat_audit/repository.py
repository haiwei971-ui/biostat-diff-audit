"""Build a bounded diff between two commits in a trusted local repository."""
import os
import re
import subprocess
from pathlib import Path
from threading import Timer

from .patch import LIMIT, LINE_LIMIT


def _git(repo, *args, limit=LIMIT):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1",
               GIT_ALLOW_PROTOCOL="", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    cmd = ["git", "--no-pager", "-C", str(repo), "-c", "core.fsmonitor=false",
           "-c", "core.quotePath=true", *args]
    with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, env=env) as proc:
        timer = Timer(30, proc.kill)
        timer.start()
        try:
            data = proc.stdout.read(limit + 1)
            if len(data) > limit:
                proc.kill()
                raise ValueError("Git output too large")
            if proc.wait() != 0:
                raise ValueError("Git command failed")
            return data
        finally:
            timer.cancel()


def diff_commits(repo, base, head="HEAD", *, whole_file=False, unified_only=False):
    repo = Path(repo).resolve(strict=True)
    if not (repo / ".git").exists():
        raise ValueError("Expected a repository root")

    def resolve(ref):
        if not ref or ref.startswith("-") or any(c.isspace() for c in ref):
            raise ValueError("Invalid ref")
        sha = _git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}", limit=128)
        sha = sha.decode("ascii").strip()
        if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", sha):
            raise ValueError("Unresolved commit")
        return sha

    a, b = resolve(base), resolve(head)
    # Request at least the parser's entire line budget on either side. If
    # Git could omit any text, the diff already exceeds the input limit.
    if whole_file and unified_only:
        raise ValueError("Conflicting diff context")
    context = (f"--unified={LINE_LIMIT}",) if whole_file else ("-W", "--unified=3")
    if unified_only:
        context = ("--unified=3",)
    raw = _git(repo, "diff", *context, "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames",
               "--src-prefix=a/", "--dst-prefix=b/", a, b, "--")
    if not raw:
        raise ValueError("No changes between commits")
    comparison = dict(base_commit=a, head_commit=b, function_context=not (whole_file or unified_only))
    if whole_file:
        comparison["whole_file"] = True
    return raw, comparison


def committed_blob(repo, revision, label):
    """Read a bounded blob from the pinned tree without consulting the worktree."""
    if (not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", revision)
            or not label.isprintable() or any(x in ("", ".", "..") for x in label.split("/"))):
        raise ValueError("Invalid committed file")
    return _git(repo, "--no-replace-objects", "cat-file", "blob", revision + ":" + label)
