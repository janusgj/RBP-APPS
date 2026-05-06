"""
Point of Sale (POS)
====================
Vertical market: Small Retail

A lightweight terminal-based POS system.

Features
--------
* Load a product catalogue from a JSON file
* Add items to a transaction by barcode / SKU or product name search
* Apply percentage or fixed-amount discounts
* Calculate totals and change
* Print a receipt to stdout (and optionally to a thermal printer via ``python-escpos``)
* Persist sales history to a CSV file

Usage
-----
    python pos.py [--catalogue catalogue.json] [--sales sales.csv]
"""

import argparse
import csv
import datetime
import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

class Product:
    """A product in the catalogue."""

    def __init__(self, sku: str, name: str, price: float, unit: str = "ea"):
        self.sku = sku
        self.name = name
        self.price = float(price)
        self.unit = unit

    def __repr__(self):
        return f"Product({self.sku!r}, {self.name!r}, {self.price:.2f})"


class LineItem:
    """A product line in the current transaction."""

    def __init__(self, product: Product, qty: float = 1.0):
        self.product = product
        self.qty = qty

    @property
    def subtotal(self) -> float:
        return self.product.price * self.qty


class Transaction:
    """Holds the state of one sale."""

    def __init__(self):
        self.items: List[LineItem] = []
        self.discount_pct: float = 0.0       # e.g. 10 for 10 %
        self.discount_fixed: float = 0.0     # in currency units
        self.started_at = datetime.datetime.now()
        self.transaction_id = self.started_at.strftime("%Y%m%d%H%M%S")

    def add_item(self, product: Product, qty: float = 1.0):
        # Merge into existing line if same SKU
        for line in self.items:
            if line.product.sku == product.sku:
                line.qty += qty
                return
        self.items.append(LineItem(product, qty))

    def remove_item(self, sku: str) -> bool:
        for i, line in enumerate(self.items):
            if line.product.sku == sku:
                del self.items[i]
                return True
        return False

    @property
    def subtotal(self) -> float:
        return sum(li.subtotal for li in self.items)

    @property
    def discount_amount(self) -> float:
        pct_disc = self.subtotal * self.discount_pct / 100.0
        return round(pct_disc + self.discount_fixed, 2)

    @property
    def total(self) -> float:
        return round(max(0.0, self.subtotal - self.discount_amount), 2)

    def change(self, tendered: float) -> float:
        return round(tendered - self.total, 2)


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------

def load_catalogue(path: str) -> Dict[str, Product]:
    """Return a dict of {sku: Product} from a JSON catalogue file."""
    with open(path, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    catalogue: Dict[str, Product] = {}
    for entry in raw:
        p = Product(
            sku=str(entry["sku"]),
            name=entry["name"],
            price=float(entry["price"]),
            unit=entry.get("unit", "ea"),
        )
        catalogue[p.sku] = p
    return catalogue


def make_demo_catalogue() -> Dict[str, Product]:
    """Return a small built-in demo catalogue."""
    items = [
        Product("001", "Apple",           0.30, "ea"),
        Product("002", "Banana",          0.20, "ea"),
        Product("003", "Milk 1L",         1.20, "ea"),
        Product("004", "Bread Loaf",      2.50, "ea"),
        Product("005", "Cheddar Cheese",  3.80, "ea"),
        Product("006", "Orange Juice 1L", 2.00, "ea"),
        Product("007", "Eggs (12)",       2.80, "ea"),
        Product("008", "Butter 250g",     1.90, "ea"),
    ]
    return {p.sku: p for p in items}


# ---------------------------------------------------------------------------
# Receipt printer
# ---------------------------------------------------------------------------

SEPARATOR = "─" * 42

def format_receipt(txn: Transaction, tendered: Optional[float] = None) -> str:
    lines = [
        "╔══════════════════════════════════════════╗",
        "║            RBP Point of Sale             ║",
        "╚══════════════════════════════════════════╝",
        f"  Transaction: {txn.transaction_id}",
        f"  Date/Time  : {txn.started_at.strftime('%Y-%m-%d %H:%M:%S')}",
        SEPARATOR,
    ]
    for li in txn.items:
        name = li.product.name[:20]
        qty_str = f"{li.qty:.0f}" if li.qty == int(li.qty) else f"{li.qty:.2f}"
        sub_str = f"£{li.subtotal:>7.2f}"
        lines.append(f"  {name:<20} x{qty_str:<4} {sub_str}")
    lines.append(SEPARATOR)
    lines.append(f"  {'Subtotal':<30} £{txn.subtotal:>7.2f}")
    if txn.discount_amount:
        lines.append(f"  {'Discount':<30} £{txn.discount_amount:>7.2f}")
    lines.append(f"  {'TOTAL':<30} £{txn.total:>7.2f}")
    if tendered is not None:
        lines.append(f"  {'Tendered':<30} £{tendered:>7.2f}")
        lines.append(f"  {'Change':<30} £{txn.change(tendered):>7.2f}")
    lines.append(SEPARATOR)
    lines.append("        Thank you – please come again!")
    lines.append(SEPARATOR)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Sales logger
# ---------------------------------------------------------------------------

class SalesLogger:
    FIELDNAMES = ["transaction_id", "timestamp", "items", "subtotal", "discount", "total"]

    def __init__(self, path: str):
        self.path = path
        if not Path(path).exists():
            with open(path, "w", newline="", encoding="utf-8") as fh:
                csv.DictWriter(fh, fieldnames=self.FIELDNAMES).writeheader()

    def record(self, txn: Transaction):
        items_str = "; ".join(
            f"{li.product.sku}×{li.qty}" for li in txn.items
        )
        with open(self.path, "a", newline="", encoding="utf-8") as fh:
            csv.DictWriter(fh, fieldnames=self.FIELDNAMES).writerow({
                "transaction_id": txn.transaction_id,
                "timestamp": txn.started_at.isoformat(timespec="seconds"),
                "items": items_str,
                "subtotal": f"{txn.subtotal:.2f}",
                "discount": f"{txn.discount_amount:.2f}",
                "total": f"{txn.total:.2f}",
            })


# ---------------------------------------------------------------------------
# CLI helpers
# ---------------------------------------------------------------------------

def _input(prompt: str) -> str:
    """Read a line from stdin, stripping whitespace."""
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        return "q"


def find_product(catalogue: Dict[str, Product], query: str) -> Optional[Product]:
    """Look up a product by exact SKU, or by substring of the name."""
    if query in catalogue:
        return catalogue[query]
    query_lower = query.lower()
    matches = [p for p in catalogue.values() if query_lower in p.name.lower()]
    if len(matches) == 1:
        return matches[0]
    if matches:
        print("  Multiple matches:")
        for p in matches:
            print(f"    [{p.sku}] {p.name}  £{p.price:.2f}")
    return None


def list_catalogue(catalogue: Dict[str, Product]):
    print(f"\n  {'SKU':<6} {'Name':<25} {'Price':>8}  Unit")
    print("  " + SEPARATOR)
    for p in catalogue.values():
        print(f"  {p.sku:<6} {p.name:<25} £{p.price:>7.2f}  {p.unit}")


# ---------------------------------------------------------------------------
# Main interactive loop
# ---------------------------------------------------------------------------

HELP_TEXT = """
Commands
────────
  <SKU> [qty]    Add item by SKU (e.g. "003" or "003 2")
  find <name>    Search catalogue by name
  list           Show full catalogue
  remove <SKU>   Remove line item from transaction
  disc% <n>      Apply n% percentage discount
  disc£ <n>      Apply fixed £n discount
  void           Void (clear) the current transaction
  pay            Finalise sale – enter amount tendered
  quit / q       Quit
"""


def run_pos(catalogue: Dict[str, Product], sales_logger: SalesLogger):
    """Interactive POS session."""
    txn = Transaction()

    print("\n" + "═" * 44)
    print("  RBP Point of Sale  –  type 'help' for commands")
    print("═" * 44)

    while True:
        # Show running total
        print(f"\n  Items: {len(txn.items)}   Total: £{txn.total:.2f}")
        cmd = _input("  > ")

        if not cmd:
            continue

        tokens = cmd.split()
        verb = tokens[0].lower()

        if verb in ("q", "quit", "exit"):
            print("  Goodbye.")
            break

        elif verb == "help":
            print(HELP_TEXT)

        elif verb == "list":
            list_catalogue(catalogue)

        elif verb == "void":
            txn = Transaction()
            print("  Transaction voided.")

        elif verb.startswith("disc%"):
            try:
                txn.discount_pct = float(tokens[1])
                print(f"  Percentage discount set: {txn.discount_pct:.1f}%")
            except (IndexError, ValueError):
                print("  Usage: disc% <percentage>")

        elif verb.startswith("disc£"):
            try:
                txn.discount_fixed = float(tokens[1])
                print(f"  Fixed discount set: £{txn.discount_fixed:.2f}")
            except (IndexError, ValueError):
                print("  Usage: disc£ <amount>")

        elif verb == "remove":
            if len(tokens) < 2:
                print("  Usage: remove <SKU>")
            elif txn.remove_item(tokens[1]):
                print(f"  Removed {tokens[1]}.")
            else:
                print(f"  SKU {tokens[1]} not in transaction.")

        elif verb == "find":
            query = " ".join(tokens[1:])
            p = find_product(catalogue, query)
            if p:
                print(f"  [{p.sku}] {p.name}  £{p.price:.2f} / {p.unit}")
            else:
                print(f"  No product found for '{query}'.")

        elif verb == "pay":
            if not txn.items:
                print("  No items in transaction.")
                continue
            tendered_str = _input(f"  Total £{txn.total:.2f}  –  Enter amount tendered: £")
            try:
                tendered = float(tendered_str)
            except ValueError:
                print("  Invalid amount.")
                continue
            if tendered < txn.total:
                print(f"  Insufficient – need £{txn.total - tendered:.2f} more.")
                continue
            receipt = format_receipt(txn, tendered=tendered)
            print("\n" + receipt)
            sales_logger.record(txn)
            txn = Transaction()

        else:
            # Treat as SKU [qty]
            sku = tokens[0]
            qty = 1.0
            if len(tokens) >= 2:
                try:
                    qty = float(tokens[1])
                except ValueError:
                    print(f"  Invalid quantity '{tokens[1]}'.")
                    continue
            p = find_product(catalogue, sku)
            if p:
                txn.add_item(p, qty)
                print(f"  Added: {p.name} x{qty:.0f}  (£{p.price:.2f} ea)")
            else:
                print(f"  Unknown SKU/command: '{sku}'.  Type 'help' for help.")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Raspberry Pi Point of Sale")
    parser.add_argument("--catalogue", default=None, help="Path to catalogue JSON file")
    parser.add_argument("--sales", default="sales.csv", help="Path to sales CSV log (default: sales.csv)")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)

    if args.catalogue:
        catalogue = load_catalogue(args.catalogue)
    else:
        default_path = Path(__file__).parent / "catalogue.json"
        if default_path.exists():
            catalogue = load_catalogue(str(default_path))
        else:
            catalogue = make_demo_catalogue()
            print("  [INFO] Using built-in demo catalogue (no catalogue.json found).")

    sales_logger = SalesLogger(args.sales)
    run_pos(catalogue, sales_logger)


if __name__ == "__main__":
    main()
