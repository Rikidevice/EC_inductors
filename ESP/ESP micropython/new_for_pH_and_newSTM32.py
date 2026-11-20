import machine
import time
import os
import st7789py as st7789
import gc
import blue_font as font
import onewire, ds18x20
from machine import Pin, UART
import ui
import struct
import dht
import network
import setcongif
import webservercallib
import umqtt.simple as mqtt

time.sleep(5)

# ========== ДАТЧИКИ ==========
ow = onewire.OneWire(Pin(7, Pin.OPEN_DRAIN))
ds = ds18x20.DS18X20(ow)
roms = ds.scan()
print("DS18B20 найдено:", len(roms), roms)
if not roms:
    print("ITS NOT 18b20")

button = Pin(6, Pin.IN, Pin.PULL_UP)
uart = UART(1, baudrate=115200, tx=9, rx=10)
for pin_num in (14, 15, 16, 17, 18, 21):
    machine.Pin(pin_num, machine.Pin.IN, machine.Pin.PULL_UP)
time.sleep_ms(100)

try:
    sd = machine.SDCard(slot=1, width=4, sck=14, cmd=15, data=(16, 18, 17, 21))
    vfs = os.VfsFat(sd)
    try:
        os.mount(vfs, "/sd")
    except Exception as e:
        pass
    print("SD Card OK")
except Exception as e:
    print("SD Error:", e)

# =========================================================================
# 1. АППАРАТНАЯ НАСТРОЙКА IPS-ДИСПЛЕЯ (ST7789)
# =========================================================================
setcongif
display = setcongif.display
read_accel = setcongif.read_accel
BG_COLOR = setcongif.BG_COLOR

FRAME_W = display.width
FRAME_H = display.height
FRAME_SIZE = FRAME_W * FRAME_H * 2

bg_buf = ui.load("/sd/interface.raw", FRAME_W, FRAME_H)
frame_buffer = bytearray(FRAME_SIZE)

TEXT_YELLOW = st7789.color565(255, 220, 0)
TEXT_GREEN  = st7789.color565(0, 255, 120)
TEXT_RED    = st7789.color565(255, 60, 60)
TEXT_CYAN   = st7789.color565(80, 220, 255)

# ==================== ВОСПРОИЗВЕДЕНИЕ RAW ВИДЕО ====================
gc.collect()
time.sleep_ms(50)
gc.threshold(gc.mem_free() // 4)

try:
    frame_buffer = bytearray(FRAME_SIZE)
    print("Буфер кадра успешно выделен в PSRAM")
except MemoryError:
    print("Критическая ошибка: Не удалось выделить память под буфер кадра!")
    gc.collect()
    frame_buffer = bytearray(FRAME_SIZE)

def play_raw_video(filename, fps=24):
    frame_size = display.width * display.height * 2
    gc.collect()
    frame_buffer = bytearray(frame_size)
    frame_delay = int(1000 / fps)
    try:
        print("Открытие видео", filename, "...")
        with open(filename, "rb") as f:
            while True:
                start_time = time.ticks_ms()
                bytes_read = f.readinto(frame_buffer)
                if bytes_read < frame_size:
                    print("Конец видеофайла")
                    break
                display.blit_buffer(frame_buffer, 0, 0, display.width, display.height)
                elapsed = time.ticks_diff(time.ticks_ms(), start_time)
                sleep_time = frame_delay - elapsed
                if sleep_time > 0:
                    time.sleep_ms(sleep_time)
    except Exception as e:
        print("Ошибка воспроизведения:", e)

play_raw_video("/sd/logo_ec.raw", fps=60)
time.sleep(2)

# ==================== обмен с STM32 новая добавил pH ====================
def ONE_TDSEC(freq, duty, samples, cmd, timeout_ms=4000):
    frame = bytearray()
    frame.append(0x0F)
    frame.extend(struct.pack('<I', freq))
    frame.extend(struct.pack('<I', duty))
    frame.append(samples)
    frame.append(cmd)
    uart.write(frame)

    start = time.ticks_ms()
    response = bytearray()
    EXPECTED = 14                      # 0xF0 + 4 + 4 + 4 + 1

    while time.ticks_diff(time.ticks_ms(), start) < timeout_ms:
        if uart.any():
            response.extend(uart.read())
            if len(response) >= EXPECTED:
                if response[0] == 0xF0:
                    result  = struct.unpack('<I', response[1:5])[0]
                    raw     = struct.unpack('<i', response[5:9])[0]   # int32
                    voltage = struct.unpack('<f', response[9:13])[0]  # float32
                    status  = response[13]
                    return {
                        'result':  result,
                        'raw':     raw,
                        'voltage': voltage,
                        'status':  status,
                    }
                else:
                    return None
        time.sleep_ms(10)
    return None

# ==================== ЛОГИРОВАНИЕ CSV ====================
CSV_PATH = "/sd/data.csv"
CSV_SEP  = ";"
CSV_HEADER = "freq;adc;temp_ds;temp_dht;hum_dht;tds;ec\r\n"

def _csv_init():
    try:
        os.stat(CSV_PATH)
        print("CSV найден, дополняем:", CSV_PATH)
    except OSError:
        with open(CSV_PATH, "w") as f:
            f.write(CSV_HEADER)
        print("CSV создан:", CSV_PATH)

_csv_init()

def csv_log(values):
    parts = []
    for v in values:
        if v is None:
            s = ""
        elif isinstance(v, bool):
            s = "1" if v else "0"
        else:
            s = str(v)
            if "." in s:
                s = s.replace(".", ",")
        parts.append(s)
    line = CSV_SEP.join(parts) + "\r\n"
    try:
        with open(CSV_PATH, "a") as f:
            f.write(line)
    except Exception as e:
        print("CSV write error:", e)

# ==================== WI-FI КЛИЕНТ (STA) ====================
WIFI_SSID = "my123"
WIFI_PASS = "220319840"

ip_addr = "0.0.0.0"
try:
    sta = network.WLAN(network.STA_IF)
    sta.active(True)
    if not sta.isconnected():
        print("Подключение к Wi-Fi:", WIFI_SSID)
        sta.connect(WIFI_SSID, WIFI_PASS)
        for _ in range(100):
            if sta.isconnected():
                break
            time.sleep_ms(200)
    if sta.isconnected():
        ip_addr = sta.ifconfig()[0]
        print("Wi-Fi OK, IP:", ip_addr)
    else:
        print("Wi-Fi не подключился, status:", sta.status())
except Exception as e:
    print("Wi-Fi error:", e)

# ==================== HTTP СЕРВЕР + КАЛИБРОВКА ====================
# start() сам загрузит calib.txt в глобальный calib_pts
webservercallib.start(80)
print("Калибровка (кэш):", webservercallib.calib_pts)

# ==================== MQTT (Mosquitto) ====================
MQTT_HOST = "46.8.210.247"
MQTT_PORT = 1883
MQTT_USER = "Rikitaki"
MQTT_PASS = "220319840"
MQTT_CLIENT = "esp32s3_ec"
MQTT_TOPIC  = "ec/data"        # сюда публикуем JSON
MQTT_TOPIC_PREFIX = "ec/data"

mqtt_client = None

def mqtt_connect():
    global mqtt_client
    try:
        c = mqtt.MQTTClient(MQTT_CLIENT, MQTT_HOST, port=MQTT_PORT,
                            user=MQTT_USER, password=MQTT_PASS,
                            keepalive=60)
        c.connect()
        print("MQTT OK:", MQTT_HOST, MQTT_PORT)
        mqtt_client = c
        return True
    except Exception as e:
        print("MQTT connect error:", e)
        mqtt_client = None
        return False

def mqtt_publish_values(freq, adc, temp_ds, temp_dht, hum_dht, tds, ec, ip):
    """Публикует каждое значение в отдельный топик ec/data/<name>."""
    global mqtt_client
    if mqtt_client is None:
        if not mqtt_connect():
            return False
    try:
        p = MQTT_TOPIC_PREFIX + "/"
        mqtt_client.publish(p + "freq",    ("%.0f" % freq).encode())
        mqtt_client.publish(p + "adc",     (("%.0f" % adc) if adc is not None else "null").encode())
        mqtt_client.publish(p + "temp_ds", ("%.4f" % temp_ds).encode())
        mqtt_client.publish(p + "temp_dht",("%.2f" % temp_dht).encode())
        mqtt_client.publish(p + "hum_dht", ("%.2f" % hum_dht).encode())
        mqtt_client.publish(p + "tds",     ("%.2f" % tds).encode())
        mqtt_client.publish(p + "ec",      ("%.2f" % ec).encode())
        mqtt_client.publish(p + "ip",      ip.encode())
        return True
    except Exception as e:
        print("MQTT publish error:", e)
        try:
            mqtt_client.disconnect()
        except Exception:
            pass
        mqtt_client = None
        return False

# ==================== ОСНОВНОЙ ЦИКЛ ====================
while True:
    # значения по умолчанию на случай ошибок
    az = 0.0
    result = None
    temp = 200
    tempDHT22 = 200
    humDHT22 = 200
    freq_ind = 1200000
    ec_val = 0.0
    tds_val = 0.0

    # ---- TDS-модуль ----
    freq = 1200000
    freq_ind = freq
    freq = int(168000000 / freq)
    dutypwm = int(freq / 2)

    result = ONE_TDSEC(freq, dutypwm, 7, 1, timeout_ms=4000)
    ph_val = result ['voltage']
    ph_raw = result ['raw']
    result = result['result']

    # Чтение температуры
    try:
        ds.convert_temp()
        temp = ds.read_temp(roms[0])
    except Exception as e:
        temp = 200

    # ---- Чтение DHT22 ----
    sensor_dht22 = dht.DHT22(Pin(8))
    try:
        sensor_dht22.measure()
        tempDHT22 = sensor_dht22.temperature()
        humDHT22 = sensor_dht22.humidity()
    except Exception as e:
        tempDHT22 = 200
        humDHT22 = 200

    # ---- EC / TDS по калибровке (берёт актуальный кэш calib_pts) ----
    if result is not None:
        ec_val  = webservercallib.calibrate(result)
        tds_val = ec_val * 0.5
    else:
        ec_val  = 0.0
        tds_val = 0.0

    # 1) восстановить фон
    frame_buffer[:] = bg_buf

    try:
        ax, ay, az = read_accel()
        f = 60
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font, f"Freq: {freq_ind:+.0f} Hz", 20, f+20, TEXT_CYAN)
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font, f"ADC: {result:.0f}", 20, f+40, TEXT_CYAN)
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font, f"T: {temp:+.4f} °C", 20, f+60, TEXT_CYAN)
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font, f"DHT22 t: {tempDHT22:+.2f} °C", 20, f+80, TEXT_CYAN)
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font, f"DHT22 h: {humDHT22:+.2f} %", 20, f+100, TEXT_CYAN)
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font, f"TDS: {tds_val:+.2f} ppm", 20, f+120, TEXT_CYAN)
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font, f"EC: {ec_val:+.2f} uS", 20, f+140, TEXT_CYAN)
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font, f"pH: {ph_raw:.0f}", 20, f+160, TEXT_CYAN)
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font, f"pH: {ph_val:+.4f}", 20, f+180, TEXT_CYAN)
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font, "%s" % ip_addr, 20, 20, TEXT_GREEN)
        display.blit_buffer(frame_buffer, 0, 0, FRAME_W, FRAME_H)
    except Exception as e:
        print("Ошибка чтения осей:", e)

    # ---- ЛОГИРОВАНИЕ В CSV ----
    csv_log([
        freq_ind,
        result if result is not None else "",
        temp,
        tempDHT22,
        humDHT22,
        tds_val,
        ec_val,
    ])

    # ---- Обновить данные для веб-страницы ----
    webservercallib.web_data["freq"]     = freq_ind
    webservercallib.web_data["adc"]      = result if result is not None else 0
    webservercallib.web_data["temp"]     = temp
    webservercallib.web_data["temp_dht"] = tempDHT22
    webservercallib.web_data["hum_dht"]  = humDHT22
    webservercallib.web_data["tds"]      = tds_val
    webservercallib.web_data["ec"]       = ec_val

    mqtt_publish_values(
        freq_ind, result, temp, tempDHT22, humDHT22, tds_val, ec_val, ip_addr
    )

    # ---- Отдать один HTTP-запрос ----
    webservercallib.poll(CSV_PATH)

    if button.value() == 0:
        break
    else:
        print("0")
    time.sleep_ms(200)