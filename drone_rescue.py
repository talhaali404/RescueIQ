"""Standalone, rule-based Drone Rescue Simulation module for RescueIQ.
All detections and telemetry are simulated; no real drone hardware is controlled.
"""
import json
import math
import os
import random
import sqlite3
from datetime import datetime, timezone
from flask import Blueprint, jsonify, render_template, request, session, redirect, url_for


drone_bp = Blueprint('drone', __name__)
DB_PATH = os.environ.get(
    'RESCUEIQ_DRONE_DB_PATH',
    os.path.join(os.path.dirname(__file__), 'drone_rescue.db')
)


def db_connect():
    db = sqlite3.connect(DB_PATH, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA busy_timeout=15000')
    db.execute('PRAGMA foreign_keys=ON')
    return db


def distance_meters(lat1, lng1, lat2, lng2):
    """Approximate local distance in metres for mission-boundary checks."""
    mean_lat = math.radians((lat1 + lat2) / 2)
    north_m = (lat2 - lat1) * 111320
    east_m = (lng2 - lng1) * 111320 * math.cos(mean_lat)
    return math.hypot(north_m, east_m)


def init_drone_db():
    with db_connect() as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS drone_missions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
            disaster TEXT NOT NULL, center_lat REAL NOT NULL, center_lng REAL NOT NULL,
            radius_m INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'Active',
            created_at TEXT NOT NULL, completed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS rescue_drones (
            id INTEGER PRIMARY KEY AUTOINCREMENT, mission_id INTEGER NOT NULL,
            name TEXT NOT NULL, latitude REAL NOT NULL, longitude REAL NOT NULL,
            battery INTEGER NOT NULL DEFAULT 100, status TEXT NOT NULL DEFAULT 'Searching',
            coverage REAL NOT NULL DEFAULT 0,
            FOREIGN KEY(mission_id) REFERENCES drone_missions(id)
        );
        CREATE TABLE IF NOT EXISTS simulated_victims (
            id INTEGER PRIMARY KEY AUTOINCREMENT, mission_id INTEGER NOT NULL,
            latitude REAL NOT NULL, longitude REAL NOT NULL,
            condition TEXT NOT NULL, confidence INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'Unlocated', detected_by INTEGER,
            FOREIGN KEY(mission_id) REFERENCES drone_missions(id)
        );
        CREATE INDEX IF NOT EXISTS idx_drone_mission ON rescue_drones(mission_id);
        CREATE INDEX IF NOT EXISTS idx_victim_mission ON simulated_victims(mission_id);
        ''')


@drone_bp.before_request
def admin_guard():
    if not session.get('user_id'):
        return redirect(url_for('login'))
    if session.get('role') != 'admin':
        return redirect(url_for('dashboard'))


@drone_bp.route('/drone-rescue')
def drone_home():
    return render_template('drone_rescue.html')


def mission_payload(db, mission):
    drones = db.execute('SELECT * FROM rescue_drones WHERE mission_id=? ORDER BY id', (mission['id'],)).fetchall()
    victims = db.execute('SELECT * FROM simulated_victims WHERE mission_id=? ORDER BY id', (mission['id'],)).fetchall()
    return {
        'id': mission['id'], 'title': mission['title'], 'disaster': mission['disaster'],
        'center': {'lat': mission['center_lat'], 'lng': mission['center_lng']},
        'radius_m': mission['radius_m'], 'status': mission['status'],
        'created_at': mission['created_at'], 'completed_at': mission['completed_at'],
        'drones': [dict(x) for x in drones], 'victims': [dict(x) for x in victims],
        'found': sum(x['status'] == 'Located' for x in victims), 'total_victims': len(victims)
    }


@drone_bp.route('/api/drone/mission', methods=['GET', 'POST'])
def drone_mission():
    if request.method == 'GET':
        with db_connect() as db:
            mission = db.execute("SELECT * FROM drone_missions ORDER BY id DESC LIMIT 1").fetchone()
            return jsonify({'success': True, 'mission': mission_payload(db, mission) if mission else None})
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'success': False, 'message': 'Invalid mission request.'}), 400
    try:
        lat, lng = float(data.get('lat')), float(data.get('lng'))
        radius = int(data.get('radius_m', 500))
    except (TypeError, ValueError):
        return jsonify({'success': False, 'message': 'Enter valid map coordinates and radius.'}), 400
    if not (-90 <= lat <= 90 and -180 <= lng <= 180 and 100 <= radius <= 3000):
        return jsonify({'success': False, 'message': 'Coordinates or search radius are outside allowed limits.'}), 400
    allowed_disasters = {
        'Building Collapse', 'Flood', 'Fire', 'Earthquake', 'Road Accident'
    }
    disaster = data.get('disaster', 'Building Collapse')
    if not isinstance(disaster, str) or disaster not in allowed_disasters:
        return jsonify({'success': False, 'message': 'Select a valid simulation disaster.'}), 400
    raw_title = data.get('title') or f'{disaster} Search Mission'
    if not isinstance(raw_title, str):
        return jsonify({'success': False, 'message': 'Mission title must be text.'}), 400
    title = raw_title.strip()[:100]
    if not title:
        return jsonify({'success': False, 'message': 'Enter a mission title.'}), 400
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')
    rng = random.Random(f'{lat:.5f}:{lng:.5f}:{now}')
    # Create fictional victim coordinates inside the selected search radius.
    victims = []
    for i in range(4):
        # Align four fictional test targets with the default four scan waypoints
        # so a normal demo reliably demonstrates detections.
        bearing = i * (math.pi / 2)
        distance = radius * 0.45
        dlat = (distance * math.cos(bearing)) / 111320
        dlng = (distance * math.sin(bearing)) / (111320 * max(0.2, math.cos(math.radians(lat))))
        victims.append((lat + dlat, lng + dlng, ['Needs medical aid', 'Possible trapped person', 'Mobile / awaiting assistance'][i % 3], rng.randint(78, 98)))
    with db_connect() as db:
        cur = db.execute('INSERT INTO drone_missions(title,disaster,center_lat,center_lng,radius_m,status,created_at) VALUES(?,?,?,?,?,?,?)', (title, disaster, lat, lng, radius, 'Active', now))
        mid = cur.lastrowid
        for name, dx, dy in [('DRONE-01', -0.001, -0.001), ('DRONE-02', 0.001, 0.001)]:
            db.execute('INSERT INTO rescue_drones(mission_id,name,latitude,longitude,battery,status,coverage) VALUES(?,?,?,?,100,?,0)', (mid, name, lat + dy, lng + dx, 'Searching'))
        db.executemany('INSERT INTO simulated_victims(mission_id,latitude,longitude,condition,confidence) VALUES(?,?,?,?,?)', [(mid, *v) for v in victims])
        mission = db.execute('SELECT * FROM drone_missions WHERE id=?', (mid,)).fetchone()
        return jsonify({'success': True, 'mission': mission_payload(db, mission), 'message': 'Simulation mission created. All victims are fictional test points.'})


@drone_bp.route('/api/drone/scan', methods=['POST'])
def drone_scan():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'success': False, 'message': 'Invalid scan request.'}), 400
    try:
        mission_id, drone_id = int(data.get('mission_id')), int(data.get('drone_id'))
        lat, lng = float(data.get('lat')), float(data.get('lng'))
    except (TypeError, ValueError):
        return jsonify({'success': False, 'message': 'Invalid scan request.'}), 400
    if not (math.isfinite(lat) and math.isfinite(lng)
            and -90 <= lat <= 90 and -180 <= lng <= 180):
        return jsonify({'success': False, 'message': 'Scan coordinates are outside valid geographic limits.'}), 400

    with db_connect() as db:
        # Serialize scan and completion writes so concurrent requests cannot
        # claim the same simulated victim or scan a mission after completion.
        db.execute('BEGIN IMMEDIATE')
        mission = db.execute("SELECT * FROM drone_missions WHERE id=? AND status='Active'", (mission_id,)).fetchone()
        drone = db.execute('SELECT * FROM rescue_drones WHERE id=? AND mission_id=?', (drone_id, mission_id)).fetchone()
        if not mission or not drone:
            return jsonify({'success': False, 'message': 'Active mission or drone not found.'}), 404
        if drone['status'] != 'Searching':
            return jsonify({'success': False, 'message': 'Drone is returning or landed and cannot scan.'}), 409
        mission_distance = distance_meters(
            mission['center_lat'], mission['center_lng'], lat, lng
        )
        if mission_distance > mission['radius_m']:
            return jsonify({
                'success': False,
                'message': 'Scan waypoint must be inside the active mission boundary.'
            }), 400
        if drone['battery'] <= 0:
            return jsonify({'success': False, 'message': 'Drone battery depleted. Return or end mission.'}), 409
        # Detection radius is a simulated 90m sensor range.
        rows = db.execute("SELECT * FROM simulated_victims WHERE mission_id=? AND status='Unlocated'", (mission_id,)).fetchall()
        found = []
        for victim in rows:
            distance = distance_meters(
                lat, lng, victim['latitude'], victim['longitude']
            )
            if distance <= 90:
                claimed = db.execute(
                    "UPDATE simulated_victims SET status='Located',detected_by=? WHERE id=? AND status='Unlocated'",
                    (drone_id, victim['id'])
                )
                if claimed.rowcount:
                    found.append(victim['id'])
        battery = max(0, drone['battery'] - 7)
        coverage = min(100, drone['coverage'] + 18)
        db.execute("UPDATE rescue_drones SET latitude=?,longitude=?,battery=?,coverage=?,status=? WHERE id=?", (lat, lng, battery, coverage, 'Returning' if battery <= 20 else 'Searching', drone_id))
        return jsonify({'success': True, 'new_detections': len(found), 'victim_ids': found, 'battery': battery, 'coverage': coverage, 'message': f'{len(found)} simulated victim(s) located.' if found else 'Area scanned. No simulated victims detected at this waypoint.'})


@drone_bp.route('/api/drone/complete', methods=['POST'])
def drone_complete():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'success': False, 'message': 'Invalid mission.'}), 400
    try: mid = int(data.get('mission_id'))
    except (TypeError, ValueError): return jsonify({'success': False, 'message': 'Invalid mission.'}), 400
    with db_connect() as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute("UPDATE drone_missions SET status='Completed',completed_at=? WHERE id=? AND status='Active'", (datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z'), mid))
        db.execute("UPDATE rescue_drones SET status='Landed' WHERE mission_id=?", (mid,))
        mission = db.execute('SELECT * FROM drone_missions WHERE id=?', (mid,)).fetchone()
        if not mission: return jsonify({'success': False, 'message': 'Mission not found.'}), 404
        return jsonify({'success': True, 'mission': mission_payload(db, mission), 'message': 'Mission completed. Detection results saved.'})


@drone_bp.route('/api/drone/history')
def drone_history():
    with db_connect() as db:
        rows = db.execute('''SELECT m.*, (SELECT COUNT(*) FROM simulated_victims v WHERE v.mission_id=m.id AND v.status='Located') AS found,
        (SELECT COUNT(*) FROM simulated_victims v WHERE v.mission_id=m.id) AS total
        FROM drone_missions m ORDER BY m.id DESC LIMIT 10''').fetchall()
        return jsonify({'success': True, 'missions': [dict(x) for x in rows]})


init_drone_db()
