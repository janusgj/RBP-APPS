"""
Tests for the Environmental Monitor application.
"""

import csv
import os
import tempfile
import unittest

import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'apps', 'env_monitor'))

from monitor import (
    SimulatedSensor,
    CsvLogger,
    check_alerts,
    parse_args,
)


class TestSimulatedSensor(unittest.TestCase):

    def test_returns_two_floats(self):
        sensor = SimulatedSensor()
        temp, humidity = sensor.read()
        self.assertIsInstance(temp, float)
        self.assertIsInstance(humidity, float)

    def test_humidity_clamped(self):
        sensor = SimulatedSensor(base_humidity=0.0)
        for _ in range(50):
            _, humidity = sensor.read()
            self.assertGreaterEqual(humidity, 0.0)
            self.assertLessEqual(humidity, 100.0)

    def test_values_change_over_time(self):
        sensor = SimulatedSensor()
        readings = [sensor.read() for _ in range(20)]
        temps = [r[0] for r in readings]
        self.assertGreater(len(set(temps)), 1)  # not all identical


class TestCsvLogger(unittest.TestCase):

    def test_creates_file_with_header(self):
        with tempfile.NamedTemporaryFile(suffix='.csv', delete=False) as tmp:
            path = tmp.name
        os.unlink(path)  # ensure file doesn't exist
        try:
            logger = CsvLogger(path)
            self.assertTrue(os.path.exists(path))
            with open(path, newline='', encoding='utf-8') as fh:
                reader = csv.DictReader(fh)
                self.assertEqual(reader.fieldnames, ['timestamp', 'temperature_c', 'humidity_pct'])
        finally:
            os.unlink(path)

    def test_appends_rows(self):
        with tempfile.NamedTemporaryFile(suffix='.csv', delete=False) as tmp:
            path = tmp.name
        os.unlink(path)
        try:
            logger = CsvLogger(path)
            logger.write(22.5, 60.0)
            logger.write(23.1, 61.5)
            with open(path, newline='', encoding='utf-8') as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]['temperature_c'], '22.5')
            self.assertEqual(rows[1]['humidity_pct'], '61.5')
        finally:
            os.unlink(path)


class TestParseArgs(unittest.TestCase):

    def test_defaults(self):
        args = parse_args([])
        self.assertEqual(args.pin, 4)
        self.assertEqual(args.interval, 10.0)
        self.assertFalse(args.simulate)
        self.assertEqual(args.log, 'env_log.csv')
        self.assertEqual(args.temp_max, 30.0)
        self.assertEqual(args.humidity_max, 80.0)

    def test_simulate_flag(self):
        args = parse_args(['--simulate'])
        self.assertTrue(args.simulate)

    def test_custom_values(self):
        args = parse_args(['--pin', '17', '--interval', '5', '--temp-max', '25'])
        self.assertEqual(args.pin, 17)
        self.assertEqual(args.interval, 5.0)
        self.assertEqual(args.temp_max, 25.0)


if __name__ == '__main__':
    unittest.main()
