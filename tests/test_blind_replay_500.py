"""Only synthetic labels and counts. No held-out predictions or human ballots in CI."""
import unittest

from evaluation.blind500 import LOCK, manifest, metrics
from evaluation.blind_labels import measure, reconcile
from evaluation.replay_git import git_replay


def submission(role, label="review", rule="BSA-11"):
    return dict(complete=True, manifest=LOCK, role=role, reviewer="person-" + role,
                decisions=[dict(token=role, label=label, rule=rule, reason="test", seconds=5)])


class BlindRound(unittest.TestCase):
    def setUp(self):
        self.key = {r: {r: "patch"} for r in "ABC"}

    def test_manifest(self):
        self.assertEqual(len(manifest()), 500)

    def test_git_final_newline_only(self):
        before = b"x <- 2"
        report, = git_replay([(before, before + b"\n")], exact_bytes=True)
        self.assertEqual(report["parsed_hunks"], 1)
        self.assertEqual(report["observations"], [])

    def test_uncertainty(self):
        result = measure([("p", "needs_context", "review")], 10)
        self.assertEqual(result["counts"]["excluded"], 1)
        self.assertEqual(result["rates"], dict(fnr=None, fpr=None))
        self.assertEqual(result["cluster_bootstrap"]["fnr"]["valid"], 0)

    def test_denominators(self):
        result = measure([("p", "review", "review"), ("q", "review", "needs_context"),
                          ("q", "no_signal", "review"), ("q", "no_signal", "no_signal"),
                          ("q", "no_signal", "needs_context")], 50)
        self.assertEqual(result["rates"], dict(fnr=0.5, fpr=1/3))
        self.assertEqual(result["counts"]["context_on_positive"], 1)
        self.assertEqual(result["counts"]["context_only"], 2)

    def test_disputes(self):
        a, b = submission("A"), submission("B", rule="BSA-12")
        stats, labels, tokens = reconcile(self.key, a, b)
        self.assertEqual(stats["initial_label_matches"], 1)
        self.assertEqual((labels, tokens), (None, ["C"]))
        c = submission("C", "no_signal", "")
        stats, labels, _ = reconcile(self.key, a, b, c)
        self.assertEqual(labels["patch"], ("no_signal", ""))
        c["decisions"][0]["reason"] = "different evidence"
        self.assertNotEqual(stats["label_lock"], reconcile(self.key, a, b, c)[0]["label_lock"])
        c["decisions"].clear()
        with self.assertRaises(ValueError):
            reconcile(self.key, a, b, c)

    def test_fail_closed(self):
        a, b = submission("A"), submission("B")
        self.assertEqual(reconcile(self.key, a, b)[0]["disputed"], 0)
        for changes in (dict(reviewer=" Person-a "), dict(complete=False), dict(manifest="bad"),
                        dict(role="A"), dict(decisions=[]), dict(decisions=b["decisions"] * 2)):
            with self.assertRaises(ValueError):
                reconcile(self.key, a, {**b, **changes})
        for changes in (dict(rule=""), dict(label="no_signal"), dict(seconds=True),
                        dict(token="A"), dict(reason=" "), dict(rule="BSA-04")):
            with self.assertRaises(ValueError):
                reconcile(self.key, a, {**b, "decisions": [{**b["decisions"][0], **changes}]})
        with self.assertRaises(ValueError):
            reconcile(self.key, a, b, submission("C"))

    def test_multiplicity_and_wording(self):
        obs = dict(rule="BSA-13", status="review", old_line=7, new_line=7)
        def report(n, text):
            return dict(status="review", needs_context=False, hunks=1, parsed_hunks=1,
                        decisions=[obs] * n, observations=[dict(obs, summary=text)] * n, caller_checks=0)
        result = metrics([dict(id="a", original=report(1, "a"), expanded=report(2, "a")),
                          dict(id="b", original=report(1, "b"), expanded=report(1, "c"))], "original")
        self.assertEqual(result["matches"]["all decisions and lines"], 1)
        self.assertEqual(result["matched_items"], 2)
        self.assertEqual(result["strict_only_items"], 1)
        self.assertEqual(result["full_matches"], 0)
