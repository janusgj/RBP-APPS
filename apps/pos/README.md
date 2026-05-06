# Point of Sale (POS)

A lightweight terminal POS system for **small retail, market stalls, and pop-up shops**.

## Features

* Product catalogue driven by a JSON file
* Search products by SKU or name
* Quantity support (e.g. `003 3` to add three milks)
* Percentage and fixed-amount discounts
* On-screen receipt with change calculation
* Sales history logged to CSV

## Usage

```bash
# Demo mode (built-in catalogue)
python pos.py

# Custom catalogue
python pos.py --catalogue /home/pi/my_shop.json --sales /home/pi/sales.csv
```

## Interactive Commands

| Command | Description |
|---------|-------------|
| `<SKU> [qty]` | Add item to transaction (e.g. `003` or `003 2`) |
| `find <name>` | Search catalogue by product name |
| `list` | Display full catalogue |
| `remove <SKU>` | Remove line from current transaction |
| `disc% <n>` | Apply n% discount |
| `disc£ <n>` | Apply fixed £n discount |
| `pay` | Finalise sale – prints receipt and resets |
| `void` | Void / clear current transaction |
| `quit` | Exit |

## Catalogue Format (`catalogue.json`)

```json
[
  {"sku": "001", "name": "Apple", "price": 0.30, "unit": "ea"},
  {"sku": "002", "name": "Milk 1L", "price": 1.20, "unit": "ea"}
]
```

## Sales Log Format (`sales.csv`)

```
transaction_id,timestamp,items,subtotal,discount,total
20240115120000,2024-01-15T12:00:00,001×2;003×1,1.80,0.00,1.80
```
