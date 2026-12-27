"""Check immutable sample selection, split accounting and the first external run."""
from collections import Counter
import unittest

from evaluation.external import HERE, digest, groups, manifest, read, summarize


class ExternalReplay(unittest.TestCase):
    def setUp(self):
        self.path = HERE / "external-results.json"
        self.rows = read(self.path)
        self.splits = groups(self.rows)

    def test_lock_and_separation(self):
        previous = read(HERE / "pharmaverse.json") + read(HERE / "public.json")
        held = manifest()
        self.assertEqual(len(held), 50)
        for key in ("repo", "sha", "patch_sha256"):
            self.assertTrue({c[key] for c in previous}.isdisjoint(c[key] for c in held))
        self.assertEqual(len({c["sha"] for c in held}), 50)
        self.assertEqual(len({c["patch_sha256"] for c in held}), 50)
        self.assertEqual(sorted(Counter(c["repo"] for c in held).values()), [10]*5)
        self.assertTrue(all(c["file"].startswith("R/") for c in held[:30]))
        self.assertTrue(all(c["file"].startswith("tests/") for c in held[30:]))
        self.assertEqual(len(self.rows), 70)
        self.assertEqual(len({r["id"] for r in self.rows}), 70)
        self.assertEqual(self.splits["combined"][20:], self.splits["external"][:30])
        self.assertEqual(digest(self.path.read_bytes()),
                         "7629da8328af3b475a904eb3bae679f4ec3d299a22f19f4e2083653558a152f0")

    def test_observation_lists_and_windows(self):
        development = self.splits["development"]
        for before, row in zip(read(HERE / "pharmaverse-coverage.json"), development, strict=True):
            for mode in ("original", "expanded"):
                self.assertEqual(row[mode], {k: before[mode][k] for k in row[mode]})
        self.assertEqual([r["id"] for r in self.rows if r["windows"]], ["pharmaverse-11"])
        self.assertEqual(development[10]["windows"], [[21, 7], [22, 3]])
        for r in self.rows:
            if not r["windows"]:
                self.assertEqual(r["original"], r["assisted"])
            for mode in ("original", "assisted", "expanded"):
                rec = r[mode]
                statuses = {x["status"] for x in rec["decisions"]}
                self.assertEqual(rec["needs_context"], "needs_context" in statuses)
                self.assertEqual(rec["status"], "review" if "review" in statuses
                                 else "needs_context" if statuses else "no_signal")

    def test_denominators_and_published_counts(self):
        # Total, parsed files, parsed hunks, hunks, four agreement levels, assisted exact.
        expected = {
            "development": (20, 20, 121, 121, 20, 20, 20, 19, 20),
            "added": (30, 18, 60, 73, 21, 21, 30, 18, 18),
            "combined": (50, 38, 181, 194, 41, 41, 50, 37, 38),
            "external": (50, 34, 88, 107, 37, 37, 47, 32, 32),
        }
        for group, rows in self.splits.items():
            s = summarize(rows, "original")
            assisted = summarize(rows, "assisted")
            n = len(rows)
            self.assertEqual((n, s["complete"], s["parsed"], s["hunks"],
                              *(n-len(d) for d in s["differences"].values()),
                              n-len(assisted["differences"]["all decisions and lines"])), expected[group])
        external = self.splits["external"]
        self.assertEqual(summarize(external, "expanded")["complete"], 47)
        self.assertEqual(summarize(external, "original")["differences"]["review rules and lines"],
                         ["external-33", "external-35", "external-48"])

    def test_second_lock_and_disjoint_projects(self):
        previous = manifest() + read(HERE / "pharmaverse.json") + read(HERE / "public.json")
        held = manifest(True)
        for key in ("repo", "sha", "patch_sha256"):
            self.assertTrue({c[key] for c in previous}.isdisjoint(c[key] for c in held))
        self.assertEqual(len({c["sha"] for c in held}), 50)
        self.assertEqual(len({c["patch_sha256"] for c in held}), 50)
        self.assertEqual(sorted(Counter(c["repo"] for c in held).values()), [10]*5)
        self.assertEqual(sorted(Counter(c["repo"] for c in held if c["file"].startswith("R/")).values()), [6]*5)
        self.assertEqual(sorted(Counter(c["repo"] for c in held if c["file"].startswith("tests/")).values()), [4]*5)

    def test_regression_keeps_failed_inputs_and_first_run(self):
        from evaluation.external import reference
        rows = reference()
        first = self.splits["external"]
        self.assertEqual([r["expanded_sha256"] for r in rows], [r["expanded_sha256"] for r in first])
        for mode, expected in (("original", [43, 42, 47, 41]), ("assisted", [43, 43, 48, 42])):
            result = summarize(rows, mode)
            self.assertEqual((result["complete"], result["parsed"], result["hunks"]), (47, 104, 107))
            self.assertEqual([50-len(v) for v in result["differences"].values()], expected)
        self.assertEqual(first[34]["original"]["status"], "no_signal")
        self.assertEqual(rows[34]["original"]["status"], "review")
        self.assertEqual(rows[34]["assisted"], rows[34]["expanded"])
        self.assertEqual(rows[34]["windows"], [[1, 1]])
        for index, old, new in [(4, 19, None), (5, None, 19), (31, 93, None)]:
            for mode in ("original", "assisted", "expanded"):
                report = rows[index-1][mode]
                self.assertLess(report["parsed_hunks"], report["hunks"])
                self.assertEqual(report["decisions"], [dict(rule="coverage", status="needs_context",
                                                            old_line=old, new_line=new)])

    def test_second_holdout_first_score(self):
        rows = read(HERE / "holdout2-results.json")
        self.assertEqual([r["id"] for r in rows], [case["id"] for case in manifest(True)])
        self.assertEqual(digest((HERE / "holdout2-results.json").read_bytes()),
                         "43bce309252191ec0f0d4c2ce74ad684f822b83c2db0dda93f16c5273f7e0c1d")
        self.assertEqual(digest((HERE / "external-regression.json").read_bytes()),
                         "1de487ab0fcfbf06282f24fc0fd171e363088f73c3996f87e5663b982ad7fd34")
        short = summarize(rows, "original")
        full = summarize(rows, "expanded")
        self.assertEqual((short["complete"], short["parsed"], short["hunks"]), (34, 174, 206))
        self.assertEqual((full["complete"], short["review"], full["review"]), (50, 8, 10))
        self.assertEqual([50-len(diffs) for diffs in short["differences"].values()], [36, 35, 48, 33])
        self.assertEqual(short["differences"]["review rules and lines"], ["holdout2-47", "holdout2-50"])
        self.assertTrue(all(r["assisted"] == r["original"] and not r["windows"] for r in rows))
        for index in (47, 50):
            row = rows[index-1]
            self.assertEqual(row["original"]["decisions"][0]["rule"], "coverage")
            self.assertTrue(row["original"]["needs_context"])
            first = row["expanded"]["decisions"][0]
            self.assertEqual((first["rule"], first["status"], first["new_line"]), ("BSA-02", "review", 1))
        self.assertEqual(rows[49]["original"]["status"], "review")

    def test_second_holdout_regression(self):
        from evaluation.external import reference
        rows = reference(True)
        prior = read(HERE / "holdout2-results.json")
        self.assertEqual(digest((HERE / "holdout2-regression.json").read_bytes()),
                         "e95c53ffdea6d165cf4f83fcc9438153be9e8c3e63fe1bc2141bfd663f623def")
        for row, old in zip(rows, prior, strict=True):
            self.assertEqual(row["expanded"], old["expanded"])
            self.assertEqual(row["expanded_sha256"], old["expanded_sha256"])
        for mode, expected in (("original", [49, 49, 50, 48]), ("assisted", [50]*4)):
            result = summarize(rows, mode)
            self.assertEqual((result["complete"], result["parsed"], result["hunks"]), (50, 206, 206))
            self.assertEqual([50-len(d) for d in result["differences"].values()], expected)
        self.assertEqual([r["id"] for r in rows if r["windows"]], ["holdout2-03", "holdout2-34"])
        for index in (47, 50):
            self.assertEqual(rows[index-1]["original"]["decisions"], rows[index-1]["expanded"]["decisions"])

    def test_third_project_lock(self):
        previous = manifest() + manifest(True) + read(HERE / "pharmaverse.json") + read(HERE / "public.json")
        cases = manifest(holdout3=True)
        for key in ("repo", "sha", "patch_sha256"):
            self.assertTrue({r[key] for r in previous}.isdisjoint(r[key] for r in cases))
        self.assertEqual(len(cases), 50)
        self.assertEqual(len({r["sha"] for r in cases}), 50)
        self.assertEqual(len({r["patch_sha256"] for r in cases}), 50)
        for prefix, count in (("R/", 6), ("tests/", 4)):
            counts = Counter(r["repo"] for r in cases if r["file"].startswith(prefix))
            self.assertEqual(sorted(counts.values()), [count]*5)
        with self.assertRaises(ValueError):
            manifest(True, holdout3=True)

    def test_third_holdout_first_score(self):
        rows = read(HERE / "holdout3-results.json")
        self.assertEqual([r["id"] for r in rows], [case["id"] for case in manifest(holdout3=True)])
        self.assertEqual(digest((HERE / "holdout3-results.json").read_bytes()),
                         "98e322290333da085228ad51ba2d775ad6d5829256dfb5ae812647d8cb7d60f5")
        short, full = (summarize(rows, key) for key in ("original", "expanded"))
        self.assertEqual((short["complete"], short["parsed"], short["hunks"]), (33, 88, 116))
        self.assertEqual((full["complete"], short["review"], full["review"]), (50, 11, 11))
        self.assertEqual([50-len(d) for d in short["differences"].values()], [35, 35, 50, 31])
        self.assertEqual((short["context"], full["context"]), (23, 8))
        self.assertTrue(all(r["assisted"] == r["original"] and not r["windows"] for r in rows))
        self.assertEqual(sum(r["expanded"]["status"] != "review" for r in rows), 44)
        complete = [r for r in rows if r["original"]["parsed_hunks"] == r["original"]["hunks"]]
        self.assertEqual([r["id"] for r in complete if r["original"]["decisions"] != r["expanded"]["decisions"]],
                         ["holdout3-08", "holdout3-12"])
        self.assertEqual(rows[37]["original"]["decisions"][0]["rule"], "coverage")
        self.assertEqual(Counter(d["rule"] for d in rows[37]["expanded"]["decisions"]),
                         {"BSA-17": 4, "BSA-18": 4, "BSA-19": 4})
        self.assertTrue(all(d["status"] == "needs_context" for d in rows[37]["expanded"]["decisions"]))

    def test_third_project_breakdown(self):
        rows = read(HERE / "holdout3-results.json")
        self.assertEqual([r["id"] for r in rows], [case["id"] for case in manifest(holdout3=True)])
        cases = manifest(holdout3=True)
        expected = {
            "pharmaverse/teal": (11, 18, 6, 7, 6),
            "tidymodels/parsnip": (32, 38, 8, 7, 6),
            "easystats/insight": (12, 15, 7, 8, 7),
            "tidymodels/workflows": (7, 11, 6, 6, 6),
            "easystats/effectsize": (26, 34, 6, 7, 6),
        }
        for repo, values in expected.items():
            subset = [r for c, r in zip(cases, rows, strict=True) if c["repo"] == repo]
            s = summarize(subset, "original")
            d = s["differences"]
            self.assertEqual((s["parsed"], s["hunks"], s["complete"], 10-len(d["status"]),
                              10-len(d["all decisions and lines"])), values)

    def test_third_holdout_regression(self):
        from evaluation.external import reference
        rows = reference(holdout3=True)
        prior = read(HERE / "holdout3-results.json")
        self.assertEqual(digest((HERE / "holdout3-regression.json").read_bytes()),
                         "1f3cfeb85f8ccaa4d19edb9326b090bdebe7aa0dadb08dd47a45e6543e4e0d07")
        for row, old in zip(rows, prior, strict=True):
            self.assertEqual(row["expanded"], old["expanded"])
            self.assertEqual(row["expanded_sha256"], old["expanded_sha256"])
            # No context requests disappear except for the seven verified call sites.
            short = [d for d in row["original"]["decisions"] if d["rule"] != "scope"]
            self.assertEqual(short, row["expanded"]["decisions"])
            self.assertEqual(row["assisted"]["decisions"], row["expanded"]["decisions"])
        self.assertEqual([(r["id"], r["windows"]) for r in rows if r["windows"]],
                         [("holdout3-08", [[1, 6], [2, 6], [3, 6]]), ("holdout3-12", [[1, 5], [2, 5]]),
                          ("holdout3-47", [[1, 2], [7, 4]])])
        for mode, expected in (("original", [48, 48, 50, 47]), ("assisted", [50]*4)):
            result = summarize(rows, mode)
            self.assertEqual((result["complete"], result["parsed"], result["hunks"]), (50, 116, 116))
            self.assertEqual([50-len(d) for d in result["differences"].values()], expected)

    def test_fourth_project_lock(self):
        previous = (manifest() + manifest(True) + manifest(holdout3=True)
                    + read(HERE / "pharmaverse.json") + read(HERE / "public.json"))
        cases = manifest(holdout4=True)
        self.assertEqual([r["id"] for r in cases], [f"holdout4-{i:03d}" for i in range(1, 101)])
        for key in ("repo", "sha", "patch_sha256"):
            values = {r[key] for r in cases}
            self.assertTrue(values.isdisjoint(r[key] for r in previous))
            self.assertEqual(len(values), 10 if key == "repo" else 100)
        self.assertEqual(len({(r["repo"], r["file"]) for r in cases}), 87)
        for subset, prefix, count in ((cases[:60], "R/", 6), (cases[60:], "tests/", 4)):
            counts = Counter(r["repo"] for r in subset if r["file"].startswith(prefix))
            self.assertEqual(sorted(counts.values()), [count]*10)
        with self.assertRaises(ValueError):
            manifest(holdout3=True, holdout4=True)

    def test_fourth_holdout_first_score(self):
        rows = read(HERE / "holdout4-results.json")
        self.assertEqual([r["id"] for r in rows], [case["id"] for case in manifest(holdout4=True)])
        self.assertEqual(digest((HERE / "holdout4-results.json").read_bytes()),
                         "aebc7e400805a5f1d274d0d585e5ad21def8941ff5fd8fa39d28fc05d1a3667c")
        self.assertTrue(all(r["original"] == r["assisted"] and not r["windows"] for r in rows))
        short, full = (summarize(rows, k) for k in ("original", "expanded"))
        self.assertEqual((short["complete"], short["parsed"], short["hunks"]), (70, 146, 188))
        self.assertEqual((full["complete"], short["context"], full["context"]), (100, 34, 7))
        self.assertEqual([100-len(d) for d in short["differences"].values()], [71, 71, 98, 69])
        complete = [r for r in rows if r["original"]["parsed_hunks"] == r["original"]["hunks"]]
        self.assertEqual(summarize(complete, "original")["differences"]["all decisions and lines"],
                         ["holdout4-003"])
        self.assertEqual((rows[2]["original"]["decisions"][1]["old_line"],
                          rows[2]["expanded"]["decisions"][0]["old_line"]), (None, 375))

    def test_fourth_holdout_review_denominators(self):
        rows = read(HERE / "holdout4-results.json")
        def reviews(r, key):
            return [d for d in r[key]["decisions"] if d["status"] == "review"]
        empty = identical = 0
        missing = {}
        for r in rows:
            a, b = reviews(r, "original"), reviews(r, "expanded")
            if not a and not b:
                empty += 1
            elif a == b:
                identical += 1
            else:
                self.assertEqual(a, [])
                self.assertEqual((r["original"]["status"], r["original"]["parsed_hunks"]), ("needs_context", 0))
                missing[r["id"]] = [(o["rule"], o["old_line"], o["new_line"]) for o in b]
        self.assertEqual((empty, identical), (93, 5))
        self.assertEqual([summarize(rows, k)["review"] for k in ("original", "expanded")], [13, 26])
        self.assertEqual(missing, {
            "holdout4-071": [("BSA-02", None, i) for i in (115, 127, 129, 153, 155)] + [("BSA-07", 117, None)],
            "holdout4-073": [("BSA-02", None, i) for i in (179, 182, 183, 261, 262, 308, 309)],
        })

    def test_fourth_project_counts(self):
        rows, cases = read(HERE / "holdout4-results.json"), manifest(holdout4=True)
        counts = {
            "tidymodels/tune": (11, 17, 5, 6, 10, 4),
            "tidymodels/hardhat": (13, 20, 5, 5, 10, 5),
            "easystats/bayestestR": (12, 25, 4, 4, 9, 4),
            "easystats/modelbased": (21, 23, 8, 8, 9, 8),
            "tidyverse/dplyr": (22, 27, 6, 6, 10, 6),
            "tidyverse/tidyr": (18, 19, 9, 9, 10, 9),
            "r-lib/testthat": (11, 14, 7, 7, 10, 7),
            "tidyverse/purrr": (11, 13, 8, 8, 10, 8),
            "pharmaverse/teal.data": (16, 16, 10, 10, 10, 10),
            "tidymodels/dials": (11, 14, 8, 8, 10, 8),
        }
        self.assertEqual(set(counts), {c["repo"] for c in cases})
        for repo, expected in counts.items():
            sample = [r for r, c in zip(rows, cases, strict=True) if c["repo"] == repo]
            s = summarize(sample, "original")
            d = s["differences"]
            self.assertEqual((s["parsed"], s["hunks"], s["complete"], 10-len(d["status"]),
                              10-len(d["review rules and lines"]), 10-len(d["all decisions and lines"])), expected)

    def test_fourth_holdout_regression(self):
        rows = read(HERE / "holdout4-regression.json")
        first = read(HERE / "holdout4-results.json")
        self.assertEqual(digest((HERE / "holdout4-regression.json").read_bytes()),
                         "45f3938fbc92767e03ca558106cb0ceb61a7952ed2a5d609a68bca2ced88b5db")
        for row, prior in zip(rows, first, strict=True):
            self.assertEqual(row["expanded"], prior["expanded"])
            self.assertEqual(row["expanded_sha256"], prior["expanded_sha256"])
            self.assertEqual(row["original"]["hunks"], prior["original"]["hunks"])
            self.assertEqual(row["assisted"]["decisions"], prior["expanded"]["decisions"])
        for mode, expected in (("original", [96, 96, 100, 95]), ("assisted", [100]*4)):
            result = summarize(rows, mode)
            self.assertEqual((result["parsed"], result["hunks"], result["complete"], result["review"]),
                             (188, 188, 100, 26))
            self.assertEqual([100-len(v) for v in result["differences"].values()], expected)
        self.assertEqual([r["id"] for r in rows if r["original"]["status"] == "review"],
                         [f"holdout4-{k:03d}" for k in (3, 63, 71, 72, 73, 75, 85)])
        for i in (71, 73):
            self.assertEqual(rows[i-1]["original"]["decisions"], first[i-1]["expanded"]["decisions"])

    def test_fourth_verified_evidence_locations(self):
        rows = read(HERE / "holdout4-regression.json")
        self.assertEqual([(i, r["windows"]) for i, r in enumerate(rows, 1) if r["windows"]],
                         [(3, [[1, 6]]), (4, [[1, 4]]), (13, [[4, 1], [5, 1]]),
                          (20, [[2, 8]]), (61, [[3, 5]])])
        for i, row in enumerate(rows, 1):
            if i == 3:
                before, after = row["original"]["decisions"], row["assisted"]["decisions"]
                self.assertEqual(after, [dict(before[1], old_line=375), before[0]])
                self.assertEqual((after[0]["rule"], after[0]["status"], after[0]["new_line"]),
                                 ("BSA-13", "needs_context", 393))
            else:
                expected = [d for d in row["original"]["decisions"] if d["rule"] != "scope"]
                self.assertEqual(row["assisted"]["decisions"], expected)

    def test_fourth_project_paired8_regression(self):
        from evaluation.external import reference
        rows = reference(holdout4=True)
        old = read(HERE / "holdout4-regression.json")
        self.assertEqual(digest((HERE / "holdout4-paired8.json").read_bytes()),
                         "11d841c09d7bf2aa862b4e5bcb03725adb14590a744de31dbcef83ea4f321966")
        for mode, changed in (("original", [4, 13, 20, 61]), ("expanded", [3]), ("assisted", [3])):
            self.assertEqual([i for i, (a, b) in enumerate(zip(rows, old, strict=True), 1)
                              if a[mode] != b[mode]], changed)
        for row, prior in zip(rows, old, strict=True):
            self.assertEqual(row["expanded_sha256"], prior["expanded_sha256"])
            self.assertEqual(row["windows"], prior["windows"])
            for mode in ("original", "assisted"):
                self.assertEqual(row[mode]["decisions"], row["expanded"]["decisions"])
                self.assertEqual([d for d in row[mode]["decisions"] if d["status"] == "review"],
                                 [d for d in prior[mode]["decisions"] if d["status"] == "review"])
        self.assertEqual(rows[2]["expanded"]["decisions"], old[2]["original"]["decisions"])
        for mode in ("original", "assisted"):
            result = summarize(rows, mode)
            self.assertEqual((result["parsed"], result["hunks"], result["complete"],
                              result["review"], result["context"]), (188, 188, 100, 26, 7))
            self.assertFalse(any(result["differences"].values()))

    def test_fifth_project_lock(self):
        previous = (manifest() + manifest(True) + manifest(holdout3=True) + manifest(holdout4=True)
                    + read(HERE / "pharmaverse.json") + read(HERE / "public.json"))
        cases = manifest(holdout5=True)
        self.assertEqual([r["id"] for r in cases], [f"holdout5-{i:03d}" for i in range(1, 201)])
        for key in ("repo", "sha", "patch_sha256"):
            values = {r[key] for r in cases}
            self.assertTrue(values.isdisjoint(r[key] for r in previous))
            self.assertEqual(len(values), 20 if key == "repo" else 200)
        self.assertEqual(len({(r["repo"], r["file"]) for r in cases}), 153)
        for subset, prefix, count in ((cases[:120], "R/", 6), (cases[120:], "tests/", 4)):
            counts = Counter(r["repo"] for r in subset if r["file"].startswith(prefix))
            self.assertEqual(sorted(counts.values()), [count]*20)
        with self.assertRaises(ValueError):
            manifest(holdout4=True, holdout5=True)

    def test_fifth_first_run_including_incomplete_files(self):
        rows = read(HERE / "holdout5-results.json")
        self.assertEqual(digest((HERE / "holdout5-results.json").read_bytes()),
                         "92169bd107ebcbad53d70ea965e9b50221d2b13fd21313427d7b1193c3d39752")
        self.assertEqual([r["id"] for r in rows], [c["id"] for c in manifest(holdout5=True)])
        for sample, mode, counts, scores in [
            (rows, "original", (146, 322, 436, 67, 22), [139, 138, 197, 137]),
            (rows, "assisted", (146, 322, 436, 66, 22), [140, 139, 197, 138]),
            (rows, "expanded", (200, 200, 200, 7, 20), [200]*4),
        ]:
            result = summarize(sample, mode)
            self.assertEqual(tuple(result[k] for k in ("complete", "parsed", "hunks", "context", "review")),
                             counts)
            self.assertEqual([len(sample)-len(v) for v in result["differences"].values()], scores)
        self.assertEqual([(r["id"], r["windows"]) for r in rows if r["windows"]],
                         [("holdout5-074", [[3, 11]])])
        self.assertEqual([i for i, r in enumerate(rows, 1)
                          if r["original"]["hunks"] == r["original"]["parsed_hunks"]
                          and r["original"]["decisions"] != r["expanded"]["decisions"]],
                         [14, 16, 70, 74, 80, 93, 98, 105, 184])
        for sample, counts in [(rows[:120], (85, 222, 287, 120, 77)), (rows[120:], (61, 100, 149, 77, 60))]:
            result = summarize(sample, "original")
            diffs = result["differences"]
            self.assertEqual((result["complete"], result["parsed"], result["hunks"],
                              len(sample)-len(diffs["review rules and lines"]),
                              len(sample)-len(diffs["all decisions and lines"])), counts)

    def test_fifth_first_run_review_locations(self):
        rows = read(HERE / "holdout5-results.json")
        def reviews(row, mode):
            return [(d["rule"], d["old_line"], d["new_line"])
                    for d in row[mode]["decisions"] if d["status"] == "review"]

        for mode in ("original", "assisted"):
            pairs = [(reviews(row, mode), reviews(row, "expanded")) for row in rows]
            self.assertEqual(sum(not a and not b for a, b in pairs), 188)
            self.assertEqual(sum(bool(a) and a == b for a, b in pairs), 9)
            self.assertEqual(sum((Counter(a) & Counter(b)).total() for a, b in pairs), 18)
            self.assertEqual([i for i, (a, b) in enumerate(pairs, 1) if a != b], [164, 168, 184])
            for i, line in ((164, 1), (168, 17)):
                self.assertEqual(pairs[i-1], ([], [("BSA-02", None, line)]))
                self.assertEqual(rows[i-1][mode]["parsed_hunks"], 0)
            short, full = pairs[183]
            self.assertEqual(short, [("BSA-02", i, i) for i in (6, 77, 146, 216)] + full)
            self.assertEqual([d["new_line"] for d in rows[183]["expanded"]["decisions"]
                              if d["status"] == "needs_context"], [6, 146, 77, 216])
        self.assertEqual([d["new_line"] for d in rows[177]["expanded"]["decisions"]
                          if d["rule"] == "BSA-03"], [35, 48, 53, 58])

    def test_fifth_regression_against_every_frozen_whole_file(self):
        from evaluation.external import reference
        prior = read(HERE / "holdout5-results.json")
        rows = reference(holdout5=True)
        self.assertEqual(digest((HERE / "holdout5-regression.json").read_bytes()),
                         "fc345fd2504777eaae57463d0e8ec2eb49347009e704a738c5caa0b085f55de5")
        for row, old in zip(rows, prior, strict=True):
            for k in ("id", "expanded_sha256", "expanded"):
                self.assertEqual(row[k], old[k])
            for mode in ("original", "assisted"):
                actual = row[mode]
                self.assertEqual(actual["hunks"], old["original"]["hunks"])
                self.assertEqual(actual["parsed_hunks"], actual["hunks"])
                for k in ("status", "needs_context", "decisions"):
                    self.assertEqual(actual[k], old["expanded"][k], row["id"])
        for mode in ("original", "assisted"):
            s = summarize(rows, mode)
            self.assertEqual((s["complete"], s["parsed"], s["hunks"], s["context"], s["review"]),
                             (200, 436, 436, 7, 20))
            self.assertFalse(any(s["differences"].values()))
            self.assertEqual(sum(r[mode]["status"] == "review" for r in rows), 12)
            self.assertEqual(sum(not r[mode]["decisions"] for r in rows), 183)
        self.assertEqual([i for i, (a, b) in enumerate(zip(rows, prior, strict=True), 1)
                          if a["original"]["decisions"] != b["original"]["decisions"]
                          and b["original"]["hunks"] == b["original"]["parsed_hunks"]],
                         [14, 16, 70, 74, 80, 93, 98, 105, 184])
