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
import socket
import setcongif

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
    print(f"SD Error: {e}")


# =========================================================================
# 1. АППАРАТНАЯ НАСТРОЙКА IPS-ДИСПЛЕЯ (ST7789)
# =========================================================================

setcongif
display = setcongif.display
read_accel = setcongif.read_accel
BG_COLOR = setcongif.BG_COLOR

# =========================================================================
# 3. ОСНОВНОЙ ЦИКЛ ОБНОВЛЕНИЯ ДАННЫХ
# =========================================================================
# ─── один раз после инициализации display ───
FRAME_W = display.width
FRAME_H = display.height
FRAME_SIZE = FRAME_W * FRAME_H * 2

bg_buf      = ui.load("/sd/interface.raw", FRAME_W, FRAME_H)
frame_buffer = bytearray(FRAME_SIZE)

TEXT_YELLOW = st7789.color565(255, 220, 0)
TEXT_GREEN  = st7789.color565(0, 255, 120)
TEXT_RED    = st7789.color565(255, 60, 60)
TEXT_CYAN   = st7789.color565(80, 220, 255)

# ==================== ФУНКЦИЯ ВОСПРОИЗВЕДЕНИЯ RAW ВИДЕО ====================
# ==================== ИНИЦИАЛИЗАЦИЯ БУФЕРА КАДРА ====================

# Выносим создание буфера из функции на глобальный уровень.
# Перед созданием максимально жестко очищаем память от прошлых запусков.
gc.collect()
time.sleep_ms(50)
gc.threshold(gc.mem_free() // 4) # Заставляем GC работать агрессивнее

FRAME_SIZE = display.width * display.height * 2

try:
    # Создаем ОДИН постоянный буфер. При перезапуске скрипта 
    # MicroPython будет пытаться переиспользовать или перевыделить его чище.
    frame_buffer = bytearray(FRAME_SIZE)
    print("Буфер кадра успешно выделен в PSRAM")
except MemoryError:
    print("Критическая ошибка: Не удалось выделить память под буфер кадра!")
    # Если памяти совсем нет, пробуем аварийную очистку
    gc.collect()
    frame_buffer = bytearray(FRAME_SIZE)

def play_raw_video(filename, fps=24):
    # Размер одного кадра на экране: 320 * 172 * 2 байта = 110080 байт
    frame_size = display.width * display.height * 2
    
    # Создаем буфер кадра. Такой размер автоматически выделится в PSRAM
    gc.collect()
    frame_buffer = bytearray(frame_size)
    
    # Целевое время на один кадр в миллисекундах (для 24 fps это ~41 мс)
    frame_delay = int(1000 / fps)
    
    try:
        print(f"Открытие видео {filename}...")
        with open(filename, "rb") as f:
            while True:
                start_time = time.ticks_ms()
                
                # Читаем ровно один кадр из файла напрямую в буфер в PSRAM
                bytes_read = f.readinto(frame_buffer)
                
                # Если файл закончился (прочитано меньше, чем размер кадра) — выходим
                if bytes_read < frame_size:
                    print("Конец видеофайла")
                    break
                
                # Мгновенно выкидываем весь кадр на дисплей
                display.blit_buffer(frame_buffer, 0, 0, display.width, display.height)
                
                # Считаем, сколько заняло чтение с SD + вывод на экран
                elapsed = time.ticks_diff(time.ticks_ms(), start_time)
                
                # Удерживаем FPS. Если сработали быстрее 41 мс — спим остаток времени
                sleep_time = frame_delay - elapsed
                if sleep_time > 0:
                    time.sleep_ms(sleep_time)
                    
    except Exception as e:
        print(f"Ошибка воспроизведения: {e}")

play_raw_video("/sd/logo_ec.raw", fps=60)
# ==================== ОСНОВНОЙ ЦИКЛ ====================
time.sleep(2)

# ==================== обмен с STM32 ====================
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
    while time.ticks_diff(time.ticks_ms(), start) < timeout_ms:
        if uart.any():
            response.extend(uart.read())
            if len(response) >= 6:
                if response[0] == 0xF0:
                    result = struct.unpack('<I', response[1:5])[0]
                    return result
                else:
                    return None
        time.sleep_ms(10)
    return None
# ==================== ЛОГИРОВАНИЕ CSV ====================
CSV_PATH = "/sd/data.csv"
CSV_SEP  = ";"
CSV_HEADER = "freq;adc;temp_ds;temp_dht;hum_dht;tds;ec\r\n"

def _csv_init():
    """Создаёт файл с заголовком, если его нет."""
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

while True:
    # ---- TDS-модуль ----
    freq = 1200000
    freq_ind = freq
    freq = int(168000000 / freq)
    dutypwm = int(freq / 2)

    result = ONE_TDSEC(freq, dutypwm, 7, 1, timeout_ms=4000)
    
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

    # 1) восстановить фон (быстрая C-копия)
    frame_buffer[:] = bg_buf

    try:
        # Считываем реальные физические перегрузки в g
        ax, ay, az = read_accel()
        f=60
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font,f"Freq: {freq_ind:+.0f} Hz", 20, f+20, TEXT_CYAN)
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font,f"ADC: {result:.0f}", 20, f+40, TEXT_CYAN)
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font,f"T: {temp:+.4f} °C", 20, f+60, TEXT_CYAN)
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font,f"DHT22 t: {tempDHT22:+.2f} °C", 20, f+80, TEXT_CYAN)
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font,f"DHT22 h: {humDHT22:+.2f} %", 20, f+100, TEXT_CYAN)
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font,f"TDS: {az:+.2f} ppm", 20, f+120, TEXT_CYAN)
        ui.text_or(frame_buffer, FRAME_W, FRAME_H, font,f"EC: {az:+.2f} uS", 20, f+140, TEXT_CYAN)
        #ui.text_or(frame_buffer, FRAME_W, FRAME_H, font,f"pH_adc: {az:+.2f}", 20, f+160, TEXT_CYAN)
        #ui.text_or(frame_buffer, FRAME_W, FRAME_H, font,f"pH: {az:+.2f}", 20, f+180, TEXT_CYAN)
        # 3) вывести одним куском
        display.blit_buffer(frame_buffer, 0, 0, FRAME_W, FRAME_H)        
    except Exception as e:
        #display.text(font, "READ ERROR  ", 20, 70, st7789.RED, BG_COLOR)
        print("Ошибка чтения осей:", e)

    # ---- ЛОГИРОВАНИЕ В CSV ----
    csv_log([
        freq_ind,
        result if result is not None else "",
        temp,
        tempDHT22,
        humDHT22,
        az,          # TDS
        az,          # EC (поправьте формулу при необходимости)
    ])

    if button.value() == 0:
        break
    else:
        print("0")
    time.sleep_ms(200) 