# Incident confidence evaluation

The live incident-intelligence path currently reports model probabilities as **uncalibrated** and rule-based confidence as a heuristic. Do not describe either as a calibrated probability.

This optional, offline utility provides a reproducible evaluation step once a representative, human-labelled dataset is available:

```powershell
python scripts/evaluate_incident_calibration.py labelled_incidents.csv
python scripts/evaluate_incident_calibration.py labelled_incidents.csv --bins 15
python scripts/evaluate_incident_calibration.py labelled_incidents.csv --require-provenance
```

## CSV contract

UTF-8 CSV with these exact required columns:

| Column | Meaning |
|---|---|
| `true_category` | Final category assigned by an authorized human reviewer |
| `predicted_category` | Category predicted by the system at report time |
| `confidence` | Confidence for that predicted category, from 0–1 or 0–100 |

Example shape only (not training data):

```csv
true_category,predicted_category,confidence
Fire,Fire,0.82
Medical,Road Accident,0.61
```

Do not populate this file with invented or synthetic labels and then present the resulting metrics as real-world performance. Preserve a separate, access-controlled copy of the source annotations and document reviewer, date, geography, collection method, class definitions, exclusions and sampling limitations.

## Audited dataset import

For an audited import, add these columns and use `--require-provenance`:

| Column | Requirement |
|---|---|
| `incident_id` | Non-empty unique source incident identifier (maximum 64 characters) |
| `reviewer_id` | Non-empty pseudonymous reviewer identifier; email addresses are rejected |
| `reviewed_at` | ISO 8601 timestamp with an explicit timezone offset |
| `label_source` | Non-empty source/annotation batch description (maximum 120 characters) |

The importer rejects missing provenance, duplicate incident IDs, missing reviewer/source fields and timezone-naive timestamps. Keep the mapping between pseudonymous reviewer IDs and real identities in a separate access-controlled system; never place names, emails, phone numbers or citizen narratives in the evaluation CSV. This validates supplied provenance fields; it does not independently prove reviewer qualifications or annotation independence. Dataset approval and sampling review remain mandatory.

## Metrics

- Accuracy: share of category predictions matching the human label.
- Brier score: mean squared error between the reported confidence and the binary outcome that the predicted category was correct.
- Expected calibration error (ECE): weighted absolute difference between mean confidence and observed accuracy in equal-width confidence bins.
- Per-category support, predicted count, precision and recall: category-level error visibility, including categories the model predicts but that are absent from the human-label set.
- Confusion matrix: counts for each true/predicted category pair, making systematic category substitutions visible.

The evaluator prints the per-category metrics and confusion matrix alongside the confidence metrics. Undefined precision/recall denominators are reported as zero and must be interpreted with the accompanying support and predicted counts.

This is a first-pass confidence-reliability evaluation, not a full multiclass probability calibration study. It does not fit Platt scaling, isotonic regression or alter runtime model outputs. It does not measure severity confidence, dispatch quality, subgroup fairness or performance under distribution shift.

## Minimum evidence before changing runtime confidence

1. Use independently reviewed, time-stamped incidents representative of the intended geography, language mix, categories and severity mix.
2. Split by time and/or incident source to avoid near-duplicate leakage between evaluation and training.
3. Report per-category support, precision, recall and confusion matrix in a separate review; investigate rare categories and language-specific errors.
4. Have an authorized reviewer approve the dataset and methodology.
5. Only then consider a separately reviewed calibration implementation and repeat evaluation on a held-out set.

No labelled incident data is bundled with this repository. Running the utility without a supplied dataset is intentionally not possible.

## Triage owner filter implementation note

The administrator triage queue resolves ownership from the latest `incident.triage_owner_changed` audit event. The server-side owner filter matches the canonical compact JSON integer value whether `assigned_user_id` is followed by another property (comma) or is the final property (closing brace). This prevents an incident assigned to an administrator from disappearing from that administrator's filter merely because the ID is the last serialized field. The filter still uses the latest ownership event only; an earlier assignment cannot override a later unassignment or reassignment.

