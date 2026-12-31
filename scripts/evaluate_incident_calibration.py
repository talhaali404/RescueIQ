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
from datetime import datetime
from collections import Counter, defaultdict
from pathlib import Path


REQUIRED_COLUMNS = {"true_category", "predicted_category", "confidence"}


def load_rows(path: Path, require_provenance: bool = False):
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not REQUIRED_COLUMNS.issubset(set(reader.fieldnames)):
            missing = sorted(REQUIRED_COLUMNS - set(reader.fieldnames or []))
            raise ValueError("CSV is missing required columns: " + ", ".join(missing))
        provenance_columns = {"incident_id", "reviewer_id", "reviewed_at", "label_source"}
        if require_provenance and not provenance_columns.issubset(set(reader.fieldnames)):
            missing = sorted(provenance_columns - set(reader.fieldnames))
            raise ValueError("CSV is missing required provenance columns: " + ", ".join(missing))
        rows = []
        seen_incidents = set()
        reviewers = set()
        for line, item in enumerate(reader, start=2):
            truth = (item.get("true_category") or "").strip()
            predicted = (item.get("predicted_category") or "").strip()
            raw = (item.get("confidence") or "").strip().replace("%", "")
            if require_provenance:
                incident_id = (item.get("incident_id") or "").strip()
                reviewer_id = (item.get("reviewer_id") or "").strip()
                reviewed_at = (item.get("reviewed_at") or "").strip()
                label_source = (item.get("label_source") or "").strip()
                if not incident_id or len(incident_id) > 64 or incident_id in seen_incidents:
                    raise ValueError(f"Line {line}: incident_id must be present, at most 64 characters and unique")
                if not reviewer_id or len(reviewer_id) > 128 or "@" in reviewer_id:
                    raise ValueError(f"Line {line}: reviewer_id must be a non-email pseudonymous reviewer identifier")
                if not label_source or len(label_source) > 120:
                    raise ValueError(f"Line {line}: label_source must be present and at most 120 characters")
                try:
                    reviewed = datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
                except ValueError as exc:
                    raise ValueError(f"Line {line}: reviewed_at must be ISO 8601 with an explicit timezone") from exc
                if reviewed.tzinfo is None or reviewed.utcoffset() is None:
                    raise ValueError(f"Line {line}: reviewed_at must include a timezone offset")
                seen_incidents.add(incident_id)
                reviewers.add(reviewer_id)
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


def provenance_coverage(path: Path):
    """Return distinct pseudonymous reviewers and inclusive UTC review span."""
    reviewers = set()
    reviewers_by_category = defaultdict(set)
    reviewed_at = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for item in csv.DictReader(handle):
            reviewer = (item.get("reviewer_id") or "").strip()
            category = (item.get("true_category") or "").strip()
            timestamp = (item.get("reviewed_at") or "").strip()
            if reviewer:
                reviewers.add(reviewer)
                if category:
                    reviewers_by_category[category].add(reviewer)
            if timestamp:
                value = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
                if value.tzinfo is not None and value.utcoffset() is not None:
                    reviewed_at.append(value)
    span_days = 0
    if reviewed_at:
        span_days = (max(reviewed_at) - min(reviewed_at)).total_seconds() / 86400
    return len(reviewers), span_days, {category: len(values) for category, values in reviewers_by_category.items()}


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

    labels = sorted({truth for truth, _, _ in rows} | {predicted for _, predicted, _ in rows})
    class_counts = Counter(truth for truth, _, _ in rows)
    per_category = []
    confusion = {truth: {predicted: 0 for predicted in labels} for truth in labels}
    for truth, predicted, _ in rows:
        confusion[truth][predicted] += 1
    for label in labels:
        true_positive = confusion[label][label]
        predicted_count = sum(confusion[truth][label] for truth in labels)
        support = class_counts[label]
        precision = true_positive / predicted_count if predicted_count else 0.0
        recall = true_positive / support if support else 0.0
        per_category.append((label, support, predicted_count, precision, recall))
    category_calibration = {}
    for category in labels:
        category_rows = [row for row in rows if row[1] == category]
        if not category_rows:
            continue
        category_correct = [truth == predicted for truth, predicted, _ in category_rows]
        category_brier = sum(
            (confidence - float(hit)) ** 2
            for hit, (_, _, confidence) in zip(category_correct, category_rows)
        ) / len(category_rows)
        category_buckets = defaultdict(list)
        for hit, (_, _, confidence) in zip(category_correct, category_rows):
            index = min(bins - 1, int(confidence * bins))
            category_buckets[index].append((hit, confidence))
        category_ece = 0.0
        for values in category_buckets.values():
            mean_confidence = sum(conf for _, conf in values) / len(values)
            observed_accuracy = sum(bool(hit) for hit, _ in values) / len(values)
            category_ece += len(values) / len(category_rows) * abs(
                observed_accuracy - mean_confidence
            )
        category_calibration[category] = {
            "predicted_count": len(category_rows),
            "accuracy": sum(category_correct) / len(category_rows),
            "brier": category_brier,
            "ece": category_ece,
        }
    return {
        "count": count,
        "accuracy": sum(correct) / count,
        "brier": brier,
        "ece": ece,
        "bins": report,
        "classes": len(class_counts),
        "class_counts": class_counts,
        "per_category": per_category,
        "confusion_labels": labels,
        "confusion": confusion,
        "category_calibration": category_calibration,
    }

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", type=Path)
    parser.add_argument("--bins", type=int, default=10)
    parser.add_argument(
        "--require-provenance", action="store_true",
        help="require unique incident_id, pseudonymous reviewer_id, timezone-aware reviewed_at and label_source columns",
    )
    parser.add_argument("--min-samples", type=int, default=0,
                        help="optional minimum total labelled records required for dataset acceptance")
    parser.add_argument("--min-per-category", type=int, default=0,
                        help="optional minimum true-label support for every observed category")
    parser.add_argument("--require-categories", default="",
                        help="optional comma-separated category names that must all appear")
    parser.add_argument("--min-reviewers", type=int, default=0,
                        help="optional minimum distinct pseudonymous reviewers (requires --require-provenance)")
    parser.add_argument("--min-review-span-days", type=float, default=0,
                        help="optional minimum elapsed days between earliest and latest labels (requires --require-provenance)")
    parser.add_argument("--min-reviewers-per-category", type=int, default=0,
                        help="optional minimum distinct pseudonymous reviewers for each true category (requires --require-provenance)")
    args = parser.parse_args()
    if not 2 <= args.bins <= 50:
        parser.error("--bins must be between 2 and 50")
    if args.min_samples < 0 or args.min_per_category < 0 or args.min_reviewers < 0 or args.min_reviewers_per_category < 0:
        parser.error("sample, category and reviewer minimums cannot be negative")
    if not math.isfinite(args.min_review_span_days) or args.min_review_span_days < 0:
        parser.error("--min-review-span-days must be a finite, non-negative number")
    if (args.min_reviewers or args.min_review_span_days or args.min_reviewers_per_category) and not args.require_provenance:
        parser.error("reviewer and review-span gates require --require-provenance")
    required_categories = {value.strip() for value in args.require_categories.split(",") if value.strip()}
    if any(len(value) > 80 for value in required_categories):
        parser.error("required category names must be at most 80 characters")
    try:
        result = evaluate(load_rows(args.csv_file, require_provenance=args.require_provenance), args.bins)
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"Calibration evaluation failed: {exc}", file=sys.stderr)
        return 2

    acceptance_issues = []
    if args.min_samples and result["count"] < args.min_samples:
        acceptance_issues.append(f"total sample count {result['count']} is below required minimum {args.min_samples}")
    if args.min_per_category:
        underrepresented = [f"{category}={count}" for category, count in sorted(result["class_counts"].items())
                            if count < args.min_per_category]
        if underrepresented:
            acceptance_issues.append("category support below minimum " + str(args.min_per_category) + ": " + ", ".join(underrepresented))
    missing_categories = sorted(required_categories - set(result["class_counts"]))
    if missing_categories:
        acceptance_issues.append("required categories missing: " + ", ".join(missing_categories))
    reviewer_count = None
    review_span_days = None
    category_reviewer_counts = {}
    if args.min_reviewers or args.min_review_span_days or args.min_reviewers_per_category:
        reviewer_count, review_span_days, category_reviewer_counts = provenance_coverage(args.csv_file)
        if args.min_reviewers and reviewer_count < args.min_reviewers:
            acceptance_issues.append(
                f"distinct reviewer count {reviewer_count} is below required minimum {args.min_reviewers}"
            )
        if args.min_review_span_days and review_span_days < args.min_review_span_days:
            acceptance_issues.append(
                f"review span {review_span_days:.2f} days is below required minimum {args.min_review_span_days:.2f}"
            )
        if args.min_reviewers_per_category:
            under_reviewed = [
                f"{category}={category_reviewer_counts.get(category, 0)}"
                for category in sorted(result["class_counts"])
                if category_reviewer_counts.get(category, 0) < args.min_reviewers_per_category
            ]
            if under_reviewed:
                acceptance_issues.append(
                    "category reviewer diversity below minimum "
                    + str(args.min_reviewers_per_category) + ": " + ", ".join(under_reviewed)
                )

    print("INCIDENT CATEGORY CONFIDENCE EVALUATION")
    print(f"Labelled records: {result['count']}")
    print(f"Distinct true categories: {result['classes']}")
    print("Dataset provenance: required and validated" if args.require_provenance else "Dataset provenance: not enforced (use --require-provenance for audited imports)")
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
    print("\nPer-category classification metrics:")
    print("Category | Support | Predicted | Precision | Recall")
    for category, support, predicted_count, precision, recall in result["per_category"]:
        print(f"{category} | {support} | {predicted_count} | {precision:.4f} | {recall:.4f}")
    print("\nPredicted-category confidence calibration:")
    print("Category | Predicted | Accuracy | Brier | ECE")
    for category, metrics in sorted(result["category_calibration"].items()):
        print(
            f"{category} | {metrics['predicted_count']} | "
            f"{metrics['accuracy']:.4f} | {metrics['brier']:.4f} | {metrics['ece']:.4f}"
        )
    print("\nConfusion matrix (rows=true category, columns=predicted category):")
    labels = result["confusion_labels"]
    print("True \\ Pred | " + " | ".join(labels))
    for truth in labels:
        values = [str(result["confusion"][truth][predicted]) for predicted in labels]
        print(truth + " | " + " | ".join(values))
    if reviewer_count is not None:
        print(f"Distinct pseudonymous reviewers: {reviewer_count}")
        print(f"Review date span: {review_span_days:.2f} days")
        if args.min_reviewers_per_category:
            print("Distinct reviewers per true category:")
            for category in sorted(result["class_counts"]):
                print(f"- {category}: {category_reviewer_counts.get(category, 0)}")
    if args.min_samples or args.min_per_category or required_categories or args.min_reviewers or args.min_review_span_days or args.min_reviewers_per_category:
        print("\nDATASET ACCEPTANCE: " + ("NOT MET" if acceptance_issues else "CONFIGURED SAMPLE/CATEGORY GATES MET"))
        for issue in acceptance_issues:
            print(f"- {issue}")
    else:
        print("\nDATASET ACCEPTANCE: NOT ASSESSED (no sample/category gates supplied)")
    print("\nIMPORTANT: These metrics describe only this supplied dataset. They do not")
    print("prove representativeness, subgroup fairness, or operational suitability.")
    print("Do not use confidence for dispatch or report rejection.")
    return 1 if acceptance_issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
