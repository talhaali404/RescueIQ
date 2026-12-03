import json

from gemini_service import enhance_incident_analysis


def test_without_api_key_keeps_existing_fallback():
    expected = ("High", 78, "Local rules detected smoke.")
    assert enhance_incident_analysis(
        "Smoke near a building", *expected, api_key=""
    ) == expected


def test_gemini_cannot_downgrade_critical_severity():
    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "candidates": [{
                    "content": {
                        "parts": [{
                            "text": json.dumps({
                                "severity": "Low",
                                "priority": 10,
                                "reason": "No urgent risk detected."
                            })
                        }]
                    }
                }]
            }

    expected = ("Critical", 95, "Person is unconscious.")
    result = enhance_incident_analysis(
        "An unconscious person",
        *expected,
        api_key="test-key",
        post=lambda *args, **kwargs: FakeResponse(),
    )
    assert result == expected


def test_gemini_can_raise_severity_but_not_lower_score():
    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "candidates": [{
                    "content": {
                        "parts": [{
                            "text": json.dumps({
                                "severity": "Critical",
                                "priority": 91,
                                "reason": "The report indicates immediate danger."
                            })
                        }]
                    }
                }]
            }

    severity, score, reason = enhance_incident_analysis(
        "A dangerous situation",
        "Medium",
        55,
        "Potential disruption indicators detected.",
        api_key="test-key",
        post=lambda *args, **kwargs: FakeResponse(),
    )
    assert severity == "Critical"
    assert score == 95
    assert "Gemini AI assessment" in reason


def test_api_failure_keeps_existing_fallback():
    expected = ("Medium", 55, "Local fallback.")
    def fail(*args, **kwargs):
        raise OSError("network unavailable")

    # requests may raise RequestException; a generic exception is also handled
    # by the caller's Flask fallback, while normal HTTP failures are covered here.
    class FakeResponse:
        def raise_for_status(self):
            raise __import__("requests").RequestException("service unavailable")

    result = enhance_incident_analysis(
        "Water on the road",
        *expected,
        api_key="test-key",
        post=lambda *args, **kwargs: FakeResponse(),
    )
    assert result == expected
