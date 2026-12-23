"""Optional smoke checks on fixed toy values only. Requires NumPy and pandas."""
import numpy as np
import pandas as pd


def main():
    first = np.random.default_rng(17).integers(0, 100, 10)
    np.testing.assert_array_equal(first, np.random.default_rng(seed=17).integers(0, 100, 10))
    if np.array_equal(first, np.random.default_rng(71).integers(0, 100, 10)):
        raise AssertionError("Expected distinct fixed draws")
    left = pd.DataFrame(dict(id=[1, 1, 2], visit=[1, 2, 1], score=[2.0, None, 6.0]))
    right = pd.DataFrame(dict(id=[1, 1, 2], visit=[1, 2, 1]))
    before = left.merge(right, on=["id", "visit"], how="left", validate="m:1")
    after = left.merge(right, on="id", how="inner")
    if (len(before), len(after), left["id"].nunique(), len(left)) != (3, 5, 2, 3):
        raise AssertionError("Unexpected record or unit counts")
    try:
        left.merge(right, on="id", how="inner", validate="m:1")
    except pd.errors.MergeError:
        pass
    else:
        raise AssertionError("Expected duplicate right keys to fail m:1")
    np.testing.assert_allclose([left.score.mean(), left.score.fillna(0).mean()], [4, 8/3])
    print("NumPy", np.__version__, "pandas", pd.__version__)
    print("Join rows 3 -> 5, units 2 vs rows 3, mean 4 -> 8/3. Seed checks passed.")


if __name__ == "__main__":
    main()
