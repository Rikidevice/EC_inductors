# main.py
import time, gc, dht
from machine import Pin
from hw_setup import *
import hw_setup
from calib import load_calib, save_calib
import web
import network
import machine
import logger
time.sleep_ms(3000)

sensor_dht22 = dht.DHT22(Pin(8))

calib = load_calib()
calib_last_check = time.ticks_ms()
CALIB_RECHECK_MS = 300000
T0 = time.ticks_ms()

logger.init()

RECONNECT_MS = 30 * 60 * 1000          # 30 минут
reconnect_last = time.ticks_ms()

SETTINGS_RECHECK_MS = 5 * 60 * 1000     # 5 минут
settings_last_check = time.ticks_ms()

gc.collect()

# --- аппаратный watchdog: сброс, если цикл не дошёл до feed() за 30 секунд ---
try:
    wdt = machine.WDT(timeout=30000)
    print("[wdt] enabled, 30s")
except Exception as e:
    print("[wdt] not available:", e)
    wdt = None

web.start_in_thread(8080)
time.sleep_ms(3000)
while True:
    if wdt:
        wdt.feed()

    az = 0.0
    result = None
    temp = 200; tempDHT22 = 200; humDHT22 = 200
    freq_ind = 1200000
    ec_val = 0.0; tds_val = 0.0

    # ---- раз в 5 минут: не изменились ли настройки сети/MQTT? ----
    if time.ticks_diff(time.ticks_ms(), settings_last_check) > SETTINGS_RECHECK_MS:
        settings_last_check = time.ticks_ms()
        try:
            hw_setup.reload_and_reconnect()
        except Exception as e:
            print("[net] settings recheck error:", e)

    # ---- раз в 30 минут: проверить Wi-Fi и MQTT ----
    if time.ticks_diff(time.ticks_ms(), reconnect_last) > RECONNECT_MS:
        reconnect_last = time.ticks_ms()
        print("[net] periodic check: wifi/mqtt")
        try:
            if not sta.isconnected():
                print("[net] Wi-Fi lost, reconnecting to", WIFI_SSID)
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
                else:
                    print("[net] Wi-Fi still not connected, status:", sta.status())

            if sta.isconnected() and mqtt_client is None:
                print("[net] MQTT reconnect...")
                mqtt_connect()
        except Exception as e:
            print("[net] reconnect error:", e)

    # ---- периодически перечитываем калибровку ----
    if time.ticks_diff(time.ticks_ms(), calib_last_check) > CALIB_RECHECK_MS:
        try: calib = load_calib()
        except Exception as e: print("calib recheck error:", e)
        calib_last_check = time.ticks_ms()

    # ---- акселерометр ----
    try:
        ax, ay, az = read_accel()
    except Exception as e:
        az = 0.0
    # ---- DS18B20 ----
    try:
        ds.convert_temp(); time.sleep_ms(750)
        temp = ds.read_temp(roms[0])
    except Exception as e:
        print("[18b20] error:", e)
        temp = 200
    # ---- DHT22 ----
    try:
        sensor_dht22.measure()
        tempDHT22 = sensor_dht22.temperature()
        humDHT22  = sensor_dht22.humidity()
    except Exception as e:
        print("[DHT22] error:", e)
        tempDHT22 = 200; humDHT22 = 200

    # ---- STM32 ----
    freq = 1200000; freq_ind = freq
    freq = int(168000000 / freq); dutypwm = int(freq / 2)
    result = ONE_TDSEC(freq, dutypwm, 7, 1, timeout_ms=4000)
    if result is not None:
        ph_val = result['voltage']; ph_raw = result['raw']; res_val = result['result']
    else:
        ph_val, ph_raw, res_val = 0.0, 0, None

    # ---- EC ----
    ec = calib["ec"]
    rt0, rt1, rt2, rt3, rt4 = ec["rt0"], ec["rt1"], ec["rt2"], ec["rt3"], ec["rt4"]
    rv0, rv1, rv2, rv3, rv4 = ec["rv0"], ec["rv1"], ec["rv2"], ec["rv3"], ec["rv4"]
    air = ec["air"]
    r = res_val if res_val is not None else 0
    if r >= rt0:
        EC = rv0 * (rt0 / r) if r > 0 else 0
    elif rt1 <= r < rt0:
        EC = rv0 + (r - rt0) * (rv1 - rv0) / (rt1 - rt0)
    elif rt2 <= r < rt1:
        EC = rv1 + (r - rt1) * (rv2 - rv1) / (rt2 - rt1)
    elif rt3 <= r < rt2:
        EC = rv2 + (r - rt2) * (rv3 - rv2) / (rt3 - rt2)
    elif rt4 <= r < rt3:
        EC = rv3 + (r - rt3) * (rv4 - rv3) / (rt4 - rt3)
    else:
        EC = rv4
    if EC > 50: EC = EC
    else: EC = EC - air
    TDS = EC * 0.5

    # ---- pH ----
    phc = calib["ph"]
    ph = phc["pv0"] + (ph_raw - phc["pt0"]) * (phc["pv1"] - phc["pv0"]) / (phc["pt1"] - phc["pt0"])

    ec_val = EC; tds_val = TDS

    # ---- дисплей ----
    display.text(font, "s.T: %.1f C   " % temp, 10, 20, TEXT_COLOR, BG_COLOR)
    display.text(font, "DHT22.T:   %.1f C   " % tempDHT22, 10, 35, st7789.CYAN, BG_COLOR)
    display.text(font, "DHT22.Hum: %.1f %%   " % humDHT22, 10, 50, st7789.GREEN, BG_COLOR)
    display.text(font, "ADC Rx: %.0f   " % (res_val if res_val is not None else 0), 10, 65, st7789.WHITE, BG_COLOR)
    display.text(font, "pH_voltage: %.4f   " % ph_val, 10, 80, st7789.WHITE, BG_COLOR)
    display.text(font, "pH_ADC: %.0f   " % ph_raw, 10, 95, st7789.WHITE, BG_COLOR)
    display.text(font, "pH: %.4f   " % ph, 10, 110, st7789.GREEN, BG_COLOR)
    
    if sta.isconnected():
        ip_str = sta.ifconfig()[0]
        display.text(font, "IP:%s" % ip_str, 10, 130, st7789.CYAN, BG_COLOR)
        display.text(font, "PORT:8080", 10, 140, st7789.CYAN, BG_COLOR)
        display.text(font, "For the settings,", 10, 150, st7789.CYAN, BG_COLOR)
        display.text(font, "need to:", 10, 160, st7789.CYAN, BG_COLOR)
        display.text(font, "sign in in", 10, 170, st7789.CYAN, BG_COLOR)
        display.text(font, "the browser", 10, 180, st7789.CYAN, BG_COLOR)
        display.text(font, "set up MQTT", 10, 190, st7789.CYAN, BG_COLOR)
        display.text(font, "and calibration", 10, 200, st7789.CYAN, BG_COLOR)
        display.text(font, "MQTT: %s     " % (hw_setup.mqtt_client is not None), 10, 220,
             st7789.GREEN if (hw_setup.mqtt_client is not None) else st7789.RED, BG_COLOR)
    else:
        display.text(font, "IP: no wifi", 10, 130, st7789.RED, BG_COLOR)
        display.text(font, "IP: Please create an ", 10, 150, st7789.RED, BG_COLOR)
        display.text(font, "access point", 10, 170, st7789.RED, BG_COLOR)
        display.text(font, "SSID: admin", 10, 190, st7789.RED, BG_COLOR)
        display.text(font, "pass: 12345678", 10, 210, st7789.RED, BG_COLOR)
        display.text(font, "Then rst the device", 10, 230, st7789.RED, BG_COLOR)

    # ---- MQTT ----
    mqtt_publish_values(freq_ind, res_val, temp, tempDHT22, humDHT22,
                        tds_val, ec_val, ip_addr, ph_raw, ph_val, ph)
    print(temp, tempDHT22, humDHT22, ph_val, ph_raw, res_val, EC, ph)
        
    # ---- отдаём «живые» значения в веб-страницу ----
    web.STATE.update({
        "temp_ds": temp, "temp_dht": tempDHT22, "hum_dht": humDHT22,
        "ph_adc": ph_raw, "ph_v": ph_val, "ph": ph,
        "res": res_val, "ec": EC, "tds": TDS,
        "ip": sta.ifconfig()[0] if sta.isconnected() else ip_addr,
        "uptime": time.ticks_diff(time.ticks_ms(), T0) / 1000.0,
        "ts": time.time() if hasattr(time, "time") else 0,
    })

    # ---- логирование в /sd/data.csv ----
    try:
        ip_for_log = sta.ifconfig()[0] if sta.isconnected() else ip_addr
        logger.log_row(
            uptime_s=time.ticks_diff(time.ticks_ms(), T0) / 1000.0,
            temp_ds=temp, temp_dht=tempDHT22, hum_dht=humDHT22,
            ph_adc=ph_raw, ph_v=ph_val, ph=ph,
            res=res_val, ec=EC, tds=TDS,
            freq=freq_ind, ip=ip_for_log,
        )
    except Exception as e:
        print("[log] error:", e)

    # ---- кнопка анти-фриз ----
    if button.value() == 0:
        break
    else:
        print()

    time.sleep(1)