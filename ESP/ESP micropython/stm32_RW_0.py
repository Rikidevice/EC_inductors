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

uart = UART(1, baudrate=115200, tx=9, rx=10)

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
result = ONE_TDSEC(1200000, 300000, 7, 1, timeout_ms=4000)
print (result)