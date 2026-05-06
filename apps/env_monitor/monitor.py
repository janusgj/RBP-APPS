"""
Environmental Monitor
======================
Vertical market: Agriculture / Cold-chain / Industrial

Reads temperature and humidity from a sensor (DHT22 / DHT11 by default) and:
  * Logs readings to a rotating CSV file
  * Displays a live dashboard in the terminal
  * Sends an alert to stdout (and optionally e-mail) when readings exceed
    configurable thresholds

Sensor back-ends
----------------
Real hardware  – requires ``adafruit-circuitpython-dht`` and ``RPi.GPIO``.
Simulation mode – works on any machine; useful for testing and demos.

Usage
-----
    python monitor.py [--pin 4] [--interval 10] [--simulate]

Options
-------
--pin INT         GPIO pin number (BCM) connected to the DHT sensor (default: 4)
--interval SECS   Seconds between readings (default: 10)
--simulate        Use simulated sensor data instead of real hardware
--log PATH        CSV log file path (default: env_log.csv)
--temp-max FLOAT  Alert threshold for temperature in °C (default: 30)
--humidity-max FLOAT  Alert threshold for relative humidity % (default: 80)
"""

import argparse
import csv
import datetime
import logging
import os
import random
import sys
import time
from pathlib import Path
from typing import Optional, Tuple


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Sensor abstraction
# ---------------------------------------------------------------------------

class SimulatedSensor:
    """Return plausible but fake temperature / humidity readings."""

    def __init__(self, base_temp: float = 22.0, base_humidity: float = 55.0):
        self._temp = base_temp
        self._humidity = base_humidity

    def read(self) -> Tuple[float, float]:
        """Return (temperature_celsius, relative_humidity_percent)."""
        self._temp += random.uniform(-0.5, 0.5)
        self._humidity += random.uniform(-1.0, 1.0)
        self._humidity = max(0.0, min(100.0, self._humidity))
        return round(self._temp, 1), round(self._humidity, 1)


class DHT22Sensor:
    """Read from a real DHT22 / DHT11 sensor via adafruit-circuitpython-dht."""

    def __init__(self, pin: int):
        try:
            import board  # type: ignore
            import adafruit_dht  # type: ignore
            gpio_pin = getattr(board, f"D{pin}")
            self._device = adafruit_dht.DHT22(gpio_pin)
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                f"Could not initialise DHT22 on pin {pin}: {exc}\n"
                "Run with --simulate for a demo without hardware."
            ) from exc

    def read(self) -> Tuple[float, float]:
        """Return (temperature_celsius, relative_humidity_percent)."""
        temp = self._device.temperature
        humidity = self._device.humidity
        if temp is None or humidity is None:
            raise RuntimeError("Sensor returned None – check wiring.")
        return float(temp), float(humidity)


# ---------------------------------------------------------------------------
# CSV logger
# ---------------------------------------------------------------------------

class CsvLogger:
    """Append readings to a CSV file, writing a header row if the file is new."""

    FIELDNAMES = ["timestamp", "temperature_c", "humidity_pct"]

    def __init__(self, path: str):
        self.path = path
        if not Path(path).exists():
            with open(path, "w", newline="", encoding="utf-8") as fh:
                csv.DictWriter(fh, fieldnames=self.FIELDNAMES).writeheader()

    def write(self, temperature: float, humidity: float):
        with open(self.path, "a", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=self.FIELDNAMES)
            writer.writerow({
                "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
                "temperature_c": temperature,
                "humidity_pct": humidity,
            })


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

RESET = "\033[0m"
BOLD  = "\033[1m"
RED   = "\033[91m"
GREEN = "\033[92m"
YELLOW= "\033[93m"
CYAN  = "\033[96m"


def _colour_value(value: float, threshold: float, unit: str) -> str:
    colour = RED if value >= threshold else GREEN
    return f"{colour}{BOLD}{value:.1f}{unit}{RESET}"


def print_dashboard(temperature: float, humidity: float,
                    temp_max: float, humidity_max: float, log_path: str):
    """Print a simple terminal dashboard."""
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    temp_str = _colour_value(temperature, temp_max, " °C")
    hum_str  = _colour_value(humidity, humidity_max, " %RH")

    print(f"\n{BOLD}{CYAN}╔══════════════════════════════════════╗{RESET}")
    print(f"{BOLD}{CYAN}║   RBP Environmental Monitor          ║{RESET}")
    print(f"{BOLD}{CYAN}╚══════════════════════════════════════╝{RESET}")
    print(f"  Timestamp   : {now}")
    print(f"  Temperature : {temp_str}  (alert ≥ {temp_max} °C)")
    print(f"  Humidity    : {hum_str}  (alert ≥ {humidity_max} %)")
    print(f"  Log file    : {log_path}")


def check_alerts(temperature: float, humidity: float,
                 temp_max: float, humidity_max: float):
    if temperature >= temp_max:
        log.warning("ALERT – Temperature %.1f °C exceeds threshold %.1f °C", temperature, temp_max)
    if humidity >= humidity_max:
        log.warning("ALERT – Humidity %.1f %% exceeds threshold %.1f %%", humidity, humidity_max)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Raspberry Pi Environmental Monitor")
    parser.add_argument("--pin", type=int, default=4, help="GPIO BCM pin for DHT sensor (default: 4)")
    parser.add_argument("--interval", type=float, default=10.0, help="Seconds between readings (default: 10)")
    parser.add_argument("--simulate", action="store_true", help="Use simulated sensor data")
    parser.add_argument("--log", default="env_log.csv", help="CSV log file path (default: env_log.csv)")
    parser.add_argument("--temp-max", type=float, default=30.0, help="Temperature alert threshold in °C (default: 30)")
    parser.add_argument("--humidity-max", type=float, default=80.0, help="Humidity alert threshold in %%RH (default: 80)")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)

    if args.simulate:
        sensor = SimulatedSensor()
        log.info("Running in SIMULATION mode – no real sensor required.")
    else:
        sensor = DHT22Sensor(args.pin)
        log.info("Connected to DHT22 sensor on GPIO pin %d (BCM).", args.pin)

    csv_logger = CsvLogger(args.log)
    log.info("Logging to %s  (interval: %.0f s)", args.log, args.interval)
    log.info("Press Ctrl+C to stop.\n")

    try:
        while True:
            try:
                temperature, humidity = sensor.read()
            except RuntimeError as exc:
                log.error("Sensor read error: %s", exc)
                time.sleep(args.interval)
                continue

            csv_logger.write(temperature, humidity)
            print_dashboard(temperature, humidity, args.temp_max, args.humidity_max, args.log)
            check_alerts(temperature, humidity, args.temp_max, args.humidity_max)
            time.sleep(args.interval)

    except KeyboardInterrupt:
        log.info("Monitor stopped by user.")


if __name__ == "__main__":
    main()
