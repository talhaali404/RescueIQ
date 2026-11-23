from pathlib import Path


def test_rescueiq_app_exists():
    project_root = Path(__file__).resolve().parent.parent
    app_file = project_root / "app.py"

    assert app_file.exists()


def test_rescueiq_app_not_empty():
    project_root = Path(__file__).resolve().parent.parent
    app_file = project_root / "app.py"

    assert app_file.stat().st_size > 0