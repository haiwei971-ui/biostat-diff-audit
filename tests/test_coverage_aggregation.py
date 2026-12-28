"""Coverage aggregation: non-code files must not flood observations."""
import unittest

from biostat_audit.audit import audit


def diff_for(path, old="a", new="b"):
    return (f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
            f"@@ -1 +1 @@\n-{old}\n+{new}\n").encode()


class CoverageAggregationTests(unittest.TestCase):
    def test_many_non_code_files_aggregate_to_one(self):
        raw = b"".join(diff_for(p) for p in
                       ["man/a.Rd", "man/b.Rd", "README.md", ".github/workflows/ci.yml",
                        "vignettes/intro.Rmd", "NEWS.md"])
        rep = audit(raw)
        cov = [o for o in rep["observations"] if o["rule"] == "coverage"]
        self.assertEqual(len(cov), 1)
        self.assertEqual(cov[0]["aggregated_count"], 6)
        self.assertEqual(cov[0]["extensions"], {"md": 2, "rd": 2, "rmd": 1, "yml": 1})
        self.assertEqual(cov[0]["file_indices"], [1, 2, 3, 4, 5, 6])
        self.assertIn("aggregated: 6 files", cov[0]["summary"])

    def test_dataset_and_protected_files_stay_per_file(self):
        raw = (diff_for("data/adsl.sas7bdat") + diff_for("data/ae.xpt")
               + diff_for("inputs/spec.md") + diff_for("README.md") + diff_for("NEWS.md"))
        rep = audit(raw)
        cov = [o for o in rep["observations"] if o["rule"] == "coverage"]
        per_file = [o for o in cov if "aggregated_count" not in o]
        aggregated = [o for o in cov if "aggregated_count" in o]
        self.assertEqual(len(per_file), 3)  # sas7bdat, xpt, inputs/ protected
        self.assertEqual(len(aggregated), 1)
        self.assertEqual(aggregated[0]["aggregated_count"], 2)

    def test_coverage_detail_restores_per_file(self):
        raw = b"".join(diff_for(p) for p in ["a.md", "b.md", "c.Rd"])
        rep = audit(raw, coverage_detail=True)
        cov = [o for o in rep["observations"] if o["rule"] == "coverage"]
        self.assertEqual(len(cov), 3)
        self.assertTrue(all("aggregated_count" not in o for o in cov))

    def test_binary_files_aggregate(self):
        raw = b"".join(
            f"diff --git a/fig/{n}.png b/fig/{n}.png\nBinary files a/fig/{n}.png and b/fig/{n}.png differ\n".encode()
            for n in ("km", "forest", "waterfall"))
        rep = audit(raw)
        cov = [o for o in rep["observations"] if o["rule"] == "coverage"]
        self.assertEqual(len(cov), 1)
        self.assertEqual(cov[0]["aggregated_count"], 3)
        self.assertEqual(cov[0]["extensions"], {"png": 3})


if __name__ == "__main__":
    unittest.main()
