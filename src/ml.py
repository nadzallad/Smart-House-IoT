import mysql.connector
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
import paho.mqtt.publish as publish
import schedule
import time
from datetime import datetime

# =========================
# MQTT BROKER
# =========================
BROKER = "broker.emqx.io"

# =========================
# MYSQL DATABASE
# =========================
db = mysql.connector.connect(
    host="localhost",
    user="root",
    password="",
    database="smarthome_db"
)

cursor = db.cursor()

# =========================
# DATABASE HELPER
# =========================
def get_db():
    try:
        db.ping(reconnect=True, attempts=3, delay=1)
    except:
        pass
    return db

# =========================
# SAVE LOG
# =========================
def save_log(device, action):
    cursor.execute("""
        INSERT INTO device_logs
        (device_name, action_state)
        VALUES (%s, %s)
    """, (device, action))

    db.commit()
    print(f"[AUTO LOG] {device} -> {action}")

# =========================
# PREDICTION FUNCTION (untuk Jemuran & Kipas)
# =========================
def predict_next_time(device, action):
    # Mengambil seluruh riwayat penggunaan 
    query = """
    SELECT timestamp
    FROM device_logs
    WHERE device_name=%s
    AND action_state=%s
    ORDER BY timestamp
    """

    # membaca hasil query 
    df = pd.read_sql(
        query,
        db,
        params=(device, action)
    )

    # Jika data kurang dari 5 record maka prediksi tidak dilakukan.
    if len(df) < 5:
        print(
            f"[{device}-{action}] Data kurang ({len(df)} data)"
        )
        return None

    # Mengubah kolom timestamp menjadi format datetime
    df["timestamp"] = pd.to_datetime(
        df["timestamp"]
    )

    # Feature
    df["day"] = (
        df["timestamp"]
        .dt.dayofweek
    )

    df["month"] = (
        df["timestamp"]
        .dt.month
    )

    # Target (minutes from midnight), prediksi berupa waktu aktivitas
    df["target_time"] = (
        df["timestamp"].dt.hour * 60
        + df["timestamp"].dt.minute
    )

    # Menentukan fitur input (X)
    X = df[["day", "month"]]

    # Menentukan target output (y)
    y = df["target_time"]

    # Membuat model Random Forest Classifier, dengan 100 decision tree
    model = RandomForestClassifier(
        n_estimators=100,
        random_state=42
    )

    # Melatih model menggunakan data historis.
    model.fit(X, y)

    # Mengambil informasi waktu saat ini
    now = datetime.now()

     # Membuat data baru yang akan diprediksi
    future_data = pd.DataFrame(
        {
            "day": [now.weekday()],
            "month": [now.month]
        }
    )

    # Model memprediksi waktu penggunaan perangkat
    pred_time = int(
        model.predict(
            future_data
        )[0]
    )

    # Mengubah hasil prediksi dari menit, menjadi jam dan menit
    pred_hour = pred_time // 60
    pred_minute = pred_time % 60

    # Mengembalikan hasil prediksi
    return (
        pred_hour,
        pred_minute
    )

# =========================
# BUILD PREDICTIONS UNTUK LAMPU & KIPAS
# =========================
def build_predictions_device(device_name):
    #aksi yang dapat dilakukan
    checks = [
        (device_name, "ON"),
        (device_name, "OFF"),
    ]

    # menyimpan hasil prediksi
    predictions = {}

    # melakukan proses prediksi untuk setiap aksi 
    for device, action in checks:

        # Mengambil data historis penggunaan perangkat
        query = """
        SELECT timestamp
        FROM device_logs
        WHERE device_name=%s
        AND action_state=%s
        ORDER BY timestamp
        """

        df = pd.read_sql(query, get_db(), params=(device, action))

         # Jika jumlah data kurang dari 5 record, model tidak dibuat
        if len(df) < 5:
            print(f"[{device}-{action}] Data kurang ({len(df)} data)")
            continue
        # Mengubah timestamp menjadi format datetime.
        df["timestamp"] = pd.to_datetime(df["timestamp"])

        # Ekstraksi fitur waktu dari timestamp.
        df["day"] = df["timestamp"].dt.dayofweek
        df["month"] = df["timestamp"].dt.month
        df["hour"] = df["timestamp"].dt.hour
        df["minute"] = df["timestamp"].dt.minute

        # Feature yang digunakan untuk prediksi
        X = df[["day", "month"]]

         # Model Random Forest digunakan ntuk memprediksi jam penggunaan perangkat.
        model_hour = RandomForestClassifier(
            n_estimators=100, random_state=0, max_depth=3
        )
        model_hour.fit(X, df["hour"])

        # Model Random Forest digunakan, untuk memprediksi menit penggunaan perangkat.
        model_minute = RandomForestClassifier(
            n_estimators=100, random_state=0, max_depth=3
        )
        model_minute.fit(X, df["minute"])

        # Mengambil informasi waktu saat ini.
        now = datetime.now()
        future_data = pd.DataFrame({
            "day": [now.weekday()],
            "month": [now.month]
        })

        # Prediksi jam dan menit penggunaan perangkat.
        pred_hour = int(
            model_hour.predict(future_data)[0]
            )
        pred_minute = int(
            model_minute.predict(future_data)[0]
            )

        # menyimpan hasil prediksi ke dictionary.
        predictions[f"{device}-{action}"] = {
            "hour": pred_hour,
            "minute": pred_minute
        }

        # Menampilkan hasil prediksi pada terminal.
        print(f"{device} {action} -> prediksi jam {pred_hour}:{pred_minute:02d}")

    # Mengembalikan seluruh hasil prediksi.
    return predictions

# =========================
# JEMURAN PREDICTIONS
# =========================
def get_jemuran_predictions():
    jemuran_open = predict_next_time("jemuran", "OPEN")
    jemuran_close = predict_next_time("jemuran", "CLOSE")
    
    return {
        "jemuran-OPEN": jemuran_open,
        "jemuran-CLOSE": jemuran_close
    }

# =========================
# AUTOMATION ENGINE
# =========================
already_sent = {}

def automation_engine():
    print("\n===================")
    print("SMART ML ENGINE")
    print("===================")

    # ======================
    # JEMURAN
    # ======================
    jemuran_open = predict_next_time("jemuran", "OPEN")
    jemuran_close = predict_next_time("jemuran", "CLOSE")

    # ======================
    # LAMPU
    # ======================
    lamp_predictions = build_predictions_device("lamp")

    # ======================
    # KIPAS 
    # ======================
    kipas_on = predict_next_time("kipas", "ON")
    kipas_off = predict_next_time("kipas", "OFF")
    
    # prediksi untuk kipas sama dengan lampu
    kipas_predictions = build_predictions_device("kipas")

    # Mengambil jam dan menit saat ini
    now = datetime.now()
    current_hour = now.hour
    current_minute = now.minute

    # Mengubah waktu saat ini ke satuan menit
    current_minutes = (now.hour * 60 + now.minute)

    # Menampilkan hasil prediksi perangkat
    print("\nPREDICTION")
    print(f"Jemuran OPEN  : {jemuran_open}")
    print(f"Jemuran CLOSE : {jemuran_close}")
    print(f"Kipas ON      : {kipas_on}")
    print(f"Kipas OFF     : {kipas_off}")
    
    # Tampilkan prediksi lampu
    for key, pred in lamp_predictions.items():
        print(f"{key} : {pred['hour']:02d}:{pred['minute']:02d}")
    
    # Tampilkan prediksi kipas
    for key, pred in kipas_predictions.items():
        print(f"{key} : {pred['hour']:02d}:{pred['minute']:02d}")

    # Menampilkan waktu saat ini
    print(f"\nCURRENT TIME : {current_hour:02d}:{current_minute:02d}")

    # ======================
    # JEMURAN OPEN
    # ======================
    # Memastikan hasil prediksi tersedia
    if jemuran_open is not None:

        # Mengubah hasil prediksi jam-menit mnejadi menit
        jemuran_open_minutes = (jemuran_open[0] * 60 + jemuran_open[1])

        # Membandingkan waktu saat ini dengan prediksi 
        if abs(current_minutes - jemuran_open_minutes) <= 1:
            print("AUTO -> JEMURAN OPEN")

            # Mengirim perintah OPEN ke ESP32 melalui MQTT
            publish.single(
                "smarthouse/command/jemuran",
                "OPEN",
                hostname=BROKER
            )
             # Menyimpan aktivitas ke database
            save_log("jemuran", "OPEN")

    # ======================
    # JEMURAN CLOSE
    # ======================
     # Memastikan hasil prediksi tersedia
    if jemuran_close is not None:

        # Mengubah hasil prediksi jam-menit mnejadi menit
        jemuran_close_minutes = (jemuran_close[0] * 60 + jemuran_close[1])

        # Membandingkan waktu saat ini dengan prediksi 
        if abs(current_minutes - jemuran_close_minutes) <= 1:
            print("AUTO -> JEMURAN CLOSE")

            # Mengirim perintah CLOSE ke ESP32 melalui MQTT
            publish.single(
                "smarthouse/command/jemuran",
                "CLOSE",
                hostname=BROKER
            )

            # Menyimpan aktivitas ke database
            save_log("jemuran", "CLOSE")

    # ======================
    # KIPAS 
    # ======================

    # Memastikan hasil prediksi tersedia
    if kipas_on is not None:

        # Mengubah hasil prediksi jam-menit mnejadi menit
        kipas_on_minutes = (kipas_on[0] * 60 + kipas_on[1])

        # Membandingkan waktu saat ini dengan prediksi 
        if abs(current_minutes - kipas_on_minutes) <= 1:
            print("AUTO -> KIPAS ON")

            # Mengirim perintah OPEN ke ESP32 melalui MQTT
            publish.single(
                "smarthouse/command/kipas",
                "ON",
                hostname=BROKER
            )

            # Menyimpan aktivitas ke database
            save_log("kipas", "ON")

    # Memastikan hasil prediksi tersedia
    if kipas_off is not None:

        # Mengubah hasil prediksi jam-menit mnejadi menit
        kipas_off_minutes = (kipas_off[0] * 60 + kipas_off[1])

        # Membandingkan waktu saat ini dengan prediksi 
        if abs(current_minutes - kipas_off_minutes) <= 1:
            print("AUTO -> KIPAS OFF")

            # Mengirim perintah CLOSE ke ESP32 melalui MQTT
            publish.single(
                "smarthouse/command/kipas",
                "OFF",
                hostname=BROKER
            )

            # Menyimpan aktivitas ke database
            save_log("kipas", "OFF")

    # ======================
    # LAMPU & KIPAS (menggunakan model RandomForest per device)
    # ======================
    topics = {
        "lamp": "smarthouse/command/lamp",
        "kipas": "smarthouse/command/kipas",
        "jemuran": "smarthouse/command/jemuran",
    }

    # Gabungkan semua prediksi berbasis model
    all_predictions = {**lamp_predictions, **kipas_predictions}

    # Melakukan pengecekan pada setiap prediksi.
    for key, pred in all_predictions.items():
        # Memisahkan nama perangkat dan aksi
        device, action = key.split("-", 1)

        # Membuat identitas unik untuk mencegah pengiriman perintah yang sama berulang kali
        sent_key = f"{key}-{now.date()}-{current_hour}-{current_minute}"

         # Jika perintah sudah pernah dikirim,maka proses dilewati.
        if sent_key in already_sent:
            continue
        # Mengecek apakah waktu saat ini, sama dengan prediksi
        if current_hour == pred["hour"] and current_minute == pred["minute"]:
            print(f"AUTO -> {device} {action} jam {current_hour}:{current_minute:02d}")

            # Mengirim perintah ke ESP32
            publish.single(topics[device], action, hostname=BROKER)
            already_sent[sent_key] = True

            # Menyimpan aktivitas ke database
            save_log(device, action)

# Menjadwalkan fungsi automation_engine
schedule.every(1).minutes.do(automation_engine)

print("SMART ML ENGINE RUNNING...")
print("Training model...")

# Menjalankan prediksi pertama kali
automation_engine()

print("\nSystem ready! Running every minute...")

# Menjalankan scheduler secara terus-menerus.
while True:
    schedule.run_pending()
    time.sleep(1)