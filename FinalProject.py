
import network
import time
import machine
import dht
import json

from machine import Pin, time_pulse_us
from umqtt.simple import MQTTClient


# =====================================
# 1. 學生及 Wi-Fi 設定
# =====================================

st_id = "D1546512"

wifi_ssid = "12345678"
wifi_pass = "11112222"


# =====================================
# 2. MQTT 設定
# =====================================

MQTT_BROKER = "mqtt.clearsky.idv.tw"
MQTT_PORT = 1883

MQTT_USER = "aita"
MQTT_PASS = "AITAb109"

client_id = st_id.encode()

topic = (st_id + "aita").encode()
cmd_topic = ("fcu115iot/" + st_id + "/cmd").encode()

interval = 10


# =====================================
# 3. GPIO 設定
# =====================================

# DHT11
DHT_PIN = 4
sensor = dht.DHT11(Pin(DHT_PIN))

# HC-SR04
TRIG_PIN = 2
ECHO_PIN = 0

trig = Pin(TRIG_PIN, Pin.OUT)
echo = Pin(ECHO_PIN, Pin.IN)

trig.value(0)

# 蜂鳴器
BUZZER_PIN = 5

# 依照先前測試：高電位啟動
BUZZER_ACTIVE = 1

buzzer = Pin(BUZZER_PIN, Pin.OUT)
buzzer.value(0)


# =====================================
# 4. 異常判斷門檻
# =====================================

TEMP_LOW = 16
TEMP_HIGH = 30

HUM_LOW = 50
HUM_HIGH = 85

# 連續異常次數
ALARM_COUNT = 3

abnormal_count = 0
normal_count = 0

alarm = False
manual_mute = False


# =====================================
# 5. 蜂鳴器控制
# =====================================

def buzzer_on():
    if not manual_mute:
        buzzer.value(BUZZER_ACTIVE)


def buzzer_off():
    buzzer.value(1 - BUZZER_ACTIVE)


# =====================================
# 6. Wi-Fi 連線
# =====================================

def wifi_connect():

    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)

    if not wlan.isconnected():

        print("Connecting Wi-Fi...")

        wlan.connect(wifi_ssid, wifi_pass)

        for i in range(20):

            if wlan.isconnected():
                break

            time.sleep(1)

    if not wlan.isconnected():
        raise RuntimeError("Wi-Fi connection failed")

    print("Wi-Fi connected")
    print("IP:", wlan.ifconfig()[0])

    return wlan


# =====================================
# 7. MQTT 指令接收
# =====================================

def mqtt_callback(topic_received, message):

    global manual_mute

    try:
        command = message.decode().strip()

        print("MQTT command:", command)

        if command == "silence":

            manual_mute = True
            buzzer_off()
            print("Buzzer manually muted")

        elif command == "auto":

            manual_mute = False

            if alarm:
                buzzer_on()

            print("Buzzer automatic mode")

    except Exception as e:
        print("Command ERROR:", e)


# =====================================
# 8. MQTT 連線
# =====================================

def mqtt_connect():

    c = MQTTClient(
        client_id,
        MQTT_BROKER,
        port=MQTT_PORT,
        user=MQTT_USER,
        password=MQTT_PASS,
        keepalive=60
    )

    c.set_callback(mqtt_callback)

    c.connect()

    c.subscribe(cmd_topic)

    print("MQTT connected:", MQTT_BROKER)
    print("Publish topic:", topic.decode())
    print("Subscribe topic:", cmd_topic.decode())

    return c


# =====================================
# 9. HC-SR04 距離測量
# =====================================

def get_distance():

    try:

        trig.value(0)
        time.sleep_us(2)

        trig.value(1)
        time.sleep_us(10)

        trig.value(0)

        duration = time_pulse_us(
            echo,
            1,
            30000
        )

        if duration < 0:
            return None

        distance = round(duration / 58, 1)

        return distance

    except Exception as e:

        print("HC-SR04 ERROR:", e)
        return None


# =====================================
# 10. DHT11 溫溼度讀取
# =====================================

def get_temperature():

    try:

        sensor.measure()

        temp = sensor.temperature()
        hum = sensor.humidity()

        return temp, hum

    except Exception as e:

        print("DHT11 ERROR:", e)

        return None, None


# =====================================
# 11. 異常判斷
# =====================================

def check_alarm(temp, hum):

    global abnormal_count
    global normal_count
    global alarm

    # 感測器讀取失敗
    if temp is None or hum is None:

        abnormal_count = 0
        normal_count = 0

        return "sensor_error"

    # 嚴重異常判斷
    abnormal = (
        temp < TEMP_LOW or
        temp > TEMP_HIGH or
        hum < HUM_LOW or
        hum > HUM_HIGH
    )

    # 參考範圍以外，但未達嚴重警報
    warning = (
        temp < 21 or temp > 27 or
        hum < 60 or hum > 80
    )

    if abnormal:

        abnormal_count += 1
        normal_count = 0

        print("Abnormal count:", abnormal_count)

        if abnormal_count >= ALARM_COUNT:

            alarm = True
            buzzer_on()

    else:

        abnormal_count = 0
        normal_count += 1

        if normal_count >= ALARM_COUNT:

            alarm = False
            buzzer_off()

    if alarm:
        return "alert"

    if warning:
        return "warning"

    return "normal"


# =====================================
# 12. MQTT 發布資料
# =====================================

def publish_data(client, temp, hum, distance, status):

    data = {
        "sid": st_id,
        "temp": temp,
        "hum": hum,
        "distance": distance,
        "alarm": alarm,
        "status": status
    }

    payload = json.dumps(data).encode()

    client.publish(topic, payload)

    print("Published:", payload)


# =====================================
# 13. 主程式
# =====================================

def main():

    client = None
    wlan = None

    print("Smart Tomato Greenhouse System")
    print("System starting...")

    time.sleep(2)

    while True:

        # -----------------------------
        # A. 讀取感測器
        # -----------------------------

        temp, hum = get_temperature()

        distance = get_distance()

        print("--------------------------")

        if temp is not None:

            print("Temperature:", temp, "C")
            print("Humidity:", hum, "%")

        print("Distance:", distance, "cm")

        # -----------------------------
        # B. 判斷異常及控制蜂鳴器
        # -----------------------------

        status = check_alarm(temp, hum)

        print("Status:", status)
        print("Alarm:", alarm)

        # -----------------------------
        # C. Wi-Fi 連線
        # -----------------------------

        try:

            if wlan is None or not wlan.isconnected():

                wlan = wifi_connect()

                if client is not None:

                    try:
                        client.disconnect()
                    except Exception:
                        pass

                    client = None

        except Exception as e:

            print("Wi-Fi ERROR:", e)
            wlan = None

        # -----------------------------
        # D. MQTT 連線及發布
        # -----------------------------

        if wlan is not None and wlan.isconnected():

            try:

                if client is None:
                    client = mqtt_connect()

                # 接收 Node-RED 或其他 MQTT 客戶端指令
                client.check_msg()

                # 發布感測器資料
                publish_data(
                    client,
                    temp,
                    hum,
                    distance,
                    status
                )

            except Exception as e:

                print("MQTT ERROR:", e)

                if client is not None:

                    try:
                        client.disconnect()
                    except Exception:
                        pass

                client = None

        else:

            print("Wi-Fi unavailable; local monitoring continues")

        print("Next reading in", interval, "seconds")

        time.sleep(interval)


# =====================================
# 14. 執行程式
# =====================================

if __name__ == "__main__":

    try:
        main()

    except KeyboardInterrupt:

        buzzer_off()
        print("System stopped")

    except Exception as e:

        buzzer_off()
        print("System fatal error:", e)

