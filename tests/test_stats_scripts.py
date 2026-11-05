import json
import math

from adforge.analysis.bradley_terry import fit
from adforge.labeling.agreement import krippendorff_nominal


def test_bradley_terry_satisfies_ml_condition():
    verdicts = [
        ("p1", "m1", "m2", "a"),
        ("p2", "m1", "m2", "a"),
        ("p3", "m1", "m2", "b"),
        ("p4", "m1", "m2", "tie"),
    ]
    strengths = fit(verdicts, ["m1", "m2"], prior=0.0)
    p1, p2 = math.exp(strengths["m1"]), math.exp(strengths["m2"])
    # MLE: expected wins equal observed wins (ties count half): m1 has 2.5 of 4.
    assert abs(4 * p1 / (p1 + p2) - 2.5) < 1e-6
    assert strengths["m1"] > 0 > strengths["m2"]


def test_krippendorff_alpha():
    perfect = {"i1": ["a", "a"], "i2": ["b", "b"], "i3": ["tie", "tie"]}
    assert krippendorff_nominal(perfect) == (1.0, 3)
    mixed = {"i1": ["a", "a"], "i2": ["a", "b"], "i3": ["b", "b"], "i4": ["b", "a"]}
    alpha, n = krippendorff_nominal(mixed)
    assert n == 4 and alpha is not None and alpha < 0.5
    json.dumps({"alpha": alpha})
