"""Optional Gemini-powered incident triage for RescueIQ.

The existing local ML/rule-based analysis remains the safety baseline. Gemini
may raise a severity level and provide a clearer reason, but it cannot lower
the locally detected severity. If the key, network, or API is unavailable,
the original analysis is returned unchanged.
"""
import json
import os

import requests

SEVERITY_RANK = {"Low": 1, "Medium": 2, "High": 3, "Critical": 4}
SEVERITY_SCORE = {"Low": 25, "Medium": 55, "High": 78, "Critical": 95}
VALID_SEVERITIES = set(SEVERITY_RANK)


def enhance_incident_analysis(
    description,
    fallback_severity,
    fallback_score,
    fallback_reason,
    *,
    api_key=None,
    post=None,
):
    """Enhance the baseline assessment with Gemini, failing safely offline."""
    key = api_key or os.getenv("GEMINI_API_KEY")
    if not key:
        return fallback_severity, fallback_score, fallback_reason

    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    endpoint = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent"
    )
    prompt = (
        "You are an emergency incident triage assistant. Assess only the "
        "description provided. Return JSON with exactly these fields: "
        '{"severity":"Low|Medium|High|Critical","priority":0,'
        '"reason":"short explanation"}. Do not invent facts. Use Critical '
        "for immediate threats to life, High for urgent danger, Medium for "
        "moderate disruption, and Low only when no urgent risk is described. "
        "This is decision support; a human dispatcher makes final decisions.\n"
        f"Incident description: {description[:4000]}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }

    try:
        sender = post or requests.post
        response = sender(
            endpoint,
            headers={"x-goog-api-key": key, "Content-Type": "application/json"},
            json=payload,
            timeout=float(os.getenv("GEMINI_TIMEOUT_SECONDS", "8")),
        )
        response.raise_for_status()
        data = response.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        result = json.loads(text)

        suggested = result.get("severity")
        if suggested not in VALID_SEVERITIES:
            return fallback_severity, fallback_score, fallback_reason

        # A lower Gemini severity must not alter any part of the local
        # safety assessment, including its score or explanation.
        if SEVERITY_RANK[suggested] < SEVERITY_RANK.get(fallback_severity, 1):
            return fallback_severity, fallback_score, fallback_reason

        # Never let a probabilistic model reduce a locally detected risk.
        severity = (
            suggested
            if SEVERITY_RANK[suggested] > SEVERITY_RANK.get(fallback_severity, 1)
            else fallback_severity
        )
        model_score = result.get("priority", SEVERITY_SCORE[severity])
        try:
            model_score = max(0, min(100, int(model_score)))
        except (TypeError, ValueError):
            model_score = SEVERITY_SCORE[severity]
        score = max(
            int(fallback_score),
            model_score,
            SEVERITY_SCORE[severity],
        )
        reason = str(result.get("reason") or fallback_reason).strip()[:400]
        if severity == fallback_severity and fallback_reason:
            reason = f"{fallback_reason} Gemini assessment: {reason}"
        else:
            reason = f"Gemini AI assessment: {reason}"
        return severity, score, reason

    except Exception:
        # Do not expose API keys or fail incident reporting when Gemini is down.
        # This also covers malformed provider responses and unexpected client errors.
        return fallback_severity, fallback_score, fallback_reason
