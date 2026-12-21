
import os
import json
import sqlite3

from flask import (
    Blueprint, render_template, request,
    jsonify, session, redirect, url_for
)

butterfly_bp = Blueprint("butterfly", __name__)

DB_PATH = os.environ.get(
    "RESCUEIQ_BUTTERFLY_DB_PATH",
    os.path.join(os.path.dirname(__file__), "butterfly_effect.db")
)


# Independent database for Butterfly Effect Engine
def init_butterfly_db():
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS butterfly_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scenario TEXT NOT NULL,
                events TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)


# Rule-based disaster impact scenarios.
# These are hypothetical simulations, not real-world predictions.

SCENARIOS = {

    "Flood": [
        {
            "event": "Heavy Flooding",
            "risk": "High",
            "impact": "Water levels rise and residential areas may become flooded.",
            "consequence": "People may become stranded and buildings may suffer water damage.",
            "action": "Monitor flood-prone locations and issue early warnings.",
            "prevention": "Improve drainage systems and avoid construction in high-risk flood zones."
        },
        {
            "event": "Road Blockage",
            "risk": "High",
            "impact": "Floodwater may cover roads and make rescue routes unavailable.",
            "consequence": "Emergency vehicles may be unable to reach affected locations.",
            "action": "Identify alternative rescue routes.",
            "prevention": "Prepare alternative routes and monitor road conditions."
        },
        {
            "event": "Ambulance Delay",
            "risk": "Critical",
            "impact": "Blocked roads may delay emergency medical response.",
            "consequence": "Patients may experience delayed medical assistance.",
            "action": "Reassign nearby available emergency teams.",
            "prevention": "Pre-position ambulances in safer locations."
        },
        {
            "event": "Hospital Pressure",
            "risk": "High",
            "impact": "Hospitals may receive more patients during flooding.",
            "consequence": "Medical staff, beds and emergency supplies may become limited.",
            "action": "Coordinate with alternate hospitals.",
            "prevention": "Prepare emergency beds, supplies and additional medical staff."
        }
    ],

    "Fire": [
        {
            "event": "Major Fire",
            "risk": "High",
            "impact": "Fire may spread to nearby buildings and facilities.",
            "consequence": "Property damage and injuries may increase.",
            "action": "Dispatch fire response teams.",
            "prevention": "Install fire alarms and maintain fire safety equipment."
        },
        {
            "event": "Smoke Spread",
            "risk": "High",
            "impact": "Smoke may spread into nearby residential and commercial areas.",
            "consequence": "People may experience breathing difficulties.",
            "action": "Issue evacuation and safety warnings.",
            "prevention": "Maintain smoke detection systems and clear evacuation routes."
        },
        {
            "event": "Road Congestion",
            "risk": "Medium",
            "impact": "Traffic congestion may affect emergency vehicle movement.",
            "consequence": "Firefighters and ambulances may face delays.",
            "action": "Identify alternative emergency routes.",
            "prevention": "Plan emergency access routes and traffic control procedures."
        },
        {
            "event": "Medical Emergencies",
            "risk": "Critical",
            "impact": "People affected by smoke and fire may need medical assistance.",
            "consequence": "Nearby medical facilities may face increased patient demand.",
            "action": "Prepare additional medical response teams.",
            "prevention": "Conduct evacuation drills and maintain emergency medical supplies."
        }
    ],

    "Earthquake": [
        {
            "event": "Earthquake",
            "risk": "Critical",
            "impact": "Ground movement may damage buildings and infrastructure.",
            "consequence": "People and property may be exposed to serious danger.",
            "action": "Identify potentially affected areas.",
            "prevention": "Follow earthquake-resistant construction standards."
        },
        {
            "event": "Building Damage",
            "risk": "High",
            "impact": "Buildings may partially or completely collapse.",
            "consequence": "People may become trapped under debris.",
            "action": "Prepare search and rescue teams.",
            "prevention": "Inspect buildings and strengthen vulnerable structures."
        },
        {
            "event": "Road Damage",
            "risk": "High",
            "impact": "Roads and bridges may become damaged or inaccessible.",
            "consequence": "Emergency teams may face transportation difficulties.",
            "action": "Check alternative routes.",
            "prevention": "Inspect critical infrastructure and plan alternate routes."
        },
        {
            "event": "Medical Resource Shortage",
            "risk": "Critical",
            "impact": "Large numbers of injured people may require emergency care.",
            "consequence": "Hospitals may experience shortages of beds and medical supplies.",
            "action": "Coordinate additional medical resources.",
            "prevention": "Maintain emergency medical reserves and disaster response plans."
        }
    ],

    "Cyclone": [
        {
            "event": "Severe Cyclone",
            "risk": "Critical",
            "impact": "Strong winds and heavy rainfall may affect coastal and nearby areas.",
            "consequence": "Buildings, electricity infrastructure and public facilities may be damaged.",
            "action": "Activate cyclone warnings and emergency response teams.",
            "prevention": "Monitor weather warnings and prepare safe evacuation shelters."
        },
        {
            "event": "Coastal Flooding",
            "risk": "Critical",
            "impact": "Storm surge and heavy rainfall may cause coastal flooding.",
            "consequence": "Homes and roads may become submerged.",
            "action": "Move people away from vulnerable coastal locations.",
            "prevention": "Establish evacuation zones and improve coastal protection."
        },
        {
            "event": "Power and Communication Failure",
            "risk": "High",
            "impact": "Strong winds may damage power lines and communication infrastructure.",
            "consequence": "Residents and emergency teams may lose access to important communication services.",
            "action": "Activate backup communication and power systems.",
            "prevention": "Maintain backup generators and emergency communication equipment."
        },
        {
            "event": "Emergency Shelter Pressure",
            "risk": "High",
            "impact": "Evacuated residents may require temporary accommodation.",
            "consequence": "Shelters may face shortages of food, water and medical supplies.",
            "action": "Coordinate additional shelter and relief resources.",
            "prevention": "Prepare emergency shelters and maintain essential supply reserves."
        }
    ],

    "Building Collapse": [
        {
            "event": "Structural Failure",
            "risk": "Critical",
            "impact": "A building may partially or completely collapse due to structural failure.",
            "consequence": "Occupants and nearby people may be trapped or injured.",
            "action": "Secure the surrounding area and alert rescue services.",
            "prevention": "Conduct structural inspections and follow building safety standards."
        },
        {
            "event": "People Trapped Under Debris",
            "risk": "Critical",
            "impact": "People may become trapped beneath collapsed building materials.",
            "consequence": "Rescue operations may become urgent and complex.",
            "action": "Deploy trained search and rescue teams.",
            "prevention": "Maintain building safety inspections and emergency evacuation plans."
        },
        {
            "event": "Access Route Blockage",
            "risk": "High",
            "impact": "Debris may block nearby roads and emergency access points.",
            "consequence": "Rescue vehicles may experience delays reaching the site.",
            "action": "Identify safe alternative access routes.",
            "prevention": "Keep emergency access routes clear and prepare traffic diversion plans."
        },
        {
            "event": "Medical Emergency Pressure",
            "risk": "Critical",
            "impact": "Multiple injured people may require urgent medical treatment.",
            "consequence": "Nearby hospitals may face increased demand for emergency services.",
            "action": "Coordinate ambulances and additional medical teams.",
            "prevention": "Maintain emergency medical supplies and hospital disaster response plans."
        }
    ]
}


@butterfly_bp.before_request
def protect_butterfly_engine():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        return redirect(url_for("dashboard"))


@butterfly_bp.route("/butterfly-effect")
def butterfly_home():
    return render_template("butterfly_effect.html")


@butterfly_bp.route("/api/butterfly/analyze", methods=["POST"])
def analyze_butterfly():

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "Invalid disaster scenario."
        }), 400
    scenario = data.get("scenario", "")

    if not isinstance(scenario, str):
        return jsonify({
            "success": False,
            "message": "Invalid disaster scenario."
        }), 400

    scenario = scenario.strip()

    if scenario not in SCENARIOS:
        return jsonify({
            "success": False,
            "message": "Please select a valid disaster scenario."
        }), 400

    events = SCENARIOS[scenario]

    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            INSERT INTO butterfly_runs (scenario, events)
            VALUES (?, ?)
        """, (scenario, json.dumps(events)))

    return jsonify({
        "success": True,
        "scenario": scenario,
        "simulation_only": True,
        "events": events,
        "message": "Disaster chain simulation completed."
    })


@butterfly_bp.route("/api/butterfly/history")
def butterfly_history():

    with sqlite3.connect(DB_PATH) as db:
        db.row_factory = sqlite3.Row

        rows = db.execute("""
            SELECT id, scenario, events, created_at
            FROM butterfly_runs
            ORDER BY id DESC
            LIMIT 20
        """).fetchall()

    return jsonify([
        {
            "id": row["id"],
            "scenario": row["scenario"],
            "events": json.loads(row["events"]),
            "created_at": row["created_at"]
        }
        for row in rows
    ])


RISK_SCORE = {"Low": 20, "Medium": 40, "High": 70, "Critical": 100}

def _impact_score(events):
    return round(sum(RISK_SCORE.get(e.get("risk"), 20) for e in events) / len(events)) if events else 0

@butterfly_bp.route("/api/butterfly/compare", methods=["POST"])
def compare_butterfly():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "Invalid scenario comparison request."}), 400
    first, second = data.get("scenario_a"), data.get("scenario_b")
    if (
        not isinstance(first, str) or not isinstance(second, str)
        or first not in SCENARIOS or second not in SCENARIOS or first == second
    ):
        return jsonify({"success": False, "message": "Select two different valid disasters."}), 400
    result = []
    for name in (first, second):
        events = SCENARIOS[name]
        result.append({"scenario": name, "score": _impact_score(events), "stages": len(events), "critical": sum(e["risk"] == "Critical" for e in events)})
    return jsonify({"success": True, "comparison": result})

@butterfly_bp.route("/api/butterfly/history/<int:run_id>")
def butterfly_run_detail(run_id):
    with sqlite3.connect(DB_PATH) as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT id, scenario, events, created_at FROM butterfly_runs WHERE id=?", (run_id,)).fetchone()
    if row is None:
        return jsonify({"success": False, "message": "Simulation not found."}), 404
    events = json.loads(row["events"])
    return jsonify({"success": True, "record": {"id": row["id"], "scenario": row["scenario"], "events": events, "created_at": row["created_at"], "score": _impact_score(events)}})

@butterfly_bp.route("/api/butterfly/analytics")
def butterfly_analytics():
    with sqlite3.connect(DB_PATH) as db:
        db.row_factory = sqlite3.Row
        total = db.execute("SELECT COUNT(*) AS n FROM butterfly_runs").fetchone()["n"]
        rows = db.execute("SELECT scenario, events FROM butterfly_runs ORDER BY id DESC LIMIT 100").fetchall()
    counts, scores = {}, []
    for row in rows:
        counts[row["scenario"]] = counts.get(row["scenario"], 0) + 1
        scores.append(_impact_score(json.loads(row["events"])))
    return jsonify({"success": True, "total": total, "recent_analyzed": len(rows), "scenario_counts": counts, "average_impact": round(sum(scores)/len(scores)) if scores else 0})


init_butterfly_db()
