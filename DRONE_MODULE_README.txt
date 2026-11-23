RESCUEIQ - DRONE RESCUE SIMULATION MODULE

INTEGRATION
- Added separate module: drone_rescue.py
- Added separate database: drone_rescue.db (created automatically)
- Added page: templates/drone_rescue.html
- Added styles: static/css/drone.css
- Added frontend logic: static/js/drone.js
- Registered drone_bp in app.py
- Added admin navigation link in templates/base.html

FEATURES
1. Create a mission with disaster type, map coordinates and scan radius.
2. Deploy two virtual drones.
3. View drone markers and fictional search points on a Leaflet map.
4. Click the map to select a scan waypoint, or use generated waypoints.
5. Scan within a simulated 90 metre detection radius.
6. Track battery, coverage, drone state and detected test victims.
7. End mission and save mission history.
8. Separate SQLite database; existing incident and Butterfly databases are not modified.

RUN
1. Extract the full project ZIP.
2. Install dependencies: pip install -r requirements.txt
3. Run: python app.py
4. Sign in as an administrator.
5. Click "Drone Rescue" in the top navigation.

DEFAULT DEMO LOCATION
Hyderabad, Sindh: 25.3960, 68.3578
You can change coordinates to any valid latitude/longitude.

IMPORTANT LIMITATION
This is a software-only academic simulation. Drones, battery telemetry, victim coordinates,
confidence values and detections are fictional. It does not connect to real drones, thermal
cameras, GPS devices, emergency services or real victim records. Leaflet map tiles need internet.
