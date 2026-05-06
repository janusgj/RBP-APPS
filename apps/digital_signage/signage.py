"""
Digital Signage Application
============================
Vertical market: Retail / Hospitality

Displays a rotating set of slides (images or text messages) on a fullscreen
Tkinter window.  Slides are defined in ``slides.json`` (see example file).

Usage
-----
    python signage.py [--slides slides.json] [--interval 5]

Options
-------
--slides PATH     Path to the JSON file that lists slides (default: slides.json)
--interval SECS   Seconds each slide is shown (default: 5)
"""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import List, Dict


# ---------------------------------------------------------------------------
# Slide helpers
# ---------------------------------------------------------------------------

def load_slides(path: str) -> List[Dict]:
    """Load slide definitions from a JSON file."""
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list):
        raise ValueError("slides.json must contain a JSON array of slide objects")
    return data


def make_default_slides() -> List[Dict]:
    """Return a minimal set of built-in text slides used when no file is given."""
    return [
        {"type": "text", "message": "Welcome!", "bg": "#003f7f", "fg": "white"},
        {"type": "text", "message": "Raspberry Pi\nDigital Signage", "bg": "#7f0000", "fg": "white"},
        {"type": "text", "message": "Powered by\nRBP-APPS", "bg": "#007f3f", "fg": "white"},
    ]


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Raspberry Pi Digital Signage")
    parser.add_argument("--slides", default=None, help="Path to slides JSON file")
    parser.add_argument("--interval", type=float, default=5.0, help="Seconds per slide (default: 5)")
    return parser.parse_args(argv)


def main(argv=None):
    # Import tkinter lazily so that the module-level helpers can be imported
    # in unit tests on machines without a display.
    import tkinter as tk

    args = parse_args(argv)

    # Load slides
    if args.slides:
        slides = load_slides(args.slides)
    else:
        default_path = Path(__file__).parent / "slides.json"
        if default_path.exists():
            slides = load_slides(str(default_path))
        else:
            slides = make_default_slides()

    if not slides:
        print("No slides found – exiting.", file=sys.stderr)
        sys.exit(1)

    interval_ms = int(args.interval * 1000)

    root = tk.Tk()
    root.title("RBP Digital Signage")
    _SignageApp(root, slides, interval_ms)
    root.mainloop()


# ---------------------------------------------------------------------------
# Signage window (only instantiated from main() where tkinter is available)
# ---------------------------------------------------------------------------

class _SignageApp:
    """Fullscreen Tkinter digital-signage display."""

    def __init__(self, root, slides: List[Dict], interval_ms: int):
        import tkinter as tk
        self._tk = tk

        self.root = root
        self.slides = slides
        self.interval_ms = interval_ms
        self.index = 0

        # Fullscreen canvas
        self.root.attributes("-fullscreen", True)
        self.root.bind("<Escape>", lambda _e: self.root.destroy())
        self.root.bind("q", lambda _e: self.root.destroy())

        self.canvas = tk.Canvas(self.root, highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self._show_slide()

    def _show_slide(self):
        tk = self._tk
        slide = self.slides[self.index % len(self.slides)]
        kind = slide.get("type", "text")

        if kind == "text":
            self._render_text(slide)
        else:
            self._render_text({"message": f"[unsupported type: {kind}]", "bg": "black", "fg": "red"})

        self.index += 1
        self.root.after(self.interval_ms, self._show_slide)

    def _render_text(self, slide: Dict):
        tk = self._tk
        self.canvas.delete("all")
        self.canvas.config(bg=slide.get("bg", "black"))

        width = self.root.winfo_screenwidth()
        height = self.root.winfo_screenheight()

        font_size = max(24, height // 10)
        self.canvas.create_text(
            width // 2,
            height // 2,
            text=slide.get("message", ""),
            fill=slide.get("fg", "white"),
            font=("Helvetica", font_size, "bold"),
            justify=tk.CENTER,
        )


if __name__ == "__main__":
    main()
