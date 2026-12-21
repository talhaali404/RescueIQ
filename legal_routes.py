from datetime import datetime, timezone
from flask import Blueprint, render_template

legal_bp = Blueprint("legal", __name__)
LAST_UPDATED = datetime.now(timezone.utc).strftime("%Y-%m-%d")


@legal_bp.route("/about")
def about():
    return render_template("about.html", last_updated=LAST_UPDATED)


@legal_bp.route("/privacy")
def privacy():
    return render_template("privacy.html", last_updated=LAST_UPDATED)


@legal_bp.route("/terms")
def terms():
    return render_template("terms.html", last_updated=LAST_UPDATED)


@legal_bp.route("/disclaimer")
def disclaimer():
    return render_template("disclaimer.html", last_updated=LAST_UPDATED)


@legal_bp.route("/contact")
def contact():
    return render_template("contact.html", last_updated=LAST_UPDATED)