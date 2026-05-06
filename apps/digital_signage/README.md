# Digital Signage

Fullscreen rotating-slide display for **retail, hospitality, and corporate lobbies**.

## Features

* Text-based slides with configurable background and foreground colours
* Configurable slide duration
* Fullscreen Tkinter window (no additional display server required on Pi)
* Driven by a simple JSON playlist – no code changes needed to update content
* Press **`Esc`** or **`q`** to quit

## Usage

```bash
# Default slides.json in same directory
python signage.py

# Custom slide file, 8-second interval
python signage.py --slides /home/pi/slides.json --interval 8
```

## Slide Format (`slides.json`)

```json
[
  {
    "type": "text",
    "message": "Welcome!",
    "bg": "#003f7f",
    "fg": "white"
  }
]
```

| Field | Description | Default |
|-------|-------------|---------|
| `type` | Slide type – only `"text"` supported currently | `"text"` |
| `message` | Text to display (use `\n` for newlines) | `""` |
| `bg` | Background colour (CSS colour string) | `"black"` |
| `fg` | Foreground / text colour | `"white"` |

## Auto-start on Boot

Add to `/etc/rc.local` (before `exit 0`):

```bash
DISPLAY=:0 python3 /home/pi/RBP-APPS/apps/digital_signage/signage.py &
```
