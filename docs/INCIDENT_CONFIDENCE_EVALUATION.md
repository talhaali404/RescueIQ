# Incident confidence evaluation

The live incident-intelligence path currently reports model probabilities as **uncalibrated** and rule-based confidence as a heuristic. Do not describe either as a calibrated probability.

This optional, offline utility provides a reproducible evaluation step once a representative, human-labelled dataset is available:

```powershell
python scripts/evaluate_incident_calibration.py labelled_incidents.csv
python scripts/evaluate_incident_calibration.py labelled_incidents.csv --bins 15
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

## Metrics

- Accuracy: share of category predictions matching the human label.
- Brier score: mean squared error between the reported confidence and the binary outcome that the predicted category was correct.
- Expected calibration error (ECE): weighted absolute difference between mean confidence and observed accuracy in equal-width confidence bins.

This is a first-pass confidence-reliability evaluation, not a full multiclass probability calibration study. It does not fit Platt scaling, isotonic regression or alter runtime model outputs. It does not measure severity confidence, dispatch quality, subgroup fairness or performance under distribution shift.

## Minimum evidence before changing runtime confidence

1. Use independently reviewed, time-stamped incidents representative of the intended geography, language mix, categories and severity mix.
2. Split by time and/or incident source to avoid near-duplicate leakage between evaluation and training.
3. Report per-category support, precision, recall and confusion matrix in a separate review; investigate rare categories and language-specific errors.
4. Have an authorized reviewer approve the dataset and methodology.
5. Only then consider a separately reviewed calibration implementation and repeat evaluation on a held-out set.

No labelled incident data is bundled with this repository. Running the utility without a supplied dataset is intentionally not possible.
