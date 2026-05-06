# RBP-APPS – Raspberry Pi Vertical Market Applications

A collection of ready-to-run Python applications targeting common Raspberry Pi vertical market use-cases.

## Applications

| App | Directory | Description |
|-----|-----------|-------------|
| Digital Signage | [`apps/digital_signage/`](apps/digital_signage/) | Fullscreen slideshow / message-board display for retail and hospitality |
| Environmental Monitor | [`apps/env_monitor/`](apps/env_monitor/) | Temperature & humidity logging for agriculture, labs, and cold-chain |
| Point of Sale | [`apps/pos/`](apps/pos/) | Lightweight CLI/terminal POS for small retail outlets |

## Requirements

* Raspberry Pi (any model with Python 3.8+)
* Raspbian / Raspberry Pi OS (Bullseye or later recommended)
* Python dependencies listed in each application's own `requirements.txt`

## Quick Start

```bash
# Clone the repository
git clone https://github.com/janusgj/RBP-APPS.git
cd RBP-APPS

# Install dependencies for an individual app, e.g. Digital Signage
pip install -r apps/digital_signage/requirements.txt

# Run the app
python apps/digital_signage/signage.py
```

## Project Structure

```
RBP-APPS/
├── README.md
└── apps/
    ├── digital_signage/   # Vertical market: Retail / Hospitality signage
    ├── env_monitor/       # Vertical market: Agriculture / Industrial monitoring
    └── pos/               # Vertical market: Small-retail Point of Sale
```

## Licence

MIT
