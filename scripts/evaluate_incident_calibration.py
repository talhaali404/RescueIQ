#!/usr/bin/env python3
"""Evaluate incident-category confidence against a human-labelled CSV.

Expected columns: true_category,predicted_category,confidence
Confidence is a numeric value in [0, 1] or [0, 100]. This utility evaluates
whether the model's stated confidence predicts category correctness. It does
not train or calibrate a model and must only be used with representative,
quality-reviewed labels.
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path


REQUIRED_COLUMNS = {"true_category", "predicted_category", "confidence"}


def load_rows(path: Path):
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not REQUIRED_COLUMNS.issubset(set(reader.fieldnames)):
            missing = sorted(REQUIRED_COLUMNS - set(reader.fieldnames or []))
            raise ValueError("CSV is missing required columns: " + ", ".join(missing))
        rows = []
        for line, item in enumerate(reader, start=2):
            truth = (item.get("true_category") or "").strip()
            predicted = (item.get("predicted_category") or "").strip()
            raw = (item.get("confidence") or "").strip().replace("%", "")
            if not truth or not predicted or not raw:
                raise ValueError(f"Line {line}: category and confidence fields cannot be empty")
            try:
                confidence = float(raw)
            except ValueError as exc:
                raise ValueError(f"Line {line}: confidence must be numeric") from exc
            if not math.isfinite(confidence) or confidence < 0 or confidence > 100:
                raise ValueError(f"Line {line}: confidence must be between 0 and 100")
            rows.append((truth, predicted, confidence / 100.0 if confidence > 1 else confidence))
    if not rows:
        raise ValueError("CSV contains no labelled records")
    return rows


def evaluate(rows, bins):
    count = len(rows)
    correct = [truth == predicted for truth, predicted, _ in rows]
    brier = sum((confidence - float(hit)) ** 2 for hit, (_, _, confidence) in zip(correct, rows)) / count
    buckets = defaultdict(list)
    for hit, row in zip(correct, rows):
        confidence = row[2]
        index = min(bins - 1, int(confidence * bins))
        buckets[index].append((hit, confidence))

    ece = 0.0
    report = []
    for index in range(bins):
        values = buckets.get(index, [])
        if not values:
            continue
        mean_confidence = sum(conf for _, conf in values) / len(values)
        accuracy = sum(bool(hit) for hit, _ in values) / len(values)
        ece += len(values) / count * abs(accuracy - mean_confidence)
        report.append((index, len(values), mean_confidence, accuracy))
    labels = Counter(truth for truth, _, _ in rows)
    return {
        "count": count,
        "accuracy": sum(correct) / count,
        "brier": brier,
        "ece": ece,
        "bins": report,
        "classes": len(labels),
        "class_counts": labels,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", type=Path)
    parser.add_argument("--bins", type=int, default=10)
    args = parser.parse_args()
    if not 2 <= args.bins <= 50:
        parser.error("--bins must be between 2 and 50")
    try:
        result = evaluate(load_rows(args.csv_file), args.bins)
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"Calibration evaluation failed: {exc}", file=sys.stderr)
        return 2

    print("INCIDENT CATEGORY CONFIDENCE EVALUATION")
    print(f"Labelled records: {result['count']}")
    print(f"Distinct true categories: {result['classes']}")
    print(f"Accuracy: {result['accuracy']:.4f}")
    print(f"Brier score (correctness): {result['brier']:.4f} (lower is better)")
    print(f"Expected calibration error: {result['ece']:.4f} (lower is better)")
    print("\nConfidence bins (range, n, mean confidence, observed accuracy):")
    for index, size, confidence, accuracy in result["bins"]:
        low, high = index / args.bins, (index + 1) / args.bins
        print(f"{low:.0%}-{high:.0%}: {size}, {confidence:.3f}, {accuracy:.3f}")
    print("\nTrue-category counts:")
    for category, size in sorted(result["class_counts"].items()):
        print(f"- {category}: {size}")
    print("\nIMPORTANT: These metrics describe only this supplied dataset. They do not")
    print("prove representativeness, subgroup fairness, or operational suitability.")
    print("Do not use confidence for dispatch or report rejection.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
