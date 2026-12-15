# PWR_MOD — Inductive Salt Conductivity Meter with pH Control

Control board for an inductive (non-contact) salt conductivity measurement system with automatic pH correction. Built around **GD32F407VET6** (ARM Cortex-M4, pin-compatible with STM32F407VET6). Firmware is written specifically for GD32.

> **Note:** RS-485 / Modbus support is **not available** in the current revision. The interface is planned but not implemented yet.

## Features

- **Inductive salt conductivity measurement**
  - Detection coil (Rx) signal acquisition via a **full-featured ADC** with **galvanic isolation**.
  - Dedicated **pH** measurement channel (also via isolated ADC).
- **Temperature monitoring**
  - **DS18B20** — liquid temperature (1-Wire).
  - **DHT22 (AM2302)** — ambient air temperature and humidity.
- **Two stepper motors** for dosing:
  - `pH Up` — **DRV8825** driver;
  - `pH Down` — **DRV8825** driver.
- **Power and protection** — 12 V input, reverse polarity protection.

## Hardware

| Block | Implementation | Notes |
|---|---|---|
| MCU | **GD32F407VET6** | ARM Cortex-M4, pin-compatible with STM32F407VET6 |
| ADC (Rx coil) | MCP3551 | galvanically isolated |
| ADC (pH) | ADS1232 | galvanically isolated |
| Liquid temperature sensor | DS18B20 | 1-Wire |
| Ambient temp/humidity sensor | DHT22 (AM2302) | 1-Wire-like |
| Stepper driver #1 (pH Up) | **DRV8825** | full support circuitry |
| Stepper driver #2 (pH Down) | **DRV8825** | full support circuitry |
| Power | 12 V | reverse polarity protection |

**PCB:** 4 layers, 111.1 × 91.3 mm.

## Repository layout
PWR_MOD/
├─ PWR_MOD.kicad_pro # KiCad project
├─ PWR_MOD.kicad_sch # schematic
├─ PWR_MOD.kicad_pcb # PCB layout
├─ mcu_stm32.kicad_sch # MCU sheet (GD32F407VET6)
├─ mcu_esp32.kicad_sch # ESP32 sheet (optional, not populated)
├─ ph.kicad_sch # pH channel sheet
├─ ESP/ # ESP32 firmware (experimental)
├─ UI/ # ESP32-S3 display firmware (experimental)
├─ stm32 IOC/ # GD32 CubeMX project (IOC)
├─ docs/ # datasheets, PDFs, notes
├─ gerbers/ # Gerber + drill files
├─ LICENSE # MIT
└─ README.md

## Firmware

Firmware is written **exclusively for GD32F407VET6**. The `stm32 IOC/` folder contains the CubeMX project (GD32-compatible). The `ESP/` and `UI/` folders contain experimental ESP32 firmware — they are **not** part of the main product and are not required for operation.

> **Note:** Modbus RTU / RS-485 is not implemented in the current firmware. Only the measurement and dosing (stepper) functions are active.

## Assembly and startup

1. Apply 12 V power (reverse polarity protected).
2. Check indicators (PWR, RUN).
3. Connect the inductive coil (Tx / Rx) to the corresponding connectors.
4. Connect the pH electrode to connector J5.
5. Connect DS18B20 to the `18b20` connector.
6. Connect DHT22 to the `DHT22` connector.
7. Power up and verify that the measurement values are updated.

## Safety

- Galvanic isolation of the ADC is mandatory: measurement and digital sections are separated by ground and power.
- Stepper motors are powered from a separate 12 V rail and **must not** share ground with the isolated ADC.
- When handling pH reagents (Up / Down), observe safety precautions.

## License

The project is distributed under the **MIT** license. The full text is in the `LICENSE` file.

## Author

Talgat / RikiDevice — rikimtfree@gmail.com