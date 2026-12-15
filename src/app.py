from flask import Flask, redirect
import paho.mqtt.publish as publish
import mysql.connector
from datetime import datetime
from collections import Counter
import paho.mqtt.client as mqtt
import threading
import socket
import time

app = Flask(__name__)

# =========================
# MQTT CONFIG
# =========================
BROKER = "broker.emqx.io"

# =========================
# MYSQL CONFIG
# =========================
db_config = {
    "host": "localhost",
    "user": "root",
    "password": "",
    "database": "smarthome_db"
}

db = mysql.connector.connect(**db_config)
cursor = db.cursor()

# =========================
# STATUS DEVICE
# =========================
lamp_status = False
kipas_status = False
jemuran_status = False

# =========================
# DATABASE HELPER
# =========================
def get_cursor():
    global db, cursor
    try:
        db.ping(reconnect=True, attempts=3, delay=1)
        cursor = db.cursor()
    except:
        db = mysql.connector.connect(**db_config)
        cursor = db.cursor()
    return cursor

# =========================
# SAVE LOG FUNCTION
# =========================
def save_log(device, action):
    sql = """
    INSERT INTO device_logs
    (device_name, action_state)
    VALUES (%s, %s)
    """
    cur = get_cursor()
    cur.execute(sql, (device, action))
    db.commit()
    print(f"[LOG SAVED] {device} -> {action}")

# =========================
# ML PREDICTION FUNCTION
# =========================
def predict_time(device, action):
    sql = """
    SELECT timestamp
    FROM device_logs
    WHERE device_name=%s
    AND action_state=%s
    """
    cur = get_cursor()
    cur.execute(sql, (device, action))
    data = cur.fetchall()

    if len(data) == 0:
        return "No Data"

    # Using hour-based prediction (simpler)
    hours = []
    for row in data:
        hours.append(row[0].hour)

    prediction = Counter(hours).most_common(1)[0][0]
    return f"{prediction:02d}:00"

# =========================
# JEMURAN MODE FUNCTIONS
# =========================

# Mengambil mode jemuran saat ini
def get_jemuran_mode():
    cur = get_cursor()

    # Mengambil nilai mode jemuran
    cur.execute("""
        SELECT setting_value
        FROM device_settings
        WHERE setting_name='jemuran_mode'
    """)
    data = cur.fetchone()
    if data:
        return data[0]
    return "MANUAL"

# Menyimpan mode jemuran
def save_jemuran_mode(mode):
    cur = get_cursor()

    # Mengubah mode jemuran
    cur.execute("""
        UPDATE device_settings
        SET setting_value=%s
        WHERE setting_name='jemuran_mode'
    """, (mode,))
    # Menyimpan perubahan ke database
    db.commit()

# Memberikan rekomendasi jemuran
def get_jemuran_recommendation():
    #  Jika mode MANUAL
    if get_jemuran_mode() == "MANUAL":
        # Menampilkan rekomendasi berdasarkan hasil prediksi Random Forest
        return (
            f"🧺 Biasanya dibuka "
            f"{predict_time('jemuran','OPEN')} "
            f"dan ditutup "
            f"{predict_time('jemuran','CLOSE')}"
        )

    # Mengambil data status cuaca terakhir
    try:
        cur = get_cursor()
        cur.execute("""
            SELECT action_state
            FROM device_logs
            WHERE device_name='rain'
            ORDER BY timestamp DESC
            LIMIT 1
        """)
        data = cur.fetchone()

        # Jika belum ada data sensor hujan
        if data is None:
            return "☀️ Belum ada data cuaca"

        # Jika sedang hujan
        if data[0] == "RAIN":
            return "🌧️ Sedang hujan. Jangan mengangkat jemuran."

        # Mengambil waktu terakhir kondisi kering
        cur.execute("""
            SELECT timestamp
            FROM device_logs
            WHERE device_name='rain'
            AND action_state='DRY'
            ORDER BY timestamp DESC
            LIMIT 1
        """)
        dry = cur.fetchone()

        if dry is None:
            return "🌤️ Menunggu proses pengeringan."


        # Menghitung lama waktu sejak kondisi kering 
        diff = (datetime.now() - dry[0]).total_seconds()
        if diff >= 14400:  # 4 hours
            return "☀️ Baju kemungkinan sudah kering. Silakan diangkat."
        return "🌤️ Jemuran masih mengering."

    except Exception as e:
        return str(e)

# =========================
# HOME PAGE
# =========================
@app.route("/")
def home():
    # Status text
    lamp_text = "💡 Lampu ON" if lamp_status else "💡 Lampu OFF"
    kipas_text = "🌀 Kipas ON" if kipas_status else "🌀 Kipas OFF"
    jemuran_text = ""
    jemuran_mode = get_jemuran_mode()
    mode_button = "🔄 Pindah ke AUTO" if jemuran_mode == "MANUAL" else "🔄 Pindah ke MANUAL"

    # ML Predictions/recomendation
    lamp_on_prediction = predict_time("lamp", "ON")
    lamp_off_prediction = predict_time("lamp", "OFF")
    kipas_on_prediction = predict_time("kipas", "ON")
    kipas_off_prediction = predict_time("kipas", "OFF")
    jemuran_open_prediction = predict_time("jemuran", "OPEN")
    jemuran_close_prediction = predict_time("jemuran", "CLOSE")
    jemuran_recommendation = get_jemuran_recommendation()

    return f"""
    <html>
    <head>
        <title>Smart Home</title>
        <style>
            body {{
                margin: 0;
                font-family: Arial, sans-serif;
                background: linear-gradient(135deg, #1e3c72, #2a5298);
                color: white;
                text-align: center;
            }}
            .container {{
                padding-top: 30px;
            }}
            h1 {{
                font-size: 42px;
            }}
            .card {{
                width: 320px;
                margin: 20px auto;
                padding: 20px;
                background: rgba(255,255,255,0.15);
                border-radius: 15px;
                box-shadow: 0 4px 10px rgba(0,0,0,0.3);
            }}
            button {{
                width: 230px;
                padding: 15px;
                margin: 5px;
                border: none;
                border-radius: 10px;
                font-size: 16px;
                font-weight: bold;
                cursor: pointer;
            }}
            .btn {{
                background: white;
                color: #1e3c72;
            }}
            .btn-mode {{
                background: orange;
                color: white;
            }}
            .mode {{
                font-size: 18px;
                font-weight: bold;
                color: #FFD700;
            }}
            .prediction p {{
                font-size: 17px;
                margin: 8px;
            }}
            hr {{
                margin: 15px 0;
                border-color: rgba(255,255,255,0.2);
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>🏠 SMART HOME</h1>

            <!-- LAMPU -->
            <div class="card">
                <h2>Lampu</h2>
                <a href="/lamp/toggle">
                    <button class="btn">{lamp_text}</button>
                </a>
            </div>

            <!-- KIPAS -->
            <div class="card">
                <h2>Kipas</h2>
                <a href="/kipas/toggle">
                    <button class="btn">{kipas_text}</button>
                </a>
            </div>

            <!-- JEMURAN -->
            <div class="card">
                <h2>Jemuran</h2>
                <p class="mode">Mode : {jemuran_mode}</p>
                <a href="/jemuran/toggle">
                    <button class="btn">{jemuran_text}</button>
                </a>
                <br>
                <a href="/jemuran/mode">
                    <button class="btn-mode">{mode_button}</button>
                </a>
                <hr>
                <p style="font-size:16px;font-weight:bold;margin-top:10px;">
                    {jemuran_recommendation}
                </p>
            </div>

            <!-- ML PREDICTION/RECOMENDATION -->
            <div class="card prediction">
                <h2>🤖 Smart Prediction</h2>
                <p>💡 Lamp ON : {lamp_on_prediction}</p>
                <p>💡 Lamp OFF : {lamp_off_prediction}</p>
                <p>🌀 Kipas ON : {kipas_on_prediction}</p>
                <p>🌀 Kipas OFF : {kipas_off_prediction}</p>
            </div>
        </div>
    </body>
    </html>
    """

# =========================
# LAMP ROUTES
# =========================
@app.route("/lamp/toggle")
def lamp_toggle():
    global lamp_status
    lamp_status = not lamp_status
    action = "ON" if lamp_status else "OFF"
    publish.single("smarthouse/command/lamp", action, hostname=BROKER)
    save_log("lamp", action)
    return redirect("/")

# =========================
# KIPAS ROUTES
# =========================
@app.route("/kipas/toggle")
def kipas_toggle():
    global kipas_status
    kipas_status = not kipas_status
    action = "ON" if kipas_status else "OFF"
    publish.single("smarthouse/command/kipas", action, hostname=BROKER)
    save_log("kipas", action)
    return redirect("/")

# =========================
# JEMURAN ROUTES
# =========================
@app.route("/jemuran/toggle")
def jemuran_toggle():
    global jemuran_status
    if get_jemuran_mode() == "MANUAL":
        jemuran_status = not jemuran_status
        action = "OPEN" if jemuran_status else "CLOSE"
        publish.single("smarthouse/command/jemuran", action, hostname=BROKER)
        save_log("jemuran", action)
    return redirect("/")

@app.route("/jemuran/mode")
def jemuran_mode_toggle():
    current_mode = get_jemuran_mode()
    if current_mode == "MANUAL":
        new_mode = "AUTO"
        publish.single("smarthouse/command/jemuran", "AUTO", hostname=BROKER)
    else:
        new_mode = "MANUAL"
        publish.single("smarthouse/command/jemuran", "MANUAL", hostname=BROKER)

    save_jemuran_mode(new_mode)
    save_log("jemuran_mode", new_mode)
    return redirect("/")

# =========================
# MQTT SUBSCRIBER
# =========================
def on_connect(client, userdata, flags, rc):
    print("MQTT SUBSCRIBER CONNECTED, RC =", rc)
    client.subscribe("smarthouse/status/jemuran")
    client.subscribe("smarthouse/status/rain")

def on_message(client, userdata, msg):
    topic = msg.topic
    payload = msg.payload.decode().strip()
    print(f"[MQTT] {topic} -> {payload}")

    try:
        if topic == "smarthouse/status/jemuran":
            save_log("jemuran", payload)
        elif topic == "smarthouse/status/rain":
            save_log("rain", payload)
    except Exception as e:
        print(f"[SAVE LOG ERROR] {e}")

mqtt_client = mqtt.Client()
mqtt_client.on_connect = on_connect
mqtt_client.on_message = on_message

def mqtt_worker():
    while True:
        try:
            print(f"Connecting MQTT subscriber -> {BROKER}")
            ip = socket.gethostbyname(BROKER)
            print(f"Broker IP : {ip}")
            mqtt_client.connect(BROKER, 1883, 60)
            mqtt_client.loop_forever()
        except Exception as e:
            print(f"[MQTT ERROR] {e}")
            print("Retry in 5 seconds...")
            time.sleep(5)

threading.Thread(target=mqtt_worker, daemon=True).start()

# =========================
# RUN SERVER
# =========================
if __name__ == "__main__":
    print("=" * 40)
    print("SMART HOME SERVER STARTING...")
    print("=" * 40)
    print("MYSQL CONNECTED")
    print(f"MQTT Broker: {BROKER}")
    print(f"Web Server: http://0.0.0.0:5000")
    print("=" * 40)
    app.run(host="0.0.0.0", port=5000, debug=False)