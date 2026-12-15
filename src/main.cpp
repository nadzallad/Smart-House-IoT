#include <WiFi.h>
#include <PubSubClient.h>
#include <ESP32Servo.h>

// ======================
// PIN DEFINITIONS
// ======================
#define RELAY_PIN 23      // Lampu
#define FAN_PIN 4         // Kipas 
#define SERVO_PIN 18      // Jemuran
#define RAIN_DO_PIN 26    // Sensor hujan digital
#define RAIN_AO_PIN 34    // Sensor hujan analog

// ======================
// WIFI CONFIGURATION
// ======================
const char* ssid = "nay";
const char* password = "nayayayay";

// ======================
// MQTT CONFIGURATION
// ======================
const char* mqtt_server = "broker.emqx.io";

WiFiClient espClient;
PubSubClient client(espClient);

// ======================
// SERVO CONFIGURATION
// ======================
Servo jemuranServo;
#define SERVO_OPEN  90
#define SERVO_CLOSE 0

// ======================
// STATE VARIABLES
// ======================
bool lampState = false;
bool fanState = false;
bool autoJemuran = true;     // Default AUTO
bool statusHujan = false;    // Status hujan terakhir
bool jemuranPosisi = false;  // false = tertutup, true = terbuka (agar tidak gerak berulang)
unsigned long previousMillis = 0;
const long interval = 5000;  // untuk blink fan saat hujan

// ======================
// WIFI SETUP
// ======================
void setupWiFi() {
    Serial.println();
    Serial.print("Connecting to: ");
    Serial.println(ssid);

    WiFi.mode(WIFI_STA);
    WiFi.disconnect();
    delay(1000);
    WiFi.begin(ssid, password);

    int count = 0;
    while (WiFi.status() != WL_CONNECTED) {
        delay(500);
        Serial.print(".");
        count++;
        if (count > 20) {
            Serial.println();
            Serial.print("WiFi Status: ");
            Serial.println(WiFi.status());
            count = 0;
        }
    }
    Serial.println();
    Serial.println("WiFi Connected");
    Serial.print("IP : ");
    Serial.println(WiFi.localIP());
}

// ======================
// FUNGSI UNTUK MENGATUR JEMURAN (DENGAN UPDATE POSISI)
// ======================
void setJemuran(bool buka) {
    // Jika perintah membuka jemuran diterima, dan kondisi saat ini menutup
    if (buka && !jemuranPosisi) {

        // Menggerakkan servo ke posisi terbuka
        jemuranServo.write(SERVO_OPEN);

        // Memperbarui status jemuran
        jemuranPosisi = true;

        // Mengirim status OPEN ke MQTT
        client.publish("smarthouse/status/jemuran", "OPEN");
        Serial.println("Jemuran -> BUKA");
    } 
    else if (!buka && jemuranPosisi) {
        // Menggerakkan servo ke posisi terbuka
        jemuranServo.write(SERVO_CLOSE);

        // Memperbarui status jemuran
        jemuranPosisi = false;

        // Mengirim status CLOSE ke MQTT
        client.publish("smarthouse/status/jemuran", "CLOSE");
        Serial.println("Jemuran -> TUTUP");
    }
}

// ======================
// UPDATE JEMURAN BERDASARKAN SENSOR HUJAN (AUTO MODE)
// ======================
void updateJemuranByRain(bool hujan) {
    if (autoJemuran) {
        if (hujan) {
            setJemuran(false);  // tutup saat hujan
        } else {
            setJemuran(true);   // buka saat kering
        }
    }
}

// ======================
// MQTT CALLBACK
// ======================
void callback(char* topic, byte* payload, unsigned int length) {
    
     // Mengubah payload dan topic MQTT menjadi String
    String message = "";
    for (int i = 0; i < length; i++)
        message += (char)payload[i];
    String topicStr = String(topic);

    // Menampilkan topic dan pesan yang diterima
    Serial.print("Topic : ");
    Serial.println(topicStr);
    Serial.print("Message : ");
    Serial.println(message);

    // ======================
    // LAMPU CONTROL
    // ======================
    if (topicStr == "smarthouse/command/lamp") {

        // Jika menerima perintah ON
        if (message == "ON") {
            // Simpan status lampu
            lampState = true;
            // Aktifkan relay lampu
            digitalWrite(RELAY_PIN, HIGH);
            client.publish("smarthouse/status/lamp", "ON");
        } 

        // Jika menerima perintah OFF
        else if (message == "OFF") {
            // Simpan status lampu
            lampState = false;
            // Matikan relay lampu
            digitalWrite(RELAY_PIN, LOW);
            // Kirim status terbaru ke MQTT
            client.publish("smarthouse/status/lamp", "OFF");
        }
    }

    // ======================
    // KIPAS CONTROL 
    // ======================
    if (topicStr == "smarthouse/command/kipas") {
        // Jika menerima perintah ON
        if (message == "ON") {
            // Simpan status kipas
            fanState = true;

            /// Simpan status kipas
            digitalWrite(FAN_PIN, HIGH);

            // Kirim status kipas ke MQTT
            client.publish("smarthouse/status/kipas", "ON");
            Serial.println("Kipas ON");
        } 
        // Jika menerima perintah OFF
        else if (message == "OFF") {
            // Simpan status kipas
            fanState = false;

            // Simpan status kipas
            digitalWrite(FAN_PIN, LOW);

            // Kirim status kipas ke MQTT
            client.publish("smarthouse/status/kipas", "OFF");
            Serial.println("Kipas OFF");
        }
    }

    // ======================
    // JEMURAN CONTROL
    // ======================
    if (topicStr == "smarthouse/command/jemuran") {

        // Perintah membuka jemuran
        if (message == "OPEN") {
            // Nonaktifkan mode otomatis
            autoJemuran = false;
            // Buka jemuran menggunakan servo
            setJemuran(true);
        } 
        
        // Perintah menutup jemuran
        else if (message == "CLOSE") {
            // Nonaktifkan mode otomatis
            autoJemuran = false;
            // Tutup jemuran menggunakan servo
            setJemuran(false);

        } 
        // Mengaktifkan mode otomatis
        else if (message == "AUTO") {
            // Aktifkan mode otomatis
            autoJemuran = true;
            // Aktifkan mode otomatis
            client.publish("smarthouse/status/jemuran", "AUTO");
            Serial.println("Mode AUTO diaktifkan");
            // LANGSUNG SESUAIKAN POSISI JEMURAN BERDASARKAN SENSOR HUJAN SAAT INI
            int rainDO = digitalRead(RAIN_DO_PIN);
            bool hujan = (rainDO == LOW);
            updateJemuranByRain(hujan);
        }
    }
}

// ======================
// MQTT RECONNECT
// ======================
void reconnect() {
    while (!client.connected()) {
        Serial.print("Connecting MQTT to ");
        Serial.println(mqtt_server);
        String clientId = "ESP32-" + String(random(1000, 9999));
        if (client.connect(clientId.c_str())) {
            Serial.println("Connected");
            client.subscribe("smarthouse/command/lamp");
            client.subscribe("smarthouse/command/kipas");
            client.subscribe("smarthouse/command/jemuran");
        } else {
            Serial.print("MQTT state = ");
            Serial.println(client.state());
            delay(3000);
        }
    }
}

// ======================
// SETUP
// ======================
void setup() {
    // Memulai komunikasi serial
    Serial.begin(115200);

    // Mengatur pin relay, kipas,sensor
    pinMode(RELAY_PIN, OUTPUT);
    pinMode(FAN_PIN, OUTPUT);
    pinMode(RAIN_DO_PIN, INPUT);

    // Matikan semua output awal
    digitalWrite(RELAY_PIN, LOW);
    digitalWrite(FAN_PIN, LOW);

    // Test kipas sebentar
    Serial.println("TEST FAN");
    for(int i = 0; i < 10; i++) {
        digitalWrite(FAN_PIN, HIGH);
        delay(100);
        digitalWrite(FAN_PIN, LOW);
        delay(100);
    }
    digitalWrite(FAN_PIN, LOW);
    Serial.println("TEST SELESAI");

    // Servo setup
    ESP32PWM::allocateTimer(0);
    jemuranServo.setPeriodHertz(50);
    jemuranServo.attach(SERVO_PIN, 500, 2400);  // Menghubungkan servo ke pin yang digunakan

    // Baca sensor hujan awal untuk posisi jemuran (sebelum koneksi WiFi)
    int rainDO = digitalRead(RAIN_DO_PIN);
    bool hujanAwal = (rainDO == LOW);
    if (autoJemuran) {
        if (hujanAwal) {
            setJemuran(false);  // tutup
        } else {
            setJemuran(true);   // buka
        }
    } else {
        // default buka jika mode manual tapi belum ada perintah
        setJemuran(true);
    }

    setupWiFi();
    client.setServer(mqtt_server, 1883);
    client.setCallback(callback);

    Serial.println("SMART HOME READY");
}

// ======================
// LOOP
// ======================
void loop() {
    // Memastikan koneksi MQTT selalu aktif
    if (!client.connected())
        reconnect();
    client.loop();

    // Baca sensor hujan
    int rainDO = digitalRead(RAIN_DO_PIN);
    int rainAO = analogRead(RAIN_AO_PIN);

    // LOW berarti hujan
    bool hujan = (rainDO == LOW);

    // ======================
    // DEBUG SERIAL (setiap 1 detik)
    // ======================
    static unsigned long debugTime = 0;
    // Menampilkan informasi sistem setipa 1 detik
    if (millis() - debugTime > 1000) {
        debugTime = millis();
        Serial.print("DO : ");
        Serial.print(rainDO);
        Serial.print(" AO : ");
        Serial.println(rainAO);
        Serial.print("Mode : ");
        Serial.println(autoJemuran ? "AUTO" : "MANUAL");
        Serial.print("Posisi jemuran : ");
        Serial.println(jemuranPosisi ? "TERBUKA" : "TERTUTUP");
    }

    // ======================
    // PUBLISH SENSOR STATUS (setiap 5 detik)
    // ======================
    static unsigned long publishTime = 0;
    // Mengirim data sensor ke MQTT setiap 5 detik
    if (millis() - publishTime > 5000) {
        publishTime = millis();
        char rainBuffer[10];
        sprintf(rainBuffer, "%d", rainAO);
        // Kirim nilai analog sensor hujan
        client.publish("smarthouse/status/rainlevel", rainBuffer);
         // Kirim status hujan
        if (hujan) {
            client.publish("smarthouse/status/rain", "RAIN");
            Serial.println("PUBLISH RAIN");
        }
        // kirim status tidak hujan
        else {
            client.publish("smarthouse/status/rain", "DRY");
            Serial.println("PUBLISH DRY");
        }
    }

    // ======================
    // AUTO JEMURAN LOGIC (update terus berdasarkan sensor)
    // ======================
    if (autoJemuran) {
        updateJemuranByRain(hujan);
        
    }
}