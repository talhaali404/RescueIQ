"""Explainable, non-blocking incident confidence and report-risk indicators.

Scores in this module are decision-support signals, not calibrated probabilities
or determinations that a report is false. Human operators remain responsible
for verification and dispatch decisions.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from datetime import datetime, timedelta


CATEGORY_SIGNALS = {
    "Fire": ("fire", "smoke", "burn", "aag", "dhuaan", "dhuan"),
    "Medical": ("unconscious", "breathing", "bleeding", "ambulance", "chest pain", "behosh", "saans", "zakhmi"),
    "Road Accident": ("accident", "crash", "collision", "hadsa", "takra", "vehicle hit"),
    "Security": ("robbery", "weapon", "threat", "attack", "assault", "chori", "dhamki", "maar peet", "hamla"),
    "Flood": ("flood", "flooding", "water rising", "sailab", "pani bhar", "water entered"),
    "Other": ("blocked", "fallen tree", "power line", "debris", "road blocked"),
}
CRITICAL_SIGNALS = (
    "unconscious", "not breathing", "severe bleeding", "trapped",
    "explosion", "weapon", "saans nahi", "behosh", "people trapped",
)
HIGH_SIGNALS = (
    "injured", "fire", "burning", "smoke", "robbery", "crash",
    "collision", "flood", "zakhmi", "aag", "dhuaan", "hadsa",
)
NEGATION_PATTERNS = (
    r"\bno (?:fire|smoke|accident|injury|flood|robbery)\b",
    r"\bnot (?:on fire|injured|bleeding|flooded|being attacked)\b",
    r"\bfalse alarm\b",
    r"\bthere is no emergency\b",
)
HISTORICAL_REFERENCES = (
    "yesterday", "last week", "last month", "last year",
    "kal", "pichlay haftay", "pichlay mahine", "purana waqia",
)


def _normalise(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").casefold()).strip()


def _confidence(description, category, severity, classifier=None, use_model=False):
    text = (description or "").casefold()
    if use_model and classifier is not None and hasattr(classifier, "predict_proba"):
        try:
            probabilities = classifier.predict_proba([description])[0]
            classes = list(classifier.classes_)
            if category in classes:
                probability = float(probabilities[classes.index(category)])
                ordered = sorted((float(value) for value in probabilities), reverse=True)
                margin = ordered[0] - ordered[1] if len(ordered) > 1 else ordered[0]
                return {
                    "category_confidence": round(max(0.0, min(1.0, probability)) * 100),
                    "severity_confidence": None,
                    "method": "uncalibrated_model_probability",
                    "uncertain": probability < 0.55 or margin < 0.12,
                }
        except Exception:
            # Confidence reporting must never prevent emergency intake.
            pass

    category_terms = CATEGORY_SIGNALS.get(category, ())
    matched = [term for term in category_terms if term in text]
    category_score = min(88, 38 + len(matched) * 13) if matched else 32
    severity_terms = (
        CRITICAL_SIGNALS if severity == "Critical"
        else HIGH_SIGNALS if severity == "High"
        else ("water", "blocked", "rain", "damage", "pani", "barish") if severity == "Medium"
        else ()
    )
    severity_score = min(82, 35 + sum(1 for term in severity_terms if term in text) * 12)
    return {
        "category_confidence": category_score,
        "severity_confidence": severity_score,
        "method": "rule_based_heuristic_not_calibrated",
        "uncertain": category_score < 55 or severity_score < 45,
    }


def detect_report_risks(db, title, description, location, reporter_id, created_at, latitude=None, longitude=None):
    """Return explainable review indicators; never reject or label a report fake."""
    indicators = []
    normal_title = _normalise(title)
    normal_description = _normalise(description)
    normal_location = _normalise(location)

    combined_text = f"{title} {description}".casefold()
    if any(re.search(pattern, combined_text) for pattern in NEGATION_PATTERNS):
        indicators.append({
            "code": "contradictory_or_negated_emergency_terms",
            "label": "Potentially contradictory wording",
            "detail": "The report contains negated emergency wording; an operator should confirm the intended meaning.",
        })
    if any(term in combined_text for term in HISTORICAL_REFERENCES):
        indicators.append({
            "code": "historical_time_reference",
            "label": "Past-event wording",
            "detail": "The report refers to a past time; confirm whether the emergency is still active before dispatch.",
        })

    try:
        created = datetime.strptime(created_at, "%Y-%m-%d %H:%M")
        cutoff = (created - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M")
        recent = db.execute(
            """
            SELECT id, title, description, location, reporter_id, latitude, longitude
            FROM incidents
            WHERE created_at >= ?
            ORDER BY id DESC
            LIMIT 200
            """,
            (cutoff,),
        ).fetchall()
    except (TypeError, ValueError, AttributeError):
        recent = []

    duplicate_match = None
    reporter_recent_count = 0
    location_conflict = None
    for row in recent:
        previous_title = _normalise(row["title"])
        previous_description = _normalise(row["description"])
        previous_location = _normalise(row["location"])
        same_reporter = reporter_id is not None and row["reporter_id"] == reporter_id
        if same_reporter:
            reporter_recent_count += 1

        title_similarity = SequenceMatcher(None, normal_title, previous_title).ratio()
        description_similarity = SequenceMatcher(None, normal_description, previous_description).ratio()
        same_location = bool(normal_location and normal_location == previous_location)
        if location_conflict is None and same_location and latitude is not None and longitude is not None and row["latitude"] is not None and row["longitude"] is not None:
            from math import radians, sin, cos, asin, sqrt
            lat1, lon1, lat2, lon2 = map(radians, (float(latitude), float(longitude), float(row["latitude"]), float(row["longitude"])))
            dlat, dlon = lat2 - lat1, lon2 - lon1
            haversine = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
            distance_km = 6371.0 * 2 * asin(min(1.0, sqrt(haversine)))
            if distance_km > 3.0:
                location_conflict = (row["id"], round(distance_km, 1))
        exact_content = bool(
            normal_title and normal_description
            and normal_title == previous_title
            and normal_description == previous_description
            and (same_location or same_reporter)
        )
        near_duplicate = (
            title_similarity >= 0.92
            and description_similarity >= 0.88
            and (same_location or same_reporter)
        )
        if duplicate_match is None and (exact_content or near_duplicate):
            # Keep scanning the bounded candidate set: later rows may still
            # establish repeated-submission volume or a GPS/text mismatch.
            # A duplicate match must not suppress independent review signals.
            duplicate_match = row["id"]

    if duplicate_match is not None:
        indicators.append({
            "code": "possible_duplicate",
            "label": "Possible duplicate report",
            "detail": f"Similar recent incident #{duplicate_match}; verify before creating duplicate response work.",
        })

    if reporter_id is not None and reporter_recent_count >= 4:
        indicators.append({
            "code": "unusual_report_volume",
            "label": "Repeated recent submissions",
            "detail": "This account has several reports in the last 24 hours; review context without assuming misuse.",
        })

    if location_conflict is not None:
        prior_id, distance_km = location_conflict
        indicators.append({
            "code": "location_coordinate_mismatch",
            "label": "Location text and GPS may not match",
            "detail": f"The same location label appears on incident #{prior_id}, but its GPS point is about {distance_km} km away. Confirm the address and map pin before dispatch.",
        })

    return indicators


def build_incident_assessment(
    db, title, description, location, reporter_id, created_at,
    category, severity, priority, classifier=None, use_model=False,
    latitude=None, longitude=None, reported_category=None,
):
    confidence = _confidence(
        description, category, severity,
        classifier=classifier, use_model=use_model,
    )
    risks = detect_report_risks(
        db, title, description, location, reporter_id, created_at,
        latitude=latitude, longitude=longitude,
    )
    if reported_category and _normalise(reported_category) != _normalise(category):
        risks.append({
            "code": "citizen_ai_category_mismatch",
            "label": "Citizen and AI categories differ",
            "detail": (
                f"The citizen selected {reported_category}, while the AI suggested "
                f"{category}. An operator should review the description and choose "
                "the appropriate category; this difference is not evidence of misuse."
            ),
        })

    # Flag potentially understated severity for human review without silently
    # changing the model's category, severity, priority, or dispatch decision.
    normalized_description = _normalise(description)
    critical_terms = {_normalise(term) for term in CRITICAL_SIGNALS}
    high_terms = {_normalise(term) for term in HIGH_SIGNALS}
    description_terms = set(normalized_description.split())
    critical_match = any(
        term in normalized_description
        for term in critical_terms if " " in term
    ) or bool(description_terms.intersection(
        term for term in critical_terms if " " not in term
    ))
    high_match = any(
        term in normalized_description
        for term in high_terms if " " in term
    ) or bool(description_terms.intersection(
        term for term in high_terms if " " not in term
    ))
    if (critical_match and severity != "Critical") or (
        high_match and severity in {"Low", "Medium"}
    ):
        risks.append({
            "code": "possible_severity_understatement",
            "label": "Emergency wording may indicate higher severity",
            "detail": (
                "The description contains emergency terms that may be more severe "
                "than the current AI severity. A human operator should reassess "
                "urgency; this signal does not automatically change severity."
            ),
        })

    return {
        **confidence,
        "priority_score": int(priority),
        "risk_indicators": risks,
        # Only an authorized human can promote a report to SUSPECTED or CONFIRMED.
        "review_state": "UNVERIFIED",
    }


def format_assessment_reason(reason, assessment):
    category_confidence = assessment["category_confidence"]
    severity_confidence = assessment["severity_confidence"]
    severity_text = (
        f"{severity_confidence}%" if severity_confidence is not None else "not separately estimated"
    )
    lines = [
        reason,
        f"AI confidence: category {category_confidence}% (not calibrated); severity {severity_text}.",
        f"Confidence method: {assessment['method'].replace('_', ' ')}.",
    ]
    if assessment["uncertain"]:
        lines.append("Uncertain prediction: operator confirmation is especially important.")
    lines.append(f"Review state: {assessment['review_state'].replace('_', ' ')}.")
    if assessment["risk_indicators"]:
        labels = ", ".join(item["label"] for item in assessment["risk_indicators"])
        lines.append(f"Report review indicators (not a fraud finding): {labels}.")
    else:
        lines.append("No configured report-risk indicators were detected; this does not prove the report is genuine.")
    return " ".join(lines)
