"""
AISS Development
Central hub for the AISS product suite.

  Development — view products and slices, launch for development,
                create new slice scaffolds
  Shipping    — open the shipping station to manage the SD queue
"""

import importlib.util
import json
import os
import subprocess
import textwrap
import tkinter as tk
from tkinter import messagebox, ttk
from datetime import datetime

_DIR = os.path.dirname(os.path.abspath(__file__))

# ── Product registry ──────────────────────────────────────────────────────────
PRODUCTS = {
    "assistant": {
        "label":    "PI ASSISTANT",
        "launcher": "pi_assistant.py",
        "db":       "pi_assistant.db",
        "slices":   [],
    },
    "paralegal": {
        "label":    "PI PARALEGAL ASSISTANT",
        "launcher": "pi_paralegal_assistant.py",
        "db":       "pi_paralegal_assistant.db",
        "slices":   ["slice_legal.py"],
    },
    "construction": {
        "label":    "PI CONSTRUCTION ASSISTANT",
        "launcher": "pi_construction_assistant.py",
        "db":       "pi_construction_assistant.db",
        "slices":   ["slice_estimator.py"],
    },
}

# ── Theme ─────────────────────────────────────────────────────────────────────
BG        = "#0e1726"
FG        = "white"
FG_DIM    = "#aaaaaa"
FG_OK     = "#2ecc71"
FG_WARN   = "#e67e22"
FG_ERR    = "#e74c3c"
BTN_BLUE  = "#1f5f8b"
BTN_GREEN = "#1a5f2a"
BTN_GRAY  = "#7f8c8d"
BTN_RED   = "#7b241c"
F_NORM    = ("Helvetica", 10)
F_BOLD    = ("Helvetica", 10, "bold")
F_TITLE   = ("Helvetica", 14, "bold")
F_SMALL   = ("Helvetica", 9)
F_MONO    = ("Courier", 9)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _file_info(filename: str) -> str:
    """Return 'X KB — modified YYYY-MM-DD' or 'not found'."""
    path = os.path.join(_DIR, filename)
    if not os.path.exists(path):
        return "not found"
    size_kb = os.path.getsize(path) // 1024
    mtime   = datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d %H:%M")
    return f"{size_kb} KB  —  {mtime}"


def _is_running(launcher: str) -> int | None:
    """Return PID if launcher is running, else None."""
    try:
        r = subprocess.run(["pgrep", "-f", launcher], capture_output=True, text=True)
        pids = r.stdout.strip().split()
        return int(pids[0]) if pids else None
    except Exception:
        return None


def _kill(launcher: str):
    subprocess.run(["pkill", "-f", launcher], capture_output=True)


def _launch(launcher: str):
    env = os.environ.copy()
    env["DISPLAY"] = env.get("DISPLAY", ":0")
    subprocess.Popen(
        ["python3", os.path.join(_DIR, launcher)],
        cwd=_DIR, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def _discover_slices() -> list[str]:
    """Return all slice_*.py files in the app directory."""
    return sorted(
        f for f in os.listdir(_DIR)
        if f.startswith("slice_") and f.endswith(".py")
    )


def _slice_class_name(slice_file: str) -> str:
    """Extract the first class name from a slice file, or derive it."""
    path = os.path.join(_DIR, slice_file)
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("class ") and ":" in line:
                    return line.split("class ")[1].split("(")[0].split(":")[0].strip()
    except Exception:
        pass
    # Fallback: derive from filename  slice_foo.py → FooSlice
    name = slice_file.replace("slice_", "").replace(".py", "")
    return name.title().replace("_", "") + "Slice"


# ── Main app ──────────────────────────────────────────────────────────────────

class AISSDevelopment:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("AISS Development")
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        self._selected_product_key: str | None = None
        self.show_main_menu()

    def _clear(self):
        self.root.unbind("<Return>")
        for w in self.root.winfo_children():
            w.destroy()

    def _btn(self, parent, text, cmd, color=BTN_BLUE, width=24) -> tk.Button:
        return tk.Button(
            parent, text=text, command=cmd,
            bg=color, fg=FG, relief="flat", font=F_BOLD,
            padx=12, pady=7, width=width, cursor="hand2",
            activebackground=color, activeforeground=FG,
        )

    def _title(self, parent, text):
        tk.Label(parent, text=text, bg=BG, fg=FG, font=F_TITLE).pack(pady=(0, 16))

    # ── Main menu ──────────────────────────────────────────────────────────────

    def show_main_menu(self):
        self._clear()
        self.root.title("AISS Development")
        self.root.geometry("460x300")

        outer = tk.Frame(self.root, bg=BG, padx=60, pady=40)
        outer.pack(fill="both", expand=True)

        self._title(outer, "AISS Development")

        self._btn(outer, "Development", self.show_development, BTN_GREEN).pack(fill="x", pady=6)
        self._btn(outer, "Shipping",    self.show_shipping,    BTN_BLUE).pack(fill="x", pady=6)
        self._btn(outer, "Quit",        self.root.destroy,     BTN_GRAY).pack(fill="x", pady=(20, 0))

    # ── Development ────────────────────────────────────────────────────────────

    def show_development(self):
        self._clear()
        self.root.title("AISS Development — Products & Slices")
        self.root.geometry("760x560")

        outer = tk.Frame(self.root, bg=BG, padx=16, pady=14)
        outer.pack(fill="both", expand=True)

        self._title(outer, "Products & Slices")

        # ── Product tree ──────────────────────────────────────────────────────
        tree_frame = tk.Frame(outer, bg=BG)
        tree_frame.pack(fill="both", expand=True)

        style = ttk.Style()
        style.theme_use("default")
        style.configure("Dev.Treeview",
                        background="#0e1726", fieldbackground="#0e1726",
                        foreground="white", rowheight=22,
                        font=F_NORM)
        style.configure("Dev.Treeview.Heading",
                        background="#1f5f8b", foreground="white",
                        font=F_BOLD)
        style.map("Dev.Treeview", background=[("selected", "#2471a3")])

        cols = ("file", "db", "status")
        tree = ttk.Treeview(tree_frame, columns=cols, show="tree headings",
                            style="Dev.Treeview", height=14, selectmode="browse")
        tree.heading("#0",     text="Product / Slice")
        tree.heading("file",   text="File")
        tree.heading("db",     text="DB")
        tree.heading("status", text="Status")
        tree.column("#0",     width=200, anchor="w")
        tree.column("file",   width=200, anchor="w")
        tree.column("db",     width=160, anchor="w")
        tree.column("status", width=130, anchor="w")

        sb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)

        known_slices = {s for p in PRODUCTS.values() for s in p["slices"]}
        orphan_slices = [s for s in _discover_slices() if s not in known_slices]

        def load_tree():
            for row in tree.get_children():
                tree.delete(row)

            for key, prod in PRODUCTS.items():
                pid = _is_running(prod["launcher"])
                status = f"▶ running  PID {pid}" if pid else "◼ stopped"
                launcher_info = _file_info(prod["launcher"])

                db_path = os.path.join(_DIR, prod["db"])
                db_info = _file_info(prod["db"]) if os.path.exists(db_path) else "not created yet"

                node = tree.insert("", "end", iid=f"prod_{key}",
                                   text=f"  {prod['label']}",
                                   values=(prod["launcher"], prod["db"], status),
                                   open=True)

                # Slices belonging to this product
                for sf in prod["slices"]:
                    cls  = _slice_class_name(sf)
                    info = _file_info(sf)
                    exists = os.path.exists(os.path.join(_DIR, sf))
                    tree.insert(node, "end", iid=f"slice_{key}_{sf}",
                                text=f"      ↳ {cls}",
                                values=(sf, "—", "✓ exists" if exists else "✗ missing"))

            # Orphan slices (not assigned to any product)
            if orphan_slices:
                orphan_node = tree.insert("", "end", iid="orphans",
                                          text="  Unassigned Slices",
                                          values=("", "", ""), open=True)
                for sf in orphan_slices:
                    cls = _slice_class_name(sf)
                    tree.insert(orphan_node, "end", iid=f"orphan_{sf}",
                                text=f"      ↳ {cls}",
                                values=(sf, "—", "unassigned"))

        load_tree()

        # ── Detail strip ──────────────────────────────────────────────────────
        detail = tk.LabelFrame(outer, text="Selected Product", bg=BG, fg=FG_DIM, font=F_SMALL)
        detail.pack(fill="x", pady=(8, 4))
        detail_lbl = tk.Label(detail, text="Select a product above.",
                              bg=BG, fg=FG_DIM, font=F_MONO,
                              anchor="w", justify="left", padx=8, pady=4)
        detail_lbl.pack(fill="x")

        def on_select(event=None):
            sel = tree.selection()
            if not sel:
                return
            iid = sel[0]
            if not iid.startswith("prod_"):
                self._selected_product_key = None
                detail_lbl.config(text="Select a product row (not a slice).", fg=FG_DIM)
                return
            key = iid[len("prod_"):]
            self._selected_product_key = key
            prod = PRODUCTS[key]
            pid  = _is_running(prod["launcher"])
            lines = [
                f"Product  : {prod['label']}",
                f"Launcher : {prod['launcher']}   ({_file_info(prod['launcher'])})",
                f"Database : {prod['db']}   ({_file_info(prod['db'])})",
                f"Status   : {'▶ running — PID ' + str(pid) if pid else '◼ stopped'}",
            ]
            if prod["slices"]:
                lines.append(f"Slices   : {', '.join(prod['slices'])}")
            detail_lbl.config(text="\n".join(lines), fg=FG)

        tree.bind("<<TreeviewSelect>>", on_select)

        # ── Buttons ───────────────────────────────────────────────────────────
        btn_row = tk.Frame(outer, bg=BG)
        btn_row.pack(pady=8)

        def launch_selected():
            key = self._selected_product_key
            if not key:
                messagebox.showwarning("No Product", "Select a product row first.")
                return
            prod = PRODUCTS[key]
            pid  = _is_running(prod["launcher"])
            if pid:
                if not messagebox.askyesno(
                    "Already Running",
                    f"{prod['label']} is already running (PID {pid}).\n\nKill it and relaunch?"
                ):
                    return
                _kill(prod["launcher"])
                import time; time.sleep(1)
            _launch(prod["launcher"])
            import time; time.sleep(2)
            load_tree()
            on_select()

        def kill_selected():
            key = self._selected_product_key
            if not key:
                messagebox.showwarning("No Product", "Select a product row first.")
                return
            prod = PRODUCTS[key]
            pid  = _is_running(prod["launcher"])
            if not pid:
                messagebox.showinfo("Not Running", f"{prod['label']} is not running.")
                return
            _kill(prod["launcher"])
            import time; time.sleep(1)
            load_tree()
            on_select()

        self._btn(btn_row, "Launch",          launch_selected,      BTN_GREEN, 14).pack(side="left", padx=4)
        self._btn(btn_row, "Kill",             kill_selected,        BTN_RED,   10).pack(side="left", padx=4)
        self._btn(btn_row, "Refresh",          lambda: (load_tree(), on_select()), BTN_BLUE, 10).pack(side="left", padx=4)
        self._btn(btn_row, "Create New Slice", self.show_create_slice, BTN_BLUE, 16).pack(side="left", padx=4)
        self._btn(btn_row, "Back",             self.show_main_menu,   BTN_GRAY, 10).pack(side="left", padx=4)

    # ── Create new slice ───────────────────────────────────────────────────────

    def show_create_slice(self):
        self._clear()
        self.root.title("AISS Development — Create New Slice")
        self.root.geometry("600x480")

        outer = tk.Frame(self.root, bg=BG, padx=30, pady=20)
        outer.pack(fill="both", expand=True)

        self._title(outer, "Create New Slice")

        form = tk.Frame(outer, bg=BG)
        form.pack(fill="x")

        def lbl(text, row):
            tk.Label(form, text=text, bg=BG, fg=FG, font=F_BOLD,
                     anchor="e", width=18).grid(row=row, column=0, pady=8, sticky="e")

        lbl("Slice Name:", 0)
        name_var = tk.StringVar()
        name_entry = tk.Entry(form, textvariable=name_var, font=F_NORM, width=24)
        name_entry.grid(row=0, column=1, pady=8, padx=10, sticky="w")
        tk.Label(form, text="e.g.  dental   plumbing   hvac",
                 bg=BG, fg=FG_DIM, font=F_SMALL).grid(row=0, column=2, padx=4, sticky="w")

        lbl("Associate With:", 1)
        prod_var = tk.StringVar(value=list(PRODUCTS.keys())[0])
        prod_cb  = ttk.Combobox(form, textvariable=prod_var, state="readonly", width=30, font=F_NORM)
        prod_cb["values"] = [f"{k}  —  {v['label']}" for k, v in PRODUCTS.items()]
        prod_cb.current(0)
        prod_cb.grid(row=1, column=1, pady=8, padx=10, sticky="w")

        # Preview pane
        preview_frame = tk.LabelFrame(outer, text="Generated file preview",
                                      bg=BG, fg=FG_DIM, font=F_SMALL)
        preview_frame.pack(fill="both", expand=True, pady=8)
        preview_txt = tk.Text(preview_frame, bg="#0a1020", fg="#a8d8a8",
                              font=F_MONO, height=12, wrap="none",
                              state="disabled", relief="flat")
        preview_txt.pack(fill="both", expand=True, padx=4, pady=4)

        msg_var = tk.StringVar()
        tk.Label(outer, textvariable=msg_var, bg=BG, fg=FG_OK, font=F_SMALL).pack(pady=4)

        def _make_class_name(raw: str) -> str:
            return "".join(w.title() for w in raw.replace("-", "_").split("_")) + "Slice"

        def _make_screen_name(raw: str) -> str:
            return "show_" + raw.lower().replace("-", "_").replace(" ", "_") + "_screen"

        def update_preview(*_):
            raw = name_var.get().strip().lower().replace(" ", "_")
            if not raw:
                preview_txt.config(state="normal")
                preview_txt.delete("1.0", "end")
                preview_txt.config(state="disabled")
                return
            cls    = _make_class_name(raw)
            screen = _make_screen_name(raw)
            prod_key = prod_var.get().split("  —  ")[0].strip()
            prod_label = PRODUCTS.get(prod_key, {}).get("label", "")
            code = textwrap.dedent(f'''\
                """
                slice_{raw}.py — {cls} for {prod_label}.
                Extend JAIE_Master_System via Python MRO by including
                this mixin before the base class in the assembled app.
                """
                import tkinter as tk
                from tkinter import messagebox


                class {cls}:
                    """{prod_label} slice: {raw} features."""

                    def {screen}(self):
                        if not self._prepare_screen(require_login=True):
                            return
                        self.current_screen_id = "{raw.upper()}_SCREEN"
                        # TODO: build {raw}-specific UI here
                        messagebox.showinfo(
                            "{cls}",
                            "{cls} loaded.\\nBuild your screen here.",
                        )
                        self.show_main_menu()
            ''')
            preview_txt.config(state="normal")
            preview_txt.delete("1.0", "end")
            preview_txt.insert("1.0", code)
            preview_txt.config(state="disabled")

        name_var.trace_add("write", update_preview)
        prod_var.trace_add("write", update_preview)

        def create_slice():
            raw = name_var.get().strip().lower().replace(" ", "_").replace("-", "_")
            if not raw:
                messagebox.showwarning("Name Required", "Enter a slice name.")
                return
            filename = f"slice_{raw}.py"
            filepath = os.path.join(_DIR, filename)
            if os.path.exists(filepath):
                if not messagebox.askyesno("Overwrite?", f"{filename} already exists. Overwrite?"):
                    return

            cls    = _make_class_name(raw)
            screen = _make_screen_name(raw)
            prod_key   = prod_var.get().split("  —  ")[0].strip()
            prod_label = PRODUCTS.get(prod_key, {}).get("label", "")

            code = textwrap.dedent(f'''\
                """
                slice_{raw}.py — {cls} for {prod_label}.
                Extend JAIE_Master_System via Python MRO by including
                this mixin before the base class in the assembled app.
                """
                import tkinter as tk
                from tkinter import messagebox


                class {cls}:
                    """{prod_label} slice: {raw} features."""

                    def {screen}(self):
                        if not self._prepare_screen(require_login=True):
                            return
                        self.current_screen_id = "{raw.upper()}_SCREEN"
                        # TODO: build {raw}-specific UI here
                        messagebox.showinfo(
                            "{cls}",
                            "{cls} loaded.\\nBuild your screen here.",
                        )
                        self.show_main_menu()
            ''')

            with open(filepath, "w", encoding="utf-8") as f:
                f.write(code)

            # Register slice with product in PRODUCTS dict (in-memory only;
            # edit aiss_development.py PRODUCTS to make it permanent)
            if filename not in PRODUCTS[prod_key]["slices"]:
                PRODUCTS[prod_key]["slices"].append(filename)

            msg_var.set(f"Created: {filename}  —  class {cls}")
            name_var.set("")

        btn_row = tk.Frame(outer, bg=BG)
        btn_row.pack(pady=6)
        self._btn(btn_row, "Create Slice", create_slice,          BTN_GREEN, 16).pack(side="left", padx=6)
        self._btn(btn_row, "Back",         self.show_development, BTN_GRAY,  10).pack(side="left", padx=6)

        name_entry.focus_set()

    # ── Shipping ───────────────────────────────────────────────────────────────

    def show_shipping(self):
        ship_path = os.path.join(_DIR, "pi_shipping_station.py")
        if not os.path.exists(ship_path):
            messagebox.showerror("Not Found", f"Shipping station not found:\n{ship_path}")
            return
        env = os.environ.copy()
        env["DISPLAY"] = env.get("DISPLAY", ":0")
        subprocess.Popen(
            ["python3", ship_path],
            cwd=_DIR, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    AISSDevelopment(root)
    root.mainloop()
