"""
AISS Development
Single-login hub for the AISS product suite.

Developer: Development + Shipping
Clerk:     Shipping only
"""

import json
import os
import shlex
import sqlite3
import subprocess
import textwrap
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from datetime import datetime

_DIR = os.path.dirname(os.path.abspath(__file__))

# ── Product registry ──────────────────────────────────────────────────────────
PRODUCTS = {
    "assistant": {
        "label":             "PI ASSISTANT",
        "launcher":          "pi_assistant.py",
        "db":                "pi_assistant.db",
        "slices":            [],
        "shipping_variants": ["assistant_32", "assistant_64"],
    },
    "paralegal": {
        "label":             "PI PARALEGAL ASSISTANT",
        "launcher":          "pi_paralegal_assistant.py",
        "db":                "pi_paralegal_assistant.db",
        "slices":            ["slice_legal.py"],
        "shipping_variants": ["paralegal"],
    },
    "construction": {
        "label":             "PI CONSTRUCTION ASSISTANT",
        "launcher":          "pi_construction_assistant.py",
        "db":                "pi_construction_assistant.db",
        "slices":            ["slice_estimator.py"],
        "shipping_variants": ["construction"],
    },
}

# ── Shipping variants ─────────────────────────────────────────────────────────
SHIPPING_VARIANTS = {
    "assistant_32": {
        "label":        "PI ASSISTANT 32-bit  (Pi Zero — Bookworm Lite)",
        "app_entry":    "pi_assistant.py",
        "app_db":       "pi_assistant.db",
        "display_name": "PI Assistant",
        "edition":      "General",
        "code":         "A32",
        "profile":      "zero2",
    },
    "assistant_64": {
        "label":        "PI ASSISTANT 64-bit  (Trixie)",
        "app_entry":    "pi_assistant.py",
        "app_db":       "pi_assistant.db",
        "display_name": "PI Assistant",
        "edition":      "General",
        "code":         "A64",
        "profile":      "pi64",
    },
    "paralegal": {
        "label":        "PI PARALEGAL ASSISTANT",
        "app_entry":    "pi_paralegal_assistant.py",
        "app_db":       "pi_paralegal_assistant.db",
        "display_name": "PI Paralegal Assistant",
        "edition":      "Legal",
        "code":         "LEG",
        "profile":      "zero2",
    },
    "construction": {
        "label":        "PI CONSTRUCTION ASSISTANT",
        "app_entry":    "pi_construction_assistant.py",
        "app_db":       "pi_construction_assistant.db",
        "display_name": "PI Construction Assistant",
        "edition":      "Construction",
        "code":         "CON",
        "profile":      "zero2",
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
BTN_AMBER = "#7d6608"
F_NORM    = ("Helvetica", 10)
F_BOLD    = ("Helvetica", 10, "bold")
F_TITLE   = ("Helvetica", 14, "bold")
F_SMALL   = ("Helvetica", 9)
F_MONO    = ("Courier", 9)

_DB_PATH = os.path.join(_DIR, "shipping_station.db")


class AISSDevelopment:

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("AISS Development")
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        self.session: dict | None = None
        self._init_db()
        self._seed_dev_slices()
        self.show_login()

    # ── DB ────────────────────────────────────────────────────────────────────

    def _db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(_DB_PATH)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_db(self):
        conn = self._db()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS staff (
                staff_id  INTEGER PRIMARY KEY AUTOINCREMENT,
                name      TEXT NOT NULL,
                user_id   TEXT NOT NULL UNIQUE,
                pin       TEXT NOT NULL,
                role      TEXT NOT NULL CHECK(role IN ('developer','clerk')),
                active    INTEGER DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS dev_slices (
                slice_id     INTEGER PRIMARY KEY AUTOINCREMENT,
                slice_name   TEXT NOT NULL,
                slice_file   TEXT,
                product_key  TEXT NOT NULL,
                status       TEXT DEFAULT 'development'
                             CHECK(status IN ('development','ready','future')),
                notes        TEXT,
                created_date TEXT NOT NULL,
                created_by   TEXT NOT NULL,
                last_shipped TEXT
            );

            CREATE TABLE IF NOT EXISTS shipping_log (
                log_id         INTEGER PRIMARY KEY AUTOINCREMENT,
                slice_id       INTEGER REFERENCES dev_slices(slice_id),
                serial_number  TEXT NOT NULL,
                created_date   TEXT NOT NULL,
                variant_key    TEXT NOT NULL,
                app_entry      TEXT NOT NULL,
                target_user    TEXT NOT NULL,
                sd_size_gb     TEXT,
                market_edition TEXT,
                created_by     TEXT NOT NULL,
                log_file       TEXT,
                notes          TEXT
            );
        """)
        conn.commit()

        # Seed developer account if no staff exist
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM staff")
        if c.fetchone()[0] == 0:
            conn.execute(
                "INSERT INTO staff (name, user_id, pin, role) VALUES (?,?,?,?)",
                ("Gerald Jansen", "janusgj", "012640", "developer"),
            )
            conn.commit()
        conn.close()

    def _seed_dev_slices(self):
        conn = self._db()
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM dev_slices")
        if c.fetchone()[0] == 0:
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            seeds = [
                ("PI ASSISTANT Core",  None,                "assistant",   "development",
                 "Base general assistant — no slice file required."),
                ("Legal Slice",        "slice_legal.py",    "paralegal",   "development",
                 "Paralegal features: legal matters, court dates, appointments."),
                ("Estimator Slice",    "slice_estimator.py","construction","development",
                 "Job estimating for trades (roofing, painting, HVAC, etc.)."),
            ]
            for name, sf, prod, status, notes in seeds:
                conn.execute(
                    "INSERT INTO dev_slices (slice_name,slice_file,product_key,status,notes,created_date,created_by)"
                    " VALUES (?,?,?,?,?,?,'janusgj')",
                    (name, sf, prod, status, notes, now),
                )
            conn.commit()
        conn.close()

    # ── UI helpers ────────────────────────────────────────────────────────────

    def _clear(self):
        self.root.unbind("<Return>")
        for w in self.root.winfo_children():
            w.destroy()

    def _btn(self, parent, text, cmd, color=BTN_BLUE, width=22) -> tk.Button:
        return tk.Button(
            parent, text=text, command=cmd,
            bg=color, fg=FG, relief="flat", font=F_BOLD,
            padx=10, pady=6, width=width, cursor="hand2",
            activebackground=color, activeforeground=FG,
        )

    def _title(self, parent, text):
        tk.Label(parent, text=text, bg=BG, fg=FG, font=F_TITLE).pack(pady=(0, 14))

    def _styled_tree(self, parent, cols: dict, height=10) -> ttk.Treeview:
        style = ttk.Style()
        style.theme_use("default")
        style.configure("AISS.Treeview",
                        background="#0e1726", fieldbackground="#0e1726",
                        foreground="white", rowheight=22, font=F_NORM)
        style.configure("AISS.Treeview.Heading",
                        background="#1f5f8b", foreground="white", font=F_BOLD)
        style.map("AISS.Treeview", background=[("selected", "#2471a3")])

        tree = ttk.Treeview(parent, columns=list(cols.keys()),
                            show="headings", style="AISS.Treeview",
                            height=height, selectmode="browse")
        for col, (label, width) in cols.items():
            tree.heading(col, text=label)
            tree.column(col, width=width, anchor="w")
        return tree

    # ── Login ─────────────────────────────────────────────────────────────────

    def show_login(self):
        self._clear()
        self.session = None
        self.root.title("AISS Development — Login")
        self.root.geometry("420x300")

        outer = tk.Frame(self.root, bg=BG, padx=40, pady=30)
        outer.pack(fill="both", expand=True)
        self._title(outer, "AISS Development")

        form = tk.Frame(outer, bg=BG)
        form.pack()

        tk.Label(form, text="User ID:", bg=BG, fg=FG, font=F_BOLD,
                 anchor="e", width=12).grid(row=0, column=0, pady=6, sticky="e")
        uid_var = tk.StringVar()
        uid_ent = tk.Entry(form, textvariable=uid_var, font=F_NORM, width=20)
        uid_ent.grid(row=0, column=1, pady=6, padx=8)

        tk.Label(form, text="PIN:", bg=BG, fg=FG, font=F_BOLD,
                 anchor="e", width=12).grid(row=1, column=0, pady=6, sticky="e")
        pin_var = tk.StringVar()
        tk.Entry(form, textvariable=pin_var, show="*", font=F_NORM,
                 width=20).grid(row=1, column=1, pady=6, padx=8)

        msg_var = tk.StringVar()
        tk.Label(outer, textvariable=msg_var, bg=BG, fg=FG_ERR,
                 font=F_SMALL).pack(pady=4)

        def attempt(event=None):
            uid = uid_var.get().strip()
            pin = pin_var.get().strip()
            conn = self._db()
            c = conn.cursor()
            c.execute(
                "SELECT staff_id,name,user_id,role FROM staff"
                " WHERE user_id=? AND pin=? AND active=1",
                (uid, pin),
            )
            row = c.fetchone()
            conn.close()
            if row:
                self.session = {"staff_id": row[0], "name": row[1],
                                "user_id": row[2], "role": row[3]}
                self.show_main_menu()
            else:
                msg_var.set("Invalid User ID or PIN.")

        self.root.bind("<Return>", attempt)
        self._btn(outer, "Login", attempt, BTN_GREEN, 16).pack(pady=8)
        uid_ent.focus_set()

    # ── Main menu ─────────────────────────────────────────────────────────────

    def show_main_menu(self):
        self._clear()
        role = self.session["role"]
        self.root.title(f"AISS Development — {self.session['name']}")
        self.root.geometry("460x320")

        outer = tk.Frame(self.root, bg=BG, padx=60, pady=36)
        outer.pack(fill="both", expand=True)
        self._title(outer, "AISS Development")

        tk.Label(outer, text=f"{self.session['name']}  ·  {role.title()}",
                 bg=BG, fg=FG_DIM, font=F_SMALL).pack(pady=(0, 18))

        if role == "developer":
            self._btn(outer, "Development", self.show_development,
                      BTN_GREEN).pack(fill="x", pady=5)

        self._btn(outer, "Shipping", self.show_shipping,
                  BTN_BLUE).pack(fill="x", pady=5)
        self._btn(outer, "Logout", self.show_login,
                  BTN_GRAY).pack(fill="x", pady=(20, 0))

    # ── Development ───────────────────────────────────────────────────────────

    def show_development(self):
        self._clear()
        self.root.title("AISS Development — Development")
        self.root.geometry("820x600")

        outer = tk.Frame(self.root, bg=BG, padx=16, pady=14)
        outer.pack(fill="both", expand=True)
        self._title(outer, "Development")

        cols = {
            "slice_name":  ("Slice / Product",  200),
            "product":     ("Product",           160),
            "slice_file":  ("File",              180),
            "notes":       ("Notes",             200),
            "created":     ("Created",           110),
        }
        tree = self._styled_tree(outer, cols, height=12)

        sb = ttk.Scrollbar(outer, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True, pady=4)

        def load():
            for r in tree.get_children():
                tree.delete(r)
            conn = self._db()
            c = conn.cursor()
            c.execute(
                "SELECT slice_id,slice_name,product_key,slice_file,notes,created_date"
                " FROM dev_slices WHERE status='development' ORDER BY slice_id",
            )
            for row in c.fetchall():
                sid, name, prod_key, sf, notes, created = row
                prod_label = PRODUCTS.get(prod_key, {}).get("label", prod_key)
                tree.insert("", "end", iid=str(sid),
                            values=(name, prod_label, sf or "—",
                                    (notes or "")[:60], created[:10]))
            conn.close()

        load()

        # Detail strip
        detail = tk.LabelFrame(outer, text="Selected", bg=BG, fg=FG_DIM, font=F_SMALL)
        detail.pack(fill="x", pady=(6, 2))
        detail_lbl = tk.Label(detail, text="Select a slice above.",
                              bg=BG, fg=FG_DIM, font=F_MONO,
                              anchor="w", padx=8, pady=4)
        detail_lbl.pack(fill="x")

        selected_id: list[int | None] = [None]

        def on_select(event=None):
            sel = tree.selection()
            if not sel:
                selected_id[0] = None
                detail_lbl.config(text="Select a slice above.", fg=FG_DIM)
                return
            sid = int(sel[0])
            selected_id[0] = sid
            conn = self._db()
            c = conn.cursor()
            c.execute("SELECT slice_name,product_key,slice_file,notes,created_date,created_by"
                      " FROM dev_slices WHERE slice_id=?", (sid,))
            row = c.fetchone()
            conn.close()
            if not row:
                return
            name, prod_key, sf, notes, created, by = row
            prod_label = PRODUCTS.get(prod_key, {}).get("label", prod_key)
            file_status = ""
            if sf:
                exists = os.path.exists(os.path.join(_DIR, sf))
                file_status = f"  ({'✓ exists' if exists else '✗ MISSING'})"
            detail_lbl.config(
                text=f"  {name}  |  {prod_label}  |  {sf or 'no file'}{file_status}"
                     f"\n  Notes: {notes or '—'}"
                     f"\n  Created: {created[:10]}  by {by}",
                fg=FG,
            )

        tree.bind("<<TreeviewSelect>>", on_select)

        def mark_ready():
            sid = selected_id[0]
            if sid is None:
                messagebox.showwarning("None Selected", "Select a slice first.")
                return
            conn = self._db()
            c = conn.cursor()
            c.execute("SELECT slice_name FROM dev_slices WHERE slice_id=?", (sid,))
            row = c.fetchone()
            conn.close()
            if not row:
                return
            if messagebox.askyesno("Mark Ready",
                                   f"Mark '{row[0]}' as ready for shipment?"):
                conn = self._db()
                conn.execute("UPDATE dev_slices SET status='ready' WHERE slice_id=?",
                             (sid,))
                conn.commit()
                conn.close()
                load()
                detail_lbl.config(text="Select a slice above.", fg=FG_DIM)
                selected_id[0] = None

        def edit_notes():
            sid = selected_id[0]
            if sid is None:
                messagebox.showwarning("None Selected", "Select a slice first.")
                return
            conn = self._db()
            c = conn.cursor()
            c.execute("SELECT slice_name,notes FROM dev_slices WHERE slice_id=?", (sid,))
            row = c.fetchone()
            conn.close()
            new_notes = simpledialog.askstring(
                "Edit Notes", f"Notes for '{row[0]}':",
                initialvalue=row[1] or "", parent=self.root,
            )
            if new_notes is not None:
                conn = self._db()
                conn.execute("UPDATE dev_slices SET notes=? WHERE slice_id=?",
                             (new_notes.strip(), sid))
                conn.commit()
                conn.close()
                load()
                on_select()

        def launch_product():
            sid = selected_id[0]
            if sid is None:
                messagebox.showwarning("None Selected", "Select a slice first.")
                return
            conn = self._db()
            c = conn.cursor()
            c.execute("SELECT product_key FROM dev_slices WHERE slice_id=?", (sid,))
            row = c.fetchone()
            conn.close()
            prod = PRODUCTS.get(row[0], {})
            launcher = prod.get("launcher")
            if not launcher:
                messagebox.showerror("Error", "No launcher configured for this product.")
                return
            existing_pid = self._is_running(launcher)
            if existing_pid:
                if not messagebox.askyesno("Already Running",
                                           f"{prod['label']} is running (PID {existing_pid}).\n"
                                           f"Kill and relaunch?"):
                    return
                subprocess.run(["pkill", "-f", launcher], capture_output=True)
                import time; time.sleep(1)
            env = os.environ.copy()
            env["DISPLAY"] = env.get("DISPLAY", ":0")
            subprocess.Popen(["python3", os.path.join(_DIR, launcher)],
                             cwd=_DIR, env=env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def edit_slice():
            sid = selected_id[0]
            if sid is None:
                messagebox.showwarning("None Selected", "Select a slice first.")
                return
            conn = self._db()
            c = conn.cursor()
            c.execute("SELECT slice_name,slice_file FROM dev_slices WHERE slice_id=?", (sid,))
            row = c.fetchone()
            conn.close()
            sf = row[1]
            if not sf:
                messagebox.showwarning("No File",
                    f"'{row[0]}' has no slice file associated.\n"
                    f"Use 'Create New Slice' to generate one first.")
                return
            filepath = os.path.join(_DIR, sf)
            if not os.path.exists(filepath):
                messagebox.showerror("File Missing",
                    f"{sf} does not exist on disk.\n"
                    f"Use 'Create New Slice' to generate it.")
                return

            env = os.environ.copy()
            env["DISPLAY"] = env.get("DISPLAY", ":0")

            # Open in Geany
            try:
                subprocess.Popen(["geany", filepath], env=env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except FileNotFoundError:
                messagebox.showwarning("Geany", "geany not found on this system.")

            # Open Claude Code in a terminal, pointed at the file
            claude_cmd = f"cd {shlex.quote(_DIR)} && claude {shlex.quote(sf)}"
            bash = ["bash", "-lc", claude_cmd]
            for attempt in [
                ["x-terminal-emulator", "-e", *bash],
                ["gnome-terminal", "--", *bash],
                ["xfce4-terminal", "--command", f"bash -lc {shlex.quote(claude_cmd)}"],
                ["lxterminal",     "--command", f"bash -lc {shlex.quote(claude_cmd)}"],
                ["konsole",        "-e", *bash],
                ["mate-terminal",  "--", *bash],
                ["xterm",          "-e", *bash],
            ]:
                try:
                    subprocess.Popen(attempt, env=env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    break
                except FileNotFoundError:
                    continue

        def delete_slice():
            sid = selected_id[0]
            if sid is None:
                messagebox.showwarning("None Selected", "Select a slice first.")
                return
            conn = self._db()
            c = conn.cursor()
            c.execute("SELECT slice_name FROM dev_slices WHERE slice_id=?", (sid,))
            row = c.fetchone()
            conn.close()
            if messagebox.askyesno("Delete",
                                   f"Remove '{row[0]}' from the development list?\n"
                                   f"(The .py file on disk is NOT deleted.)"):
                conn = self._db()
                conn.execute("DELETE FROM dev_slices WHERE slice_id=?", (sid,))
                conn.commit()
                conn.close()
                load()
                detail_lbl.config(text="Select a slice above.", fg=FG_DIM)
                selected_id[0] = None

        btn_row = tk.Frame(outer, bg=BG)
        btn_row.pack(pady=8)
        self._btn(btn_row, "Mark Ready to Ship", mark_ready,      BTN_GREEN, 18).pack(side="left", padx=3)
        self._btn(btn_row, "Edit Slice",         edit_slice,       BTN_AMBER, 12).pack(side="left", padx=3)
        self._btn(btn_row, "Edit Notes",         edit_notes,       BTN_BLUE,  12).pack(side="left", padx=3)
        self._btn(btn_row, "Launch Product",     launch_product,   BTN_BLUE,  14).pack(side="left", padx=3)
        self._btn(btn_row, "Delete",             delete_slice,     BTN_RED,    8).pack(side="left", padx=3)
        self._btn(btn_row, "Refresh",  load,                       BTN_GRAY,   8).pack(side="left", padx=3)

        bot_row = tk.Frame(outer, bg=BG)
        bot_row.pack(pady=2)
        self._btn(bot_row, "Create New Slice",  self.show_create_slice,     BTN_AMBER, 18).pack(side="left", padx=3)
        self._btn(bot_row, "Future Products",   self.show_future_products,   BTN_BLUE,  16).pack(side="left", padx=3)
        self._btn(bot_row, "Back",              self.show_main_menu,         BTN_GRAY,  10).pack(side="left", padx=3)

    # ── Future Products ───────────────────────────────────────────────────────

    def show_future_products(self):
        self._clear()
        self.root.title("AISS Development — Future Products")
        self.root.geometry("760x520")

        outer = tk.Frame(self.root, bg=BG, padx=16, pady=14)
        outer.pack(fill="both", expand=True)
        self._title(outer, "Future Products")

        cols = {
            "slice_name": ("Slice / Product", 200),
            "product":    ("Product",          180),
            "notes":      ("Description",      310),
            "created":    ("Added",            100),
        }
        tree = self._styled_tree(outer, cols, height=12)
        sb = ttk.Scrollbar(outer, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True, pady=4)

        selected_id: list[int | None] = [None]

        def load():
            for r in tree.get_children():
                tree.delete(r)
            conn = self._db()
            c = conn.cursor()
            c.execute(
                "SELECT slice_id,slice_name,product_key,notes,created_date"
                " FROM dev_slices WHERE status='future' ORDER BY slice_id",
            )
            for row in c.fetchall():
                sid, name, prod_key, notes, created = row
                prod_label = PRODUCTS.get(prod_key, {}).get("label", prod_key)
                tree.insert("", "end", iid=str(sid),
                            values=(name, prod_label, notes or "—", created[:10]))
            conn.close()

        load()

        def on_select(event=None):
            sel = tree.selection()
            selected_id[0] = int(sel[0]) if sel else None

        tree.bind("<<TreeviewSelect>>", on_select)

        def add_future():
            name = simpledialog.askstring(
                "New Future Product", "Slice / Product name:", parent=self.root)
            if not name or not name.strip():
                return
            # Pick product
            prod_win = tk.Toplevel(self.root)
            prod_win.title("Associate with Product")
            prod_win.configure(bg=BG)
            prod_win.resizable(False, False)
            prod_win.transient(self.root)
            prod_win.grab_set()
            tk.Label(prod_win, text="Associate with:", bg=BG, fg=FG,
                     font=F_BOLD, padx=14, pady=8).pack()
            prod_var = tk.StringVar(value=list(PRODUCTS.keys())[0])
            for key, prod in PRODUCTS.items():
                tk.Radiobutton(prod_win, text=prod["label"], variable=prod_var,
                               value=key, bg=BG, fg=FG, selectcolor=BG,
                               activebackground=BG, activeforeground=FG,
                               font=F_NORM).pack(anchor="w", padx=20)
            chosen = [None]
            def pick():
                chosen[0] = prod_var.get()
                prod_win.destroy()
            tk.Button(prod_win, text="OK", command=pick, bg=BTN_GREEN,
                      fg=FG, relief="flat", font=F_BOLD,
                      padx=20, pady=6).pack(pady=10)
            prod_win.wait_window()
            if not chosen[0]:
                return

            notes = simpledialog.askstring(
                "Description", f"Brief description for '{name.strip()}':",
                parent=self.root) or ""

            conn = self._db()
            conn.execute(
                "INSERT INTO dev_slices (slice_name,slice_file,product_key,status,"
                "notes,created_date,created_by) VALUES (?,?,?,?,?,?,?)",
                (name.strip(), None, chosen[0], "future",
                 notes.strip(), datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                 self.session["user_id"]),
            )
            conn.commit()
            conn.close()
            load()

        def edit_notes():
            sid = selected_id[0]
            if sid is None:
                messagebox.showwarning("None Selected", "Select an entry first.")
                return
            conn = self._db()
            c = conn.cursor()
            c.execute("SELECT slice_name,notes FROM dev_slices WHERE slice_id=?", (sid,))
            row = c.fetchone()
            conn.close()
            new_notes = simpledialog.askstring(
                "Edit Description", f"Description for '{row[0]}':",
                initialvalue=row[1] or "", parent=self.root)
            if new_notes is not None:
                conn = self._db()
                conn.execute("UPDATE dev_slices SET notes=? WHERE slice_id=?",
                             (new_notes.strip(), sid))
                conn.commit()
                conn.close()
                load()

        def move_to_development():
            sid = selected_id[0]
            if sid is None:
                messagebox.showwarning("None Selected", "Select an entry first.")
                return
            conn = self._db()
            c = conn.cursor()
            c.execute("SELECT slice_name FROM dev_slices WHERE slice_id=?", (sid,))
            row = c.fetchone()
            conn.close()
            if messagebox.askyesno("Move to Development",
                                   f"Move '{row[0]}' to active Development?"):
                conn = self._db()
                conn.execute("UPDATE dev_slices SET status='development'"
                             " WHERE slice_id=?", (sid,))
                conn.commit()
                conn.close()
                load()
                selected_id[0] = None

        def delete_entry():
            sid = selected_id[0]
            if sid is None:
                messagebox.showwarning("None Selected", "Select an entry first.")
                return
            conn = self._db()
            c = conn.cursor()
            c.execute("SELECT slice_name FROM dev_slices WHERE slice_id=?", (sid,))
            row = c.fetchone()
            conn.close()
            if messagebox.askyesno("Delete", f"Remove '{row[0]}' from future list?"):
                conn = self._db()
                conn.execute("DELETE FROM dev_slices WHERE slice_id=?", (sid,))
                conn.commit()
                conn.close()
                load()
                selected_id[0] = None

        btn_row = tk.Frame(outer, bg=BG)
        btn_row.pack(pady=8)
        self._btn(btn_row, "Add New",          add_future,           BTN_GREEN, 12).pack(side="left", padx=3)
        self._btn(btn_row, "Edit Description", edit_notes,            BTN_BLUE,  16).pack(side="left", padx=3)
        self._btn(btn_row, "Move to Dev",      move_to_development,   BTN_AMBER, 12).pack(side="left", padx=3)
        self._btn(btn_row, "Delete",           delete_entry,          BTN_RED,    8).pack(side="left", padx=3)
        self._btn(btn_row, "Back",             self.show_development,  BTN_GRAY,  10).pack(side="left", padx=3)

    # ── Create New Slice ──────────────────────────────────────────────────────

    def show_create_slice(self):
        self._clear()
        self.root.title("AISS Development — Create New Slice")
        self.root.geometry("640x500")

        outer = tk.Frame(self.root, bg=BG, padx=28, pady=18)
        outer.pack(fill="both", expand=True)
        self._title(outer, "Create New Slice")

        form = tk.Frame(outer, bg=BG)
        form.pack(fill="x")

        def lbl(text, row):
            tk.Label(form, text=text, bg=BG, fg=FG, font=F_BOLD,
                     anchor="e", width=18).grid(row=row, column=0, pady=7, sticky="e")

        lbl("Slice Name:", 0)
        name_var = tk.StringVar()
        name_ent = tk.Entry(form, textvariable=name_var, font=F_NORM, width=24)
        name_ent.grid(row=0, column=1, pady=7, padx=10, sticky="w")
        tk.Label(form, text="e.g.  dental   plumbing   hvac",
                 bg=BG, fg=FG_DIM, font=F_SMALL).grid(row=0, column=2, padx=4)

        lbl("Associate With:", 1)
        prod_var = tk.StringVar(value=list(PRODUCTS.keys())[0])
        prod_cb  = ttk.Combobox(form, textvariable=prod_var, state="readonly",
                                width=34, font=F_NORM)
        prod_cb["values"] = [f"{k}  —  {v['label']}" for k, v in PRODUCTS.items()]
        prod_cb.current(0)
        prod_cb.grid(row=1, column=1, pady=7, padx=10, sticky="w")

        lbl("Notes:", 2)
        notes_var = tk.StringVar()
        tk.Entry(form, textvariable=notes_var, font=F_NORM, width=34).grid(
            row=2, column=1, pady=7, padx=10, sticky="w")

        preview_frame = tk.LabelFrame(outer, text="Generated file preview",
                                      bg=BG, fg=FG_DIM, font=F_SMALL)
        preview_frame.pack(fill="both", expand=True, pady=6)
        preview_txt = tk.Text(preview_frame, bg="#0a1020", fg="#a8d8a8",
                              font=F_MONO, height=10, wrap="none",
                              state="disabled", relief="flat")
        preview_txt.pack(fill="both", expand=True, padx=4, pady=4)

        msg_var = tk.StringVar()
        tk.Label(outer, textvariable=msg_var, bg=BG, fg=FG_OK,
                 font=F_SMALL).pack(pady=3)

        def _class(raw): return "".join(w.title() for w in raw.replace("-","_").split("_")) + "Slice"
        def _screen(raw): return "show_" + raw.lower().replace("-","_") + "_screen"

        def update_preview(*_):
            raw = name_var.get().strip().lower().replace(" ","_")
            if not raw:
                preview_txt.config(state="normal"); preview_txt.delete("1.0","end")
                preview_txt.config(state="disabled"); return
            prod_key = prod_var.get().split("  —  ")[0].strip()
            prod_label = PRODUCTS.get(prod_key, {}).get("label", "")
            cls = _class(raw); scr = _screen(raw)
            code = textwrap.dedent(f'''\
                """
                slice_{raw}.py — {cls} for {prod_label}.
                Mixin class: include before base in assembled app.
                """
                import tkinter as tk
                from tkinter import messagebox


                class {cls}:
                    """{prod_label} slice: {raw} features."""

                    def {scr}(self):
                        if not self._prepare_screen(require_login=True):
                            return
                        self.current_screen_id = "{raw.upper()}_SCREEN"
                        # TODO: build {raw} UI here
                        messagebox.showinfo("{cls}", "{cls} loaded.")
                        self.show_main_menu()
            ''')
            preview_txt.config(state="normal")
            preview_txt.delete("1.0","end")
            preview_txt.insert("1.0", code)
            preview_txt.config(state="disabled")

        name_var.trace_add("write", update_preview)
        prod_var.trace_add("write", update_preview)

        def create_slice():
            raw = name_var.get().strip().lower().replace(" ","_").replace("-","_")
            if not raw:
                messagebox.showwarning("Name Required", "Enter a slice name.")
                return
            filename = f"slice_{raw}.py"
            filepath = os.path.join(_DIR, filename)
            if os.path.exists(filepath):
                if not messagebox.askyesno("Overwrite?",
                                           f"{filename} already exists. Overwrite?"):
                    return
            prod_key = prod_var.get().split("  —  ")[0].strip()
            prod_label = PRODUCTS.get(prod_key, {}).get("label", "")
            cls = _class(raw); scr = _screen(raw)
            notes = notes_var.get().strip()
            code = textwrap.dedent(f'''\
                """
                slice_{raw}.py — {cls} for {prod_label}.
                Mixin class: include before base in assembled app.
                """
                import tkinter as tk
                from tkinter import messagebox


                class {cls}:
                    """{prod_label} slice: {raw} features."""

                    def {scr}(self):
                        if not self._prepare_screen(require_login=True):
                            return
                        self.current_screen_id = "{raw.upper()}_SCREEN"
                        # TODO: build {raw} UI here
                        messagebox.showinfo("{cls}", "{cls} loaded.")
                        self.show_main_menu()
            ''')
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(code)

            conn = self._db()
            conn.execute(
                "INSERT INTO dev_slices (slice_name,slice_file,product_key,status,"
                "notes,created_date,created_by) VALUES (?,?,?,?,?,?,?)",
                (_class(raw), filename, prod_key, "development",
                 notes, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                 self.session["user_id"]),
            )
            conn.commit()
            conn.close()
            msg_var.set(f"Created: {filename}  —  registered in Development.")
            name_var.set(""); notes_var.set("")

        btn_row = tk.Frame(outer, bg=BG)
        btn_row.pack(pady=6)
        self._btn(btn_row, "Create Slice", create_slice,          BTN_GREEN, 14).pack(side="left", padx=5)
        self._btn(btn_row, "Back",         self.show_development,  BTN_GRAY,  10).pack(side="left", padx=5)
        name_ent.focus_set()

    # ── Shipping ──────────────────────────────────────────────────────────────

    def show_shipping(self):
        self._clear()
        self.root.title("AISS Development — Shipping")
        self.root.geometry("820x620")

        outer = tk.Frame(self.root, bg=BG, padx=16, pady=14)
        outer.pack(fill="both", expand=True)
        self._title(outer, "Shipping")

        # Ready slices list
        qf = tk.LabelFrame(outer, text="Ready to Ship", bg=BG, fg=FG, font=F_BOLD)
        qf.pack(fill="x", pady=4)

        cols = {
            "slice_name": ("Slice / Product", 210),
            "product":    ("Product",          200),
            "notes":      ("Notes",            240),
            "last_ship":  ("Last Shipped",     130),
        }
        q_tree = self._styled_tree(qf, cols, height=6)
        q_tree.pack(fill="x", padx=6, pady=6)

        # SD parameters
        pf_outer = tk.LabelFrame(outer, text="SD Parameters", bg=BG, fg=FG, font=F_BOLD)
        pf_outer.pack(fill="x", pady=4)
        pf = tk.Frame(pf_outer, bg=BG, padx=10, pady=8)
        pf.pack(fill="x")

        def lbl(text, row):
            tk.Label(pf, text=text, bg=BG, fg=FG, font=F_BOLD,
                     anchor="e", width=20).grid(row=row, column=0, pady=5, sticky="e")

        lbl("Variant:", 0)
        variant_var = tk.StringVar()
        variant_cb  = ttk.Combobox(pf, textvariable=variant_var,
                                   state="readonly", width=38, font=F_NORM)
        variant_cb.grid(row=0, column=1, pady=5, padx=8, sticky="w")

        lbl("Target Pi Username:", 1)
        user_var = tk.StringVar(value=str(os.getenv("USER") or "user"))
        tk.Entry(pf, textvariable=user_var, font=F_NORM, width=22).grid(
            row=1, column=1, pady=5, padx=8, sticky="w")

        lbl("SD Card Size (GB):", 2)
        size_var = tk.StringVar(value="128")
        tk.Entry(pf, textvariable=size_var, font=F_NORM, width=10).grid(
            row=2, column=1, pady=5, padx=8, sticky="w")

        lbl("Clerk Notes:", 3)
        clerk_notes = tk.Text(pf, font=F_NORM, width=36, height=2, wrap="word")
        clerk_notes.grid(row=3, column=1, pady=5, padx=8, sticky="w")

        migrate_var = tk.BooleanVar(value=False)
        tk.Checkbutton(pf, text="Migrate data tables from this Pi into SD image",
                       variable=migrate_var, bg=BG, fg=FG, selectcolor=BG,
                       font=F_NORM, activebackground=BG,
                       activeforeground=FG).grid(row=4, column=1, pady=4,
                                                 padx=8, sticky="w")

        selected_q: dict = {}

        def load_ready():
            for r in q_tree.get_children():
                q_tree.delete(r)
            selected_q.clear()
            variant_cb["values"] = []
            variant_var.set("")
            conn = self._db()
            c = conn.cursor()
            c.execute(
                "SELECT slice_id,slice_name,product_key,notes,last_shipped"
                " FROM dev_slices WHERE status='ready' ORDER BY slice_id",
            )
            for row in c.fetchall():
                sid, name, prod_key, notes, last_ship = row
                prod_label = PRODUCTS.get(prod_key, {}).get("label", prod_key)
                q_tree.insert("", "end", iid=str(sid),
                              values=(name, prod_label,
                                      (notes or "")[:50], last_ship or "never"))
            conn.close()

        load_ready()

        def on_q_select(event=None):
            sel = q_tree.selection()
            if not sel:
                selected_q.clear(); variant_cb["values"] = []; variant_var.set("")
                return
            sid = int(sel[0])
            conn = self._db()
            c = conn.cursor()
            c.execute("SELECT slice_id,slice_name,product_key FROM dev_slices"
                      " WHERE slice_id=?", (sid,))
            row = c.fetchone()
            conn.close()
            if not row:
                return
            selected_q.update({"slice_id": row[0], "slice_name": row[1],
                                "product_key": row[2]})
            variant_keys = PRODUCTS.get(row[2], {}).get("shipping_variants", [])
            labels = [SHIPPING_VARIANTS[k]["label"] for k in variant_keys
                      if k in SHIPPING_VARIANTS]
            variant_cb["values"] = labels
            if labels:
                variant_cb.current(0)

        q_tree.bind("<<TreeviewSelect>>", on_q_select)

        def create_sd():
            if not selected_q:
                messagebox.showwarning("None Selected", "Select a slice to ship.")
                return
            v_label = variant_var.get().strip()
            if not v_label:
                messagebox.showwarning("No Variant", "Select a variant.")
                return
            v_key = next((k for k, v in SHIPPING_VARIANTS.items()
                          if v["label"] == v_label), None)
            if not v_key:
                messagebox.showerror("Error", "Unknown variant.")
                return
            target_user = user_var.get().strip()
            if not target_user:
                messagebox.showwarning("Username", "Target Pi username is required.")
                return
            sd_size = size_var.get().strip()
            if not sd_size.isdigit() or int(sd_size) <= 0:
                messagebox.showwarning("SD Size", "Enter a valid size in GB.")
                return
            vinfo = SHIPPING_VARIANTS[v_key]
            entry_path = os.path.join(_DIR, vinfo["app_entry"])
            if not os.path.exists(entry_path):
                messagebox.showerror("File Missing",
                                     f"App entry not found:\n{entry_path}")
                return
            if not messagebox.askyesno("Confirm",
                f"Create SD card:\n\n"
                f"  Slice   : {selected_q['slice_name']}\n"
                f"  Variant : {vinfo['label']}\n"
                f"  User    : {target_user}\n"
                f"  Size    : {sd_size} GB\n\nProceed?"):
                return

            serial = self._next_serial(v_key)
            log_dir = os.path.join(_DIR, "ship_records")
            os.makedirs(log_dir, exist_ok=True)
            log_file = os.path.join(log_dir,
                                    f"sd_{serial}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
            migrate_host = "local" if migrate_var.get() else ""

            launched = self._launch_sd_script(
                sd_size=sd_size, target_user=target_user,
                vinfo=vinfo, migrate_host=migrate_host,
                log_file=log_file, serial=serial,
            )
            if launched:
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                conn = self._db()
                conn.execute(
                    "INSERT INTO shipping_log"
                    " (slice_id,serial_number,created_date,variant_key,app_entry,"
                    "  target_user,sd_size_gb,market_edition,created_by,log_file,notes)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (selected_q["slice_id"], serial, now, v_key,
                     vinfo["app_entry"], target_user, sd_size,
                     vinfo["edition"], self.session["user_id"],
                     log_file, clerk_notes.get("1.0", "end").strip()),
                )
                conn.execute("UPDATE dev_slices SET last_shipped=? WHERE slice_id=?",
                             (now[:10], selected_q["slice_id"]))
                conn.commit()
                conn.close()
                messagebox.showinfo("Launched",
                    f"SD script running in terminal.\n\n"
                    f"Serial  : {serial}\n"
                    f"Variant : {vinfo['label']}\n"
                    f"Log     : {log_file}")
                load_ready()

        def mark_back_to_dev():
            if not selected_q:
                messagebox.showwarning("None Selected", "Select a slice first.")
                return
            if messagebox.askyesno("Move to Development",
                                   f"Move '{selected_q['slice_name']}' back to Development?"):
                conn = self._db()
                conn.execute("UPDATE dev_slices SET status='development'"
                             " WHERE slice_id=?", (selected_q["slice_id"],))
                conn.commit()
                conn.close()
                load_ready()

        btn_row = tk.Frame(outer, bg=BG)
        btn_row.pack(pady=8)
        self._btn(btn_row, "Create SD Card",      create_sd,         BTN_GREEN, 16).pack(side="left", padx=3)
        self._btn(btn_row, "Move Back to Dev",    mark_back_to_dev,  BTN_AMBER, 16).pack(side="left", padx=3)
        self._btn(btn_row, "Refresh",             load_ready,        BTN_BLUE,  10).pack(side="left", padx=3)
        self._btn(btn_row, "Shipping Log",        self.show_shipping_log, BTN_BLUE, 12).pack(side="left", padx=3)
        self._btn(btn_row, "Back",                self.show_main_menu, BTN_GRAY, 10).pack(side="left", padx=3)

    # ── Shipping log ──────────────────────────────────────────────────────────

    def show_shipping_log(self):
        self._clear()
        self.root.title("AISS Development — Shipping Log")
        self.root.geometry("900x520")

        outer = tk.Frame(self.root, bg=BG, padx=14, pady=14)
        outer.pack(fill="both", expand=True)
        self._title(outer, "Shipping Log")

        cols = {
            "serial":   ("Serial Number", 185),
            "date":     ("Date",          130),
            "slice":    ("Slice",         160),
            "variant":  ("Variant",       110),
            "user":     ("Pi User",        90),
            "gb":       ("GB",             45),
            "clerk":    ("Clerk",          90),
        }
        frame = tk.Frame(outer, bg=BG)
        frame.pack(fill="both", expand=True)
        tree = self._styled_tree(frame, cols, height=14)
        sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)

        conn = self._db()
        c = conn.cursor()
        c.execute("""
            SELECT l.serial_number, l.created_date, d.slice_name,
                   l.variant_key, l.target_user, l.sd_size_gb, l.created_by
              FROM shipping_log l
              LEFT JOIN dev_slices d ON l.slice_id = d.slice_id
             ORDER BY l.log_id DESC
        """)
        for row in c.fetchall():
            tree.insert("", "end", values=row)
        conn.close()

        self._btn(outer, "Back", self.show_shipping, BTN_GRAY, 14).pack(pady=10)

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _is_running(launcher: str) -> int | None:
        try:
            r = subprocess.run(["pgrep", "-f", launcher],
                               capture_output=True, text=True)
            pids = r.stdout.strip().split()
            return int(pids[0]) if pids else None
        except Exception:
            return None

    def _next_serial(self, variant_key: str) -> str:
        code     = SHIPPING_VARIANTS[variant_key]["code"]
        date_str = datetime.now().strftime("%Y%m%d")
        today    = datetime.now().strftime("%Y-%m-%d")
        conn = self._db()
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM shipping_log"
                  " WHERE created_date LIKE ? AND variant_key=?",
                  (f"{today}%", variant_key))
        seq = (c.fetchone()[0] or 0) + 1
        conn.close()
        return f"AISS-{code}-{date_str}-{seq:04d}"

    def _launch_sd_script(self, *, sd_size, target_user, vinfo,
                          migrate_host, log_file, serial) -> bool:
        script = os.path.join(_DIR, "create_shippable_pa_sd.sh")
        if not os.path.exists(script):
            messagebox.showerror("Script Missing",
                                 f"SD creator script not found:\n{script}")
            return False
        qd  = shlex.quote(_DIR)
        cmd = (
            f"cd {qd} && sudo"
            f" APP_USER={shlex.quote(target_user)}"
            f" ZERO_APP_SRC_ROOT={shlex.quote(_DIR)}"
            f" EXPECTED_CARD_GB={shlex.quote(sd_size)}"
            f" ZERO_APP_ENTRY={shlex.quote(vinfo['app_entry'])}"
            f" ZERO_APP_DB_NAME={shlex.quote(vinfo['app_db'])}"
            f" ZERO_APP_DISPLAY_NAME={shlex.quote(vinfo['display_name'])}"
            f" AISS_SERIAL_NUMBER={shlex.quote(serial)}"
            f" ./create_shippable_pa_sd.sh"
            f" --profile {shlex.quote(vinfo['profile'])}"
            f" --edition {shlex.quote(vinfo['edition'])}"
        )
        if migrate_host:
            mu   = str(os.getenv("USER") or "janusgj").strip() or "janusgj"
            cmd += (f" --migrate-from {shlex.quote(migrate_host)}"
                    f" --migrate-user {shlex.quote(mu)}")
        if log_file:
            cmd += f" 2>&1 | tee -a {shlex.quote(log_file)}"

        bash = ["bash", "-lc", cmd]
        for attempt in [
            ["x-terminal-emulator", "-e", *bash],
            ["gnome-terminal", "--", *bash],
            ["xfce4-terminal", "--command", f"bash -lc {shlex.quote(cmd)}"],
            ["lxterminal",     "--command", f"bash -lc {shlex.quote(cmd)}"],
            ["konsole",        "-e", *bash],
            ["mate-terminal",  "--", *bash],
            ["xterm",          "-e", *bash],
        ]:
            try:
                subprocess.Popen(attempt)
                return True
            except FileNotFoundError:
                continue
        messagebox.showerror("No Terminal",
                             "No terminal emulator found to launch the SD script.")
        return False


if __name__ == "__main__":
    root = tk.Tk()
    AISSDevelopment(root)
    root.mainloop()
