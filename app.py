from flask import Flask, render_template, request, jsonify, redirect, url_for, session, abort
from rdflib import Graph
from flask import session
import uuid
from datetime import datetime, timedelta
from sparql.queries import ParkingQueryEngine
import os

app = Flask(__name__)

app.secret_key = os.environ.get('FLASK_SECRET_KEY') or 'dev-key-please-change-for-production'

# Initialize the query engine
query_engine = ParkingQueryEngine(
    ontology_path="data/parking_ontology.ttl",
    locations_path="data/parking_locations.ttl",
    sensor_path="data/sensor_data.xml"
)

@app.route('/')
def home():
    return render_template('home.html')

@app.route('/state-selection')
def state_selection():
    states = query_engine.get_all_states()
    return render_template('state_selection.html', states=states)

# ── FIXED: merged the two duplicate /parking-spots routes into one ──
@app.route('/parking-spots')
def parking_spots():
    state_uri = request.args.get('state')
    if not state_uri:
        return "State not specified", 400

    parking_data = query_engine.get_parking_by_state(state_uri)

    # Build reserved-count dict from active session reservations
    now = datetime.now()
    active_reservations = session.get('reservations', [])
    reserved_counts = {}
    for res in active_reservations:
        # Only count reservations that have not yet expired
        res_end = datetime.fromisoformat(res['end_time'])
        if res_end > now:
            pid = res['parking_id']
            reserved_counts[pid] = reserved_counts.get(pid, 0) + 1

    # Subtract active reservations from each parking slot's availability
    for parking in parking_data:
        reserved = reserved_counts.get(parking['id'], 0)
        parking['available_spaces'] = max(0, parking['available_spaces'] - reserved)

    # Clean state name for display (strip namespace prefix)
    state_name = state_uri.split('#')[-1]

    return render_template('parking_spots.html', parking_data=parking_data,
                           state=state_uri, state_name=state_name)

@app.route('/api/parking-availability')
def parking_availability():
    parking_id = request.args.get('id')
    availability = query_engine.get_parking_availability(parking_id)
    return jsonify(availability)

@app.route('/api/nearby-parking')
def nearby_parking():
    lat = float(request.args.get('lat'))
    lng = float(request.args.get('lng'))
    radius = float(request.args.get('radius', 5))
    results = query_engine.get_nearby_parking(lat, lng, radius)
    return jsonify(results)

@app.route('/reserve-parking/<parking_id>')
def reserve_parking(parking_id):
    parking_info = query_engine.get_parking_by_id(parking_id)
    if not parking_info:
        abort(404, description="Parking location not found")

    session['pending_reservation'] = {
        'parking_id': parking_id,
        'parking_info': parking_info
    }

    return redirect(url_for('payment', parking_id=parking_id))

@app.route('/payment')
def payment():
    parking_id = request.args.get('parking_id')
    parking_info = query_engine.get_parking_by_id(parking_id)
    if not parking_info:
        abort(404, description="Parking location not found")

    # ── FIXED: subtract active reservations so payment page shows correct count ──
    now = datetime.now()
    active_reservations = session.get('reservations', [])
    reserved = sum(
        1 for res in active_reservations
        if res['parking_id'] == parking_id
        and datetime.fromisoformat(res['end_time']) > now
    )
    parking_info['available_spaces'] = max(0, parking_info['available_spaces'] - reserved)

    return render_template("payment.html", parking=parking_info)

@app.route('/process-payment', methods=['POST'])
def process_payment():
    if 'pending_reservation' not in session:
        abort(400, description="No pending reservation")

    reservation_data = session['pending_reservation']
    parking_id = reservation_data['parking_id']
    parking_info = reservation_data['parking_info']

    vehicle_number = request.form.get('vehicle_number')
    duration = int(request.form.get('duration', 30))

    reservation_id = str(uuid.uuid4())
    start_time = datetime.now()
    end_time = start_time + timedelta(minutes=duration)

    if 'reservations' not in session:
        session['reservations'] = []

    # Append new reservation
    reservations = session['reservations']
    reservations.append({
        'id': reservation_id,
        'parking_id': parking_id,
        'vehicle_number': vehicle_number,
        'duration': duration,
        'start_time': start_time.isoformat(),
        'end_time': end_time.isoformat(),
        'status': 'active',
        'parking_info': parking_info
    })
    # ── FIXED: reassign so Flask detects the session mutation ──
    session['reservations'] = reservations
    session.modified = True

    session.pop('pending_reservation', None)

    return redirect(url_for('history'))

@app.route('/history')
def history():
    now = datetime.now()
    reservations = session.get('reservations', [])

    active_reservations = []
    past_reservations = []

    for res in reservations:
        res_start = datetime.fromisoformat(res['start_time'])
        res_end = datetime.fromisoformat(res['end_time'])

        res_data = {
            **res,
            'start_time': res_start,
            'end_time': res_end
        }

        if res_end > now:
            active_reservations.append(res_data)
        else:
            past_reservations.append(res_data)

    return render_template('history.html',
                           active_reservations=active_reservations,
                           past_reservations=past_reservations,
                           now=now)

@app.route('/update-availability', methods=['POST'])
def update_availability():
    parking_id = request.json.get('parking_id')
    spaces_reserved = request.json.get('spaces', 1)
    return jsonify({
        'success': True,
        'available': max(0, query_engine.get_parking_availability(parking_id).get('available', 0) - spaces_reserved)
    })

if __name__ == '__main__':
    app.run(debug=True)
