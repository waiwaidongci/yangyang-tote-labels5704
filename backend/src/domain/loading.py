"""Assign scanned codes to pending boxes on a truck.

Planning keeps as many old labels as possible first, then minimizes the
total reprint risk scored with the approved model. Loaded boxes keep
their confirmed code even when a different pairing would print less.
"""
import math

import numpy as np
from scipy.optimize import linear_sum_assignment

from src.domain.numeric import number

REPRINT_COST = 2.0      # any kept label risks at most 1.0, so keep-count dominates risk
DISALLOWED = 1_000_000.0


def score(model, measurement):
    """Reprint probability from the persisted AdaBoost stump ensemble.

    Mirrors sklearn's SAMME predict_proba for two classes: the decision
    function is 2/W * sum(weight * vote) with vote = +1 when the stump
    predicts reprint, and the probability is its logistic sigmoid. Like
    sklearn's trees, inputs are compared as float32 against the threshold.
    """
    votes = 0.0
    for stump in model["stumps"]:
        feature = stump["feature"]
        if feature is None:
            label = stump["left"]
        elif np.float32(measurement[feature]) <= stump["threshold"]:
            label = stump["left"]
        else:
            label = stump["right"]
        votes += stump["weight"] if label == 1 else -stump["weight"]
    decision = 2.0 * votes / model["weight_sum"]
    return 1.0 / (1.0 + math.exp(-decision))


def match(boxes, edges):
    """Min-cost pairing of pending boxes to codes.

    boxes: sorted unique pending box ids. edges: {(box, code): risk}.
    Returns {box: code or None}; None means the box needs a reprint.
    A private reprint slot per box at REPRINT_COST makes the optimum
    maximize kept labels first and minimize total risk second.
    """
    if not boxes:
        return {}
    codes = sorted({code for _, code in edges})
    row = {box: index for index, box in enumerate(boxes)}
    column = {code: index for index, code in enumerate(codes)}
    cost = np.full((len(boxes), len(codes) + len(boxes)), DISALLOWED)
    for (box, code), risk in edges.items():
        cost[row[box], column[code]] = risk
    for index in range(len(boxes)):
        cost[index, len(codes) + index] = REPRINT_COST
    rows, columns = linear_sum_assignment(cost)
    return {boxes[i]: (codes[j] if j < len(codes) else None) for i, j in zip(rows, columns)}


def assemble(scans, loads, model):
    """Build the full assignment list for a truck from its latest scans.

    scans: latest measurement per (box, code). loads: confirmed receipts
    whose boxes stay pinned to their code. Returns the assignment rows
    plus the kept/reprint/loaded counts and the minimized total risk.
    """
    pinned = {load["box"]: load for load in loads}
    reserved = {load["code"] for load in loads}
    pending = sorted({scan["box"] for scan in scans if scan["box"] not in pinned})
    edges = {}
    for scan in scans:
        if scan["box"] in pinned or scan["code"] in reserved:
            continue
        edges[(scan["box"], scan["code"])] = number(score(model, scan["measurement"]))
    pairing = match(pending, edges)
    assignments = [
        {"box": box, "disposition": "loaded", "code": pinned[box]["code"], "risk": pinned[box]["risk"]}
        for box in sorted(pinned)
    ]
    kept = 0
    total = 0.0
    for box in pending:
        code = pairing[box]
        if code is None:
            assignments.append({"box": box, "disposition": "reprint", "code": None, "risk": None})
        else:
            risk = edges[(box, code)]
            kept += 1
            total += risk
            assignments.append({"box": box, "disposition": "keep", "code": code, "risk": risk})
    return {
        "assignments": assignments,
        "kept": kept,
        "reprints": len(pending) - kept,
        "loaded": len(pinned),
        "total_risk": number(total),
    }
