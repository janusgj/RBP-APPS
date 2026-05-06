"""
Tests for the Digital Signage application.
"""

import json
import os
import tempfile
import unittest

import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'apps', 'digital_signage'))

from signage import load_slides, make_default_slides, parse_args


class TestLoadSlides(unittest.TestCase):

    def test_load_valid_json(self):
        slides = [{"type": "text", "message": "Hello", "bg": "black", "fg": "white"}]
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False, encoding='utf-8') as f:
            json.dump(slides, f)
            path = f.name
        try:
            loaded = load_slides(path)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0]['message'], 'Hello')
        finally:
            os.unlink(path)

    def test_invalid_json_structure_raises(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False, encoding='utf-8') as f:
            json.dump({"not": "a list"}, f)
            path = f.name
        try:
            with self.assertRaises(ValueError):
                load_slides(path)
        finally:
            os.unlink(path)


class TestMakeDefaultSlides(unittest.TestCase):

    def test_returns_list(self):
        slides = make_default_slides()
        self.assertIsInstance(slides, list)
        self.assertGreater(len(slides), 0)

    def test_all_have_type(self):
        slides = make_default_slides()
        for slide in slides:
            self.assertIn('type', slide)


class TestParseArgs(unittest.TestCase):

    def test_defaults(self):
        args = parse_args([])
        self.assertIsNone(args.slides)
        self.assertEqual(args.interval, 5.0)

    def test_custom_interval(self):
        args = parse_args(['--interval', '10'])
        self.assertEqual(args.interval, 10.0)

    def test_custom_slides(self):
        args = parse_args(['--slides', '/tmp/test.json'])
        self.assertEqual(args.slides, '/tmp/test.json')


if __name__ == '__main__':
    unittest.main()
