import network
import time
import gc
import ujson
import dht
import urequests as requests
from machine import Pin, ADC

WIFI_SSID = "Wokwi-GUEST"
WIFI_PASSWORD = ""

API_KEY = "AIzaSyAtn93LT41vkd2aTze3wk38ppObuifhixE"
DATABASE_URL = "https://latihanm11-default-rtdb.asia-southeast1.firebasedatabase.app"
USER_EMAIL = "stvn@gmail.com"
USER_PASSWORD = "namasaya"

BATAS_NYALA = 30
BATAS_PADAM = 40
PAKAI_HISTERESIS = False
PAKAI_MODE_MANUAL = True
INTERVAL_KIRIM = 5000

# ---------- Perangkat ----------
sensor_dht = dht.DHT22(Pin(23))

ldr = ADC(Pin(34))
ldr.atten(ADC.ATTN_11DB)

soil = ADC(Pin(35))
soil.atten(ADC.ATTN_11DB)

led = Pin(18, Pin.OUT)
led_nyala = False

id_token = None
token_habis = 0


# ---------- Fungsi bantu ----------
def map_range(x, in_min, in_max, out_min, out_max):
    return (x - in_min) * (out_max - out_min) // (in_max - in_min) + out_min


def constrain(x, low, high):
    return max(low, min(high, x))


def hubungkan_wifi():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(False)
    time.sleep(0.5)
    wlan.active(True)
    time.sleep(0.5)

    while True:
        print("Menghubungkan WiFi...")
        wlan.connect(WIFI_SSID, WIFI_PASSWORD)
        for _ in range(30):
            if wlan.isconnected():
                print("WiFi terhubung:", wlan.ifconfig()[0])
                return
            time.sleep(0.5)
        print("Belum terhubung (status {}), coba lagi".format(wlan.status()))
        wlan.disconnect()
        time.sleep(1)


# ---------- Firebase ----------
def login_firebase():
    global id_token, token_habis
    url = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=" + API_KEY
    body = {"email": USER_EMAIL, "password": USER_PASSWORD, "returnSecureToken": True}

    r = requests.post(url, data=ujson.dumps(body), headers={"Content-Type": "application/json"})
    data = r.json()
    r.close()

    if "idToken" in data:
        id_token = data["idToken"]
        token_habis = time.time() + int(data["expiresIn"]) - 300
        print("Login Firebase berhasil")
        return True

    print("Login Firebase gagal:", data.get("error", {}).get("message"))
    return False


def firebase_put(path, data):
    url = DATABASE_URL + path + ".json?auth=" + id_token
    r = requests.put(url, data=ujson.dumps(data), headers={"Content-Type": "application/json"})
    ok = r.status_code == 200
    if not ok:
        print("Firebase error:", r.status_code, r.text)
    r.close()
    return ok


def firebase_get(path):
    url = DATABASE_URL + path + ".json?auth=" + id_token
    r = requests.get(url)
    data = r.json() if r.status_code == 200 else None
    r.close()
    return data


# ---------- Logika utama ----------
def atur_led(cahaya):
    global led_nyala
    mode = "otomatis"

    if PAKAI_MODE_MANUAL:
        kontrol = firebase_get("/greenhouse/control")
        if isinstance(kontrol, dict) and kontrol.get("manual"):
            led_nyala = bool(kontrol.get("led"))
            mode = "manual"

    if mode == "otomatis":
        if PAKAI_HISTERESIS:
            if cahaya < BATAS_NYALA:
                led_nyala = True
            elif cahaya > BATAS_PADAM:
                led_nyala = False
        else:
            led_nyala = cahaya < BATAS_NYALA

    led.value(led_nyala)
    return mode


def baca_dan_kirim_data():
    try:
        sensor_dht.measure()
        suhu = sensor_dht.temperature()
        kelembaban = sensor_dht.humidity()
    except OSError:
        print("Gagal membaca DHT22")
        return

    cahaya = constrain(map_range(ldr.read(), 4095, 0, 0, 100), 0, 100)
    tanah = constrain(map_range(soil.read(), 0, 4095, 0, 100), 0, 100)
    mode = atur_led(cahaya)

    print("-" * 30)
    print("Suhu       : {:.1f} C".format(suhu))
    print("Kelembaban : {:.1f} %".format(kelembaban))
    print("Cahaya     : {} %".format(cahaya))
    print("Tanah      : {} %".format(tanah))
    print("LED        : {} ({})".format("ON" if led_nyala else "OFF", mode))

    data = {
        "temperature": suhu,
        "humidity": kelembaban,
        "lightLevel": cahaya,
        "soilMoisture": tanah,
        "led": led_nyala,
        "timestamp": {".sv": "timestamp"},
    }
    print("Status     :", "terkirim" if firebase_put("/greenhouse/sensors", data) else "gagal")


# ---------- Program ----------
hubungkan_wifi()
while not login_firebase():
    time.sleep(5)

while True:
    try:
        if time.time() >= token_habis:
            login_firebase()
        baca_dan_kirim_data()
    except Exception as e:
        print("Error:", e)
    gc.collect()
    time.sleep_ms(INTERVAL_KIRIM)
