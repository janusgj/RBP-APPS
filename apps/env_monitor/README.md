# Environmental Monitor

Live temperature and humidity logger for **agriculture, cold-chain logistics, labs, and industrial environments**.

## Features

* Reads from a **DHT22** (or DHT11) sensor via Adafruit CircuitPython
* **Simulation mode** – runs on any machine without hardware
* Coloured terminal dashboard
* CSV log file with timestamps for offline analysis
* Configurable alert thresholds (temperature & humidity)

## Wiring (DHT22)

```
DHT22 VCC  →  Pi 3.3 V (pin 1)
DHT22 DATA →  Pi GPIO 4 (pin 7)  ← configurable via --pin
DHT22 GND  →  Pi GND  (pin 6)
```

Place a 10 kΩ pull-up resistor between VCC and DATA.

## Usage

```bash
# Simulation mode (no hardware required)
python monitor.py --simulate

# Real sensor on GPIO 4, reading every 30 s, log to /var/log/env.csv
python monitor.py --pin 4 --interval 30 --log /var/log/env.csv

# Custom alert thresholds
python monitor.py --simulate --temp-max 25 --humidity-max 70
```

## Installing dependencies (real hardware)

```bash
pip install adafruit-circuitpython-dht RPi.GPIO
```

## CSV Log Format

```
timestamp,temperature_c,humidity_pct
2024-01-15T09:00:00,22.3,55.1
```

## Auto-start as a systemd service

```ini
[Unit]
Description=RBP Environmental Monitor
After=network.target

[Service]
ExecStart=/usr/bin/python3 /home/pi/RBP-APPS/apps/env_monitor/monitor.py \
    --pin 4 --interval 60 --log /var/log/env.csv
Restart=always

[Install]
WantedBy=multi-user.target
```
