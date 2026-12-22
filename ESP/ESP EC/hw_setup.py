# hw_setup.py
import machine, time, os, struct, network
import st7789py as st7789
import vga2_8x8 as font
import onewire, ds18x20
from machine import Pin, UART
import umqtt.simple as mqtt
from settings import load_settings

# =========================================================================
# 1. АППАРАТНАЯ НАСТРОЙКА IPS-ДИСПЛЕЯ (ST7789)
# =========================================================================
rst_pin = machine.Pin(39, machine.Pin.OUT)
rst_pin.value(0)
time.sleep_ms(50)
rst_pin.value(1)
time.sleep_ms(50)

backlight = machine.Pin(46, machine.Pin.OUT)
backlight.value(1)

spi = machine.SPI(1,
                  baudrate=40000000,
                  polarity=0,
                  phase=0,
                  sck=machine.Pin(40),
                  mosi=machine.Pin(45))

display = st7789.ST7789(
    spi,
    240,
    320,
    reset=None,
    cs=machine.Pin(42, machine.Pin.OUT),
    dc=machine.Pin(41, machine.Pin.OUT),
    rotation=0
)

display.width = 172
display.height = 320
display.xstart = 34
display.ystart = 0

BG_COLOR = st7789.color565(15, 15, 25)
TEXT_COLOR = st7789.YELLOW
display.fill(BG_COLOR)

# =========================================================================
# 2. НАСТРОЙКА ШИНЫ I2C И АКСЕЛЕРОМЕТРА (QMI8658)
# =========================================================================
I2C_ADDR = 107  # 0x6B
i2c = machine.I2C(0, sda=machine.Pin(48), scl=machine.Pin(47), freq=400000)


def init_qmi8658():
    i2c.writeto_mem(I2C_ADDR, 0x02, b'\x60')
    i2c.writeto_mem(I2C_ADDR, 0x03, b'\x20')
    i2c.writeto_mem(I2C_ADDR, 0x04, b'\x53')
    i2c.writeto_mem(I2C_ADDR, 0x05, b'\x00')
    i2c.writeto_mem(I2C_ADDR, 0x06, b'\x11')
    i2c.writeto_mem(I2C_ADDR, 0x07, b'\x00')
    i2c.writeto_mem(I2C_ADDR, 0x08, b'\x03')
    time.sleep_ms(50)


def read_accel():
    data = i2c.readfrom_mem(I2C_ADDR, 0x35, 6)
    x = (data[1] << 8) | data[0]
    y = (data[3] << 8) | data[2]
    z = (data[5] << 8) | data[4]
    if x & 0x8000: x -= 65536
    if y & 0x8000: y -= 65536
    if z & 0x8000: z -= 65536
    scale = 16384.0
    return x / scale, y / scale, z / scale


try:
    init_qmi8658()
    display.text(font, "", 40, 70, st7789.GREEN, BG_COLOR)
    time.sleep(1)
    display.fill(BG_COLOR)
except Exception as e:
    display.text(font, "IMU ERROR", 40, 70, st7789.RED, BG_COLOR)
    print("Error INIT I2C:", e)
    while True:
        time.sleep(1)

time.sleep(4)

# =========================================================================
# 3. WI-FI (значения из settings.json)
# =========================================================================
cfg = load_settings()
WIFI_SSID = cfg["wifi"]["ssid"]
WIFI_PASS = cfg["wifi"]["pass"]
ip_addr = "0.0.0.0"

try:
    sta = network.WLAN(network.STA_IF)
    sta.active(True)
    time.sleep_ms(1500) 
    if not sta.isconnected():
        print("connect to Wi-Fi:", WIFI_SSID)
        sta.connect(WIFI_SSID, WIFI_PASS)
        for _ in range(100):
            if sta.isconnected():
                break
            time.sleep_ms(200)
    if sta.isconnected():
        ip_addr = sta.ifconfig()[0]
        print("Wi-Fi OK, IP:", ip_addr)
    else:
        print("Wi-Fi not connect, status:", sta.status())
except Exception as e:
    print("Wi-Fi error:", e)

# =========================================================================
# 4. MQTT (значения из settings.json)
# =========================================================================
MQTT_HOST = cfg["mqtt"]["host"]
MQTT_PORT = cfg["mqtt"]["port"]
MQTT_USER = cfg["mqtt"]["user"]
MQTT_PASS = cfg["mqtt"]["pass"]
MQTT_CLIENT = cfg["mqtt"]["client_id"]
MQTT_TOPIC_PREFIX = cfg["mqtt"]["topic_prefix"]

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


def mqtt_publish_values(freq, adc, temp_ds, temp_dht, hum_dht, tds, ec, ip, pH_adc, pH_v, ph):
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
        mqtt_client.publish(p + "pH_adc",  ("%.0f" % pH_adc).encode())
        mqtt_client.publish(p + "pH_v",    ("%.4f" % pH_v).encode())
        mqtt_client.publish(p + "ph",      ("%.4f" % ph).encode())
        return True
    except Exception as e:
        print("MQTT publish error:", e)
        try:
            mqtt_client.disconnect()
        except Exception:
            pass
        mqtt_client = None
        return False


def reload_and_reconnect():
    """Перечитывает settings.json; переподключает Wi-Fi и/или MQTT, если изменилось."""
    global WIFI_SSID, WIFI_PASS, MQTT_HOST, MQTT_PORT, MQTT_USER, MQTT_PASS
    global MQTT_CLIENT, MQTT_TOPIC_PREFIX, ip_addr, mqtt_client

    cfg = load_settings()
    wifi_changed = (cfg["wifi"]["ssid"] != WIFI_SSID) or (cfg["wifi"]["pass"] != WIFI_PASS)
    mqtt_changed = (
        cfg["mqtt"]["host"] != MQTT_HOST or
        cfg["mqtt"]["port"] != MQTT_PORT or
        cfg["mqtt"]["user"] != MQTT_USER or
        cfg["mqtt"]["pass"] != MQTT_PASS or
        cfg["mqtt"]["client_id"] != MQTT_CLIENT or
        cfg["mqtt"]["topic_prefix"] != MQTT_TOPIC_PREFIX
    )

    WIFI_SSID = cfg["wifi"]["ssid"]
    WIFI_PASS = cfg["wifi"]["pass"]
    MQTT_HOST = cfg["mqtt"]["host"]
    MQTT_PORT = cfg["mqtt"]["port"]
    MQTT_USER = cfg["mqtt"]["user"]
    MQTT_PASS = cfg["mqtt"]["pass"]
    MQTT_CLIENT = cfg["mqtt"]["client_id"]
    MQTT_TOPIC_PREFIX = cfg["mqtt"]["topic_prefix"]

    if wifi_changed:
        print("[net] Wi-Fi settings changed, reconnecting")
        try:
            sta.disconnect()
        except Exception:
            pass
        sta.connect(WIFI_SSID, WIFI_PASS)
        for _ in range(100):
            if sta.isconnected():
                break
            time.sleep_ms(200)
        if sta.isconnected():
            ip_addr = sta.ifconfig()[0]
            print("[net] Wi-Fi OK, IP:", ip_addr)

    if mqtt_changed:
        print("[net] MQTT settings changed, reconnecting")
        if mqtt_client is not None:
            try:
                mqtt_client.disconnect()
            except Exception:
                pass
            mqtt_client = None
        mqtt_connect()

    return cfg

# =========================================================================
# 5. ДАТЧИКИ, КНОПКА, UART И SD-КАРТА
# =========================================================================
ow = onewire.OneWire(Pin(7, Pin.OPEN_DRAIN))
ds = ds18x20.DS18X20(ow)
roms = ds.scan()
print("DS18B20 FOUND:", len(roms), roms)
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
    except Exception:
        pass
    print("SD Card OK")
except Exception as e:
    print("SD Error:", e)

# =========================================================================
# 6. ОБМЕН С STM32 ПО UART
# =========================================================================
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
    EXPECTED = 14

    while time.ticks_diff(time.ticks_ms(), start) < timeout_ms:
        if uart.any():
            response.extend(uart.read())
            if len(response) >= EXPECTED:
                if response[0] == 0xF0:
                    result  = struct.unpack('<I', response[1:5])[0]
                    raw     = struct.unpack('<i', response[5:9])[0]
                    voltage = struct.unpack('<f', response[9:13])[0]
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