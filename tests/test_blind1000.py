"""Use artificial ballots and outcomes to test the locked 1,000-patch design."""
import copy
import unittest

from evaluation.blind1000 import LOCK, interval, manifest, validate
from evaluation.human1000 import measure, reconcile


def vote(role, rule="BSA-03"):
    item = dict(token=role, label="review", rule=rule, seconds=20, reason="test only")
    return dict(role=role, reviewer=role, complete=True, manifest=LOCK, decisions=[item])


class HoldoutSeven(unittest.TestCase):
    def test_selection(self):
        cases = manifest()
        self.assertEqual(len(cases), 1000)
        previous = [{"repo":"other"}]*980
        for k in ("sha", "body_sha256", "patch_sha256"):
            altered = list(cases)
            altered[1] = {**altered[1], k: altered[0][k]}
            with self.assertRaises(ValueError):
                validate(altered, previous)
        with self.assertRaises(ValueError):
            validate(cases, [cases[0]]*980)

    def test_denominators(self):
        result = measure([("a","review","review",0), ("a","review","needs_context",1),
                          ("b","no_signal","no_signal",1), ("b","no_signal","review",0),
                          ("c","needs_context","review",0), ("c","review","review",0)], 50)
        self.assertEqual(result["rates"], dict(precision=2/3, recall=2/3, f1=2/3, fnr=1/3, fpr=1/2))
        self.assertEqual(result["counts"]["excluded"],1)
        self.assertEqual(result["counts"]["pending_files"],2)
        self.assertEqual(result["counts"]["context_on_positive"],1)
        self.assertEqual(result["cluster_bootstrap"]["f1"]["draws"],50)

    def test_empty_denominators(self):
        result = measure([("a","needs_context","review",0)], 10)
        self.assertTrue(all(v is None for v in result["rates"].values()))
        self.assertEqual(result["cluster_bootstrap"]["f1"]["valid"], 0)

    def test_pending_checks_are_a_separate_endpoint(self):
        ref = dict(observations=[], pending=[], hunks=2, parsed_hunks=2)
        r = dict(original={**ref, "pending":[{"caller_verified":False}]}, expanded=ref)
        out = interval([dict(repo="one")], [r], "original", 20)
        self.assertEqual(out["full"]["percentile95"], [1,1])
        self.assertEqual(out["with_checks"]["percentile95"], [0,0])
        self.assertEqual(out["active"]["valid"], 0)

    def test_vote_rules_and_lock(self):
        key = {s:{s:"p"} for s in "ABC"}
        a, b, c = vote("A"), vote("B","BSA-11"), vote("C")
        stats, labels, need = reconcile(key,a,b)
        self.assertIsNone(labels)
        self.assertEqual(need, ["C"])
        self.assertEqual(stats["initial_label_matches"], 1)
        locked = reconcile(key,a,b,c)[0]["label_lock"]
        d = copy.deepcopy(c)
        d["decisions"][0]["reason"] = "reconsidered"
        self.assertNotEqual(locked, reconcile(key,a,b,d)[0]["label_lock"])
        for invalid in [dict(complete=False),dict(manifest="other"),dict(reviewer=" a "),
                        dict(decisions=[]), dict(decisions=b["decisions"]*2)]:
            with self.assertRaises(ValueError):
                reconcile(key,a,{**b,**invalid})
