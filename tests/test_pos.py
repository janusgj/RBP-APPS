"""
Tests for the Point of Sale application.
"""

import csv
import io
import os
import tempfile
import unittest

import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'apps', 'pos'))

from pos import (
    Product,
    LineItem,
    Transaction,
    make_demo_catalogue,
    load_catalogue,
    format_receipt,
    SalesLogger,
    find_product,
    parse_args,
)


class TestProduct(unittest.TestCase):

    def test_attributes(self):
        p = Product('001', 'Apple', 0.30, 'ea')
        self.assertEqual(p.sku, '001')
        self.assertEqual(p.name, 'Apple')
        self.assertAlmostEqual(p.price, 0.30)
        self.assertEqual(p.unit, 'ea')


class TestLineItem(unittest.TestCase):

    def test_subtotal(self):
        p = Product('001', 'Apple', 0.30)
        li = LineItem(p, qty=3)
        self.assertAlmostEqual(li.subtotal, 0.90)


class TestTransaction(unittest.TestCase):

    def _make_txn(self):
        txn = Transaction()
        txn.add_item(Product('001', 'Apple', 0.30), qty=2)
        txn.add_item(Product('003', 'Milk', 1.20), qty=1)
        return txn

    def test_subtotal(self):
        txn = self._make_txn()
        self.assertAlmostEqual(txn.subtotal, 0.60 + 1.20)

    def test_total_no_discount(self):
        txn = self._make_txn()
        self.assertAlmostEqual(txn.total, txn.subtotal)

    def test_percentage_discount(self):
        txn = self._make_txn()
        txn.discount_pct = 10
        self.assertAlmostEqual(txn.total, txn.subtotal * 0.90, places=2)

    def test_fixed_discount(self):
        txn = self._make_txn()
        txn.discount_fixed = 0.50
        self.assertAlmostEqual(txn.total, txn.subtotal - 0.50, places=2)

    def test_change(self):
        txn = self._make_txn()
        tendered = txn.total + 1.00
        self.assertAlmostEqual(txn.change(tendered), 1.00, places=2)

    def test_add_item_merges_same_sku(self):
        txn = Transaction()
        p = Product('001', 'Apple', 0.30)
        txn.add_item(p, qty=1)
        txn.add_item(p, qty=2)
        self.assertEqual(len(txn.items), 1)
        self.assertAlmostEqual(txn.items[0].qty, 3)

    def test_remove_item(self):
        txn = self._make_txn()
        removed = txn.remove_item('001')
        self.assertTrue(removed)
        self.assertEqual(len(txn.items), 1)

    def test_remove_nonexistent(self):
        txn = self._make_txn()
        removed = txn.remove_item('999')
        self.assertFalse(removed)

    def test_total_never_negative(self):
        txn = Transaction()
        txn.add_item(Product('001', 'Apple', 0.30))
        txn.discount_fixed = 100.0
        self.assertGreaterEqual(txn.total, 0.0)


class TestFormatReceipt(unittest.TestCase):

    def test_receipt_contains_total(self):
        txn = Transaction()
        txn.add_item(Product('001', 'Apple', 0.30), qty=2)
        receipt = format_receipt(txn, tendered=1.00)
        self.assertIn('0.60', receipt)
        self.assertIn('TOTAL', receipt)
        self.assertIn('Change', receipt)


class TestLoadCatalogue(unittest.TestCase):

    def test_load_valid_json(self):
        data = '[{"sku":"A1","name":"Widget","price":9.99,"unit":"ea"}]'
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False, encoding='utf-8') as f:
            f.write(data)
            path = f.name
        try:
            cat = load_catalogue(path)
            self.assertIn('A1', cat)
            self.assertAlmostEqual(cat['A1'].price, 9.99)
        finally:
            os.unlink(path)

    def test_demo_catalogue_not_empty(self):
        cat = make_demo_catalogue()
        self.assertGreater(len(cat), 0)


class TestFindProduct(unittest.TestCase):

    def setUp(self):
        self.cat = make_demo_catalogue()

    def test_find_by_exact_sku(self):
        p = find_product(self.cat, '001')
        self.assertIsNotNone(p)
        self.assertEqual(p.name, 'Apple')

    def test_find_by_name_substring(self):
        p = find_product(self.cat, 'Milk')
        self.assertIsNotNone(p)
        self.assertEqual(p.sku, '003')

    def test_not_found(self):
        p = find_product(self.cat, 'zzz_nonexistent')
        self.assertIsNone(p)


class TestSalesLogger(unittest.TestCase):

    def test_creates_and_appends(self):
        with tempfile.NamedTemporaryFile(suffix='.csv', delete=False) as tmp:
            path = tmp.name
        os.unlink(path)
        try:
            logger = SalesLogger(path)
            txn = Transaction()
            txn.add_item(Product('001', 'Apple', 0.30), qty=1)
            logger.record(txn)
            with open(path, newline='', encoding='utf-8') as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['total'], '0.30')
        finally:
            os.unlink(path)


class TestParseArgs(unittest.TestCase):

    def test_defaults(self):
        args = parse_args([])
        self.assertIsNone(args.catalogue)
        self.assertEqual(args.sales, 'sales.csv')


if __name__ == '__main__':
    unittest.main()
