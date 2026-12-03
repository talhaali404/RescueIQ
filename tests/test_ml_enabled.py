"""Optional ML-enabled smoke tests.

The base test matrix may skip these when scikit-learn is not installed.
The dedicated ml-test CI job asserts that the classifier is actually available.
"""
import pytest

import app as rescueiq


@pytest.mark.skipif(
    not rescueiq.ML_AVAILABLE or rescueiq.classifier is None,
    reason="Optional scikit-learn dependencies are not installed",
)
def test_ml_classifier_is_loaded_and_predicts_known_categories():
    assert rescueiq.classifier is not None

    fire_category, _, _, _ = rescueiq.analyze_incident(
        "A building is burning and thick smoke is coming from the kitchen"
    )
    medical_category, _, _, _ = rescueiq.analyze_incident(
        "A person is unconscious and needs an ambulance"
    )

    assert fire_category == "Fire"
    assert medical_category == "Medical"
