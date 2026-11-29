"""Pure-logic checks for truck loading: risk parity and lexicographic pairing."""
import math

import numpy as np
import pytest

from src.domain import algorithm, loading
from src.domain.contract import Parameters
from src.domain.fixture import sample_rows


def measurement(contrast, wrinkle=5.0, latency=120.0, age=40.0):
    return {"contrast": contrast, "wrinkle_pct": wrinkle, "scan_ms": latency, "print_age": age}


def spec_model():
    """Hand-built stump ensemble: contrast <= 50 votes reprint."""
    return {"kind": "adaboost-stumps/v1", "fields": algorithm.FIELDS, "weight_sum": 2.0,
            "stumps": [
                {"feature": "contrast", "threshold": 50.0, "left": 1, "right": 0, "weight": 1.0},
                {"feature": None, "threshold": None, "left": 1, "right": 1, "weight": 0.0},
            ]}


def test_persisted_model_matches_sklearn_proba():
    model, _, _, _ = algorithm.fit(sample_rows(), Parameters())
    spec = algorithm.model_spec(model)
    rng = np.random.default_rng(7)
    probes = np.column_stack([
        rng.uniform(0, 100, 400), rng.uniform(0, 100, 400),
        rng.uniform(20, 2500, 400), rng.uniform(0, 700, 400),
    ])
    expected = model.predict_proba(probes)[:, 1]
    actual = [loading.score(spec, dict(zip(algorithm.FIELDS, row))) for row in probes]
    np.testing.assert_allclose(actual, expected, rtol=1e-9, atol=1e-12)


def test_score_uses_threshold_side_and_degenerate_stump():
    model = spec_model()
    assert loading.score(model, measurement(10.0)) == pytest.approx(1 / (1 + math.exp(-1)))
    assert loading.score(model, measurement(90.0)) == pytest.approx(1 / (1 + math.exp(1)))
    constant = {"weight_sum": 1.0, "fields": algorithm.FIELDS,
                "stumps": [{"feature": None, "threshold": None, "left": 1, "right": 1, "weight": 1.0}]}
    assert loading.score(constant, measurement(10.0)) == pytest.approx(1 / (1 + math.exp(-2)))


def test_single_box_keeps_label_despite_high_risk():
    pairing = loading.match(["BX-1"], {("BX-1", "C-1"): 0.99})
    assert pairing == {"BX-1": "C-1"}


def test_shared_code_goes_to_lowest_risk_box():
    edges = {("BX-1", "C-1"): 0.9, ("BX-2", "C-1"): 0.1}
    assert loading.match(["BX-1", "BX-2"], edges) == {"BX-1": None, "BX-2": "C-1"}


def test_keep_count_dominates_total_risk():
    edges = {("BX-1", "C-1"): 0.01, ("BX-2", "C-1"): 0.02, ("BX-2", "C-2"): 0.99}
    pairing = loading.match(["BX-1", "BX-2"], edges)
    assert pairing == {"BX-1": "C-1", "BX-2": "C-2"}


def test_match_is_deterministic():
    edges = {("BX-1", "C-1"): 0.4, ("BX-1", "C-2"): 0.6,
             ("BX-2", "C-1"): 0.5, ("BX-3", "C-2"): 0.5}
    boxes = ["BX-1", "BX-2", "BX-3"]
    assert loading.match(boxes, edges) == loading.match(boxes, edges)


def test_loaded_box_keeps_code_even_if_reassigning_would_save_a_reprint():
    scans = [
        {"box": "BX-L", "code": "C-1", "measurement": measurement(80.0)},
        {"box": "BX-L", "code": "C-2", "measurement": measurement(80.0)},
        {"box": "BX-P", "code": "C-1", "measurement": measurement(80.0)},
    ]
    loads = [{"box": "BX-L", "code": "C-1", "risk": 0.2}]
    result = loading.assemble(scans, loads, spec_model())
    by_box = {row["box"]: row for row in result["assignments"]}
    assert by_box["BX-L"] == {"box": "BX-L", "disposition": "loaded", "code": "C-1", "risk": 0.2}
    assert by_box["BX-P"]["disposition"] == "reprint"
    assert result["loaded"] == 1 and result["reprints"] == 1 and result["kept"] == 0


def test_pending_boxes_keep_most_labels_then_lowest_risk():
    scans = [
        {"box": "BX-1", "code": "C-1", "measurement": measurement(10.0)},
        {"box": "BX-2", "code": "C-1", "measurement": measurement(90.0)},
        {"box": "BX-3", "code": "C-9", "measurement": measurement(10.0)},
    ]
    result = loading.assemble(scans, [], spec_model())
    by_box = {row["box"]: row for row in result["assignments"]}
    assert by_box["BX-2"] == {"box": "BX-2", "disposition": "keep", "code": "C-1",
                              "risk": by_box["BX-2"]["risk"]}
    assert by_box["BX-1"]["disposition"] == "reprint"
    assert by_box["BX-3"]["disposition"] == "keep"
    assert result["kept"] == 2 and result["reprints"] == 1
    assert result["total_risk"] == pytest.approx(
        round(by_box["BX-2"]["risk"] + by_box["BX-3"]["risk"], 6))
