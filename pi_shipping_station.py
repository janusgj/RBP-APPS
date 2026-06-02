"""
AISS Shipping Station
Standalone app for releasing builds to a shipping queue and creating
variant-specific SD cards. Runs on the dev/production machine only —
never shipped on any product SD card.

Roles:
  developer — release builds to queue, manage queue, manage staff
  clerk     — create SD cards from queue, view shipping log

To switch to a network DB: update db_path in shipping_station_config.json
to point to a network share path. No code changes required.
"""

import json
import os
import shlex
import sqlite3
import subprocess
from datetime import datetime
import tkinter as tk
from tkinter import messagebox, ttk

# ── Variant map ───────────────────────────────────────────────────────────────
# profile: must match a profile name supported by create_shippable_pa_sd.sh
VARIANTS = {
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
    "legal": {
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
FG_ERR    = "#e74c3c"
FG_OK     = "#2ecc71"
BTN_BLUE  = "#1f5f8b"
BTN_GREEN = "#1a5f2a"
BTN_GRAY  = "#7f8c8d"
BTN_RED   = "#7b241c"
F_NORM    = ("Helvetica", 10)
F_BOLD    = ("Helvetica", 10, "bold")
F_TITLE   = ("Helvetica", 14, "bold")
F_SMALL   = ("Helvetica", 9)

_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(_DIR, "shipping_station_config.json")


class ShippingStation:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("AISS Shipping Station")
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        self.session: dict | None = None
        self._db_path = self._load_db_path()
        self._init_db()
        self._seed_staff()
        self.show_login()

    # ── DB ────────────────────────────────────────────────────────────────────

    def _load_db_path(self) -> str:
        default = os.path.join(_DIR, "shipping_station.db")
        try:
            if os.path.exists(CONFIG_FILE):
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    return json.load(f).get("db_path", default)
        except Exception:
            pass
        return default

    def _db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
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

            CREATE TABLE IF NOT EXISTS shipping_queue (
                queue_id          INTEGER PRIMARY KEY AUTOINCREMENT,
                version           TEXT NOT NULL,
                queued_date       TEXT NOT NULL,
                queued_by         TEXT NOT NULL,
                notes             TEXT,
                approved_variants TEXT NOT NULL,
                status            TEXT DEFAULT 'pending'
                    CHECK(status IN ('pending','in_progress','completed','cancelled'))
            );

            CREATE TABLE IF NOT EXISTS shipping_log (
                log_id         INTEGER PRIMARY KEY AUTOINCREMENT,
                queue_id       INTEGER REFERENCES shipping_queue(queue_id),
                serial_number  TEXT NOT NULL,
                created_date   TEXT NOT NULL,
                variant        TEXT NOT NULL,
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
        conn.close()

    def _seed_staff(self):
        conn = self._db()
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM staff")
        if c.fetchone()[0] == 0:
            c.execute(
                "INSERT INTO staff (name, user_id, pin, role) VALUES (?,?,?,?)",
                ("Gerald Jansen", "janusgj", "012640", "developer"),
            )
            conn.commit()
        conn.close()

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _clear(self):
        self.root.unbind("<Return>")
        for w in self.root.winfo_children():
            w.destroy()

    def _btn(self, parent, text: str, cmd, color=BTN_BLUE, width=26) -> tk.Button:
        return tk.Button(
            parent, text=text, command=cmd,
            bg=color, fg=FG, relief="flat", font=F_BOLD,
            padx=12, pady=6, width=width, cursor="hand2",
            activebackground=color, activeforeground=FG,
        )

    def _title(self, parent, text: str):
        tk.Label(parent, text=text, bg=BG, fg=FG, font=F_TITLE).pack(pady=(0, 14))

    def _lbl(self, parent, text: str, **kw):
        return tk.Label(parent, text=text, bg=BG, fg=FG, font=F_BOLD, **kw)

    # ── Login ─────────────────────────────────────────────────────────────────

    def show_login(self):
        self._clear()
        self.session = None
        self.root.title("AISS Shipping Station — Login")
        self.root.geometry("420x300")

        outer = tk.Frame(self.root, bg=BG, padx=40, pady=30)
        outer.pack(fill="both", expand=True)

        self._title(outer, "AISS Shipping Station")

        form = tk.Frame(outer, bg=BG)
        form.pack()

        self._lbl(form, "User ID:", anchor="e", width=12).grid(row=0, column=0, pady=6, sticky="e")
        uid_var = tk.StringVar()
        uid_ent = tk.Entry(form, textvariable=uid_var, font=F_NORM, width=20)
        uid_ent.grid(row=0, column=1, pady=6, padx=8)

        self._lbl(form, "PIN:", anchor="e", width=12).grid(row=1, column=0, pady=6, sticky="e")
        pin_var = tk.StringVar()
        tk.Entry(form, textvariable=pin_var, show="*", font=F_NORM, width=20).grid(row=1, column=1, pady=6, padx=8)

        msg_var = tk.StringVar()
        tk.Label(outer, textvariable=msg_var, bg=BG, fg=FG_ERR, font=F_SMALL).pack(pady=4)

        def attempt(event=None):
            uid = uid_var.get().strip()
            pin = pin_var.get().strip()
            conn = self._db()
            c = conn.cursor()
            c.execute(
                "SELECT staff_id, name, user_id, role FROM staff WHERE user_id=? AND pin=? AND active=1",
                (uid, pin),
            )
            row = c.fetchone()
            conn.close()
            if row:
                self.session = {"staff_id": row[0], "name": row[1], "user_id": row[2], "role": row[3]}
                self.show_main_menu()
            else:
                msg_var.set("Invalid User ID or PIN.")

        self.root.bind("<Return>", attempt)
        self._btn(outer, "Login", attempt, BTN_GREEN, width=16).pack(pady=8)
        uid_ent.focus_set()

    # ── Main menu ─────────────────────────────────────────────────────────────

    def show_main_menu(self):
        self._clear()
        role = self.session["role"]
        self.root.title(f"AISS Shipping Station — {self.session['name']}")
        self.root.geometry("480x420")

        outer = tk.Frame(self.root, bg=BG, padx=50, pady=30)
        outer.pack(fill="both", expand=True)

        self._title(outer, "AISS Shipping Station")
        tk.Label(outer, text=f"{self.session['name']}  ·  {role.title()}",
                 bg=BG, fg=FG_DIM, font=F_SMALL).pack(pady=(0, 20))

        if role == "developer":
            self._btn(outer, "Release Build to Queue", self.show_release_build, BTN_GREEN).pack(fill="x", pady=4)
            self._btn(outer, "Manage Queue",           self.show_queue_manager,  BTN_BLUE).pack(fill="x", pady=4)
            self._btn(outer, "Staff Management",       self.show_staff_mgmt,     BTN_BLUE).pack(fill="x", pady=4)

        if role == "clerk":
            self._btn(outer, "Create SD from Queue", self.show_create_sd, BTN_GREEN).pack(fill="x", pady=4)

        self._btn(outer, "Shipping Log", self.show_shipping_log, BTN_BLUE).pack(fill="x", pady=4)
        self._btn(outer, "Logout",       self.show_login,        BTN_GRAY).pack(fill="x", pady=(20, 0))

    # ── Release build (developer) ─────────────────────────────────────────────

    def show_release_build(self):
        self._clear()
        self.root.title("AISS Shipping Station — Release Build")
        self.root.geometry("540x480")

        outer = tk.Frame(self.root, bg=BG, padx=30, pady=20)
        outer.pack(fill="both", expand=True)
        self._title(outer, "Release Build to Queue")

        form = tk.Frame(outer, bg=BG)
        form.pack(fill="x")

        self._lbl(form, "Version:", anchor="e", width=18).grid(row=0, column=0, pady=6, sticky="e")
        ver_var = tk.StringVar()
        tk.Entry(form, textvariable=ver_var, font=F_NORM, width=22).grid(row=0, column=1, pady=6, padx=8, sticky="w")

        self._lbl(form, "Release Notes:", anchor="ne", width=18).grid(row=1, column=0, pady=6, sticky="ne")
        notes_box = tk.Text(form, font=F_NORM, width=32, height=4, wrap="word")
        notes_box.grid(row=1, column=1, pady=6, padx=8, sticky="w")

        self._lbl(form, "Approved Variants:", anchor="ne", width=18).grid(row=2, column=0, pady=6, sticky="ne")
        vframe = tk.Frame(form, bg=BG)
        vframe.grid(row=2, column=1, pady=6, padx=8, sticky="w")
        variant_vars: dict[str, tk.BooleanVar] = {}
        for key, info in VARIANTS.items():
            v = tk.BooleanVar(value=True)
            variant_vars[key] = v
            tk.Checkbutton(vframe, text=info["label"], variable=v,
                           bg=BG, fg=FG, selectcolor=BG, font=F_NORM,
                           activebackground=BG, activeforeground=FG).pack(anchor="w")

        msg_var = tk.StringVar()
        tk.Label(outer, textvariable=msg_var, bg=BG, fg=FG_OK, font=F_SMALL).pack(pady=4)

        def submit():
            version = ver_var.get().strip()
            if not version:
                messagebox.showwarning("Version Required", "Enter a version number.")
                return
            approved = [k for k, v in variant_vars.items() if v.get()]
            if not approved:
                messagebox.showwarning("Variants Required", "Approve at least one variant.")
                return
            notes = notes_box.get("1.0", "end").strip()
            conn = self._db()
            conn.execute(
                "INSERT INTO shipping_queue (version, queued_date, queued_by, notes, approved_variants, status)"
                " VALUES (?,?,?,?,?,?)",
                (version, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                 self.session["user_id"], notes, json.dumps(approved), "pending"),
            )
            conn.commit()
            conn.close()
            msg_var.set(f"v{version} released to queue.")
            ver_var.set("")
            notes_box.delete("1.0", "end")

        row = tk.Frame(outer, bg=BG)
        row.pack(pady=10)
        self._btn(row, "Release to Queue", submit,            BTN_GREEN, 20).pack(side="left", padx=6)
        self._btn(row, "Back",             self.show_main_menu, BTN_GRAY, 10).pack(side="left", padx=6)

    # ── Queue manager (developer) ─────────────────────────────────────────────

    def show_queue_manager(self):
        self._clear()
        self.root.title("AISS Shipping Station — Queue")
        self.root.geometry("720x500")

        outer = tk.Frame(self.root, bg=BG, padx=16, pady=16)
        outer.pack(fill="both", expand=True)
        self._title(outer, "Shipping Queue")

        cols = ("queue_id", "version", "queued_date", "queued_by", "status", "variants")
        widths = dict(queue_id=40, version=70, queued_date=135, queued_by=90, status=90, variants=220)
        heads  = dict(queue_id="ID", version="Ver", queued_date="Queued", queued_by="By", status="Status", variants="Variants")

        tree = ttk.Treeview(outer, columns=cols, show="headings", height=12, selectmode="browse")
        for col in cols:
            tree.heading(col, text=heads[col])
            tree.column(col, width=widths[col], anchor="w")
        tree.pack(fill="both", expand=True, pady=4)

        def load():
            for r in tree.get_children():
                tree.delete(r)
            conn = self._db()
            c = conn.cursor()
            c.execute("SELECT queue_id, version, queued_date, queued_by, status, approved_variants"
                      " FROM shipping_queue ORDER BY queue_id DESC")
            for row in c.fetchall():
                qid, ver, dt, by, status, av = row
                try:
                    labels = ", ".join(VARIANTS[k]["label"].replace("PI ", "") for k in json.loads(av) if k in VARIANTS)
                except Exception:
                    labels = av
                tree.insert("", "end", values=(qid, ver, dt, by, status, labels))
            conn.close()

        load()

        def cancel_sel():
            sel = tree.selection()
            if not sel:
                return
            qid = tree.item(sel[0])["values"][0]
            if messagebox.askyesno("Cancel", f"Cancel queue entry #{qid}?"):
                conn = self._db()
                conn.execute("UPDATE shipping_queue SET status='cancelled' WHERE queue_id=?", (qid,))
                conn.commit()
                conn.close()
                load()

        def mark_complete():
            sel = tree.selection()
            if not sel:
                return
            qid = tree.item(sel[0])["values"][0]
            if messagebox.askyesno("Complete", f"Mark queue entry #{qid} as completed?"):
                conn = self._db()
                conn.execute("UPDATE shipping_queue SET status='completed' WHERE queue_id=?", (qid,))
                conn.commit()
                conn.close()
                load()

        row = tk.Frame(outer, bg=BG)
        row.pack(pady=8)
        self._btn(row, "Mark Completed", mark_complete,      BTN_GREEN, 16).pack(side="left", padx=4)
        self._btn(row, "Cancel Entry",   cancel_sel,         BTN_RED,   14).pack(side="left", padx=4)
        self._btn(row, "Refresh",        load,               BTN_BLUE,  10).pack(side="left", padx=4)
        self._btn(row, "Back",           self.show_main_menu, BTN_GRAY,  10).pack(side="left", padx=4)

    # ── Create SD (clerk) ─────────────────────────────────────────────────────

    def show_create_sd(self):
        self._clear()
        self.root.title("AISS Shipping Station — Create SD")
        self.root.geometry("680x620")

        outer = tk.Frame(self.root, bg=BG, padx=16, pady=14)
        outer.pack(fill="both", expand=True)
        self._title(outer, "Create SD from Queue")

        # ── Queue table ──────────────────────────────────────────────────────
        qf = tk.LabelFrame(outer, text="Pending Builds", bg=BG, fg=FG, font=F_BOLD)
        qf.pack(fill="x", pady=4)

        q_cols = ("queue_id", "version", "queued_date", "queued_by", "variants")
        q_widths = dict(queue_id=40, version=70, queued_date=135, queued_by=90, variants=250)
        q_heads  = dict(queue_id="ID", version="Ver", queued_date="Queued", queued_by="By", variants="Approved Variants")

        q_tree = ttk.Treeview(qf, columns=q_cols, show="headings", height=5, selectmode="browse")
        for col in q_cols:
            q_tree.heading(col, text=q_heads[col])
            q_tree.column(col, width=q_widths[col], anchor="w")
        q_tree.pack(fill="x", padx=6, pady=6)

        # ── SD parameters ────────────────────────────────────────────────────
        pf_outer = tk.LabelFrame(outer, text="SD Parameters", bg=BG, fg=FG, font=F_BOLD)
        pf_outer.pack(fill="x", pady=4)
        pf = tk.Frame(pf_outer, bg=BG, padx=10, pady=8)
        pf.pack(fill="x")

        self._lbl(pf, "Variant:", anchor="e", width=18).grid(row=0, column=0, pady=5, sticky="e")
        variant_var = tk.StringVar()
        variant_cb  = ttk.Combobox(pf, textvariable=variant_var, state="readonly", width=32, font=F_NORM)
        variant_cb.grid(row=0, column=1, pady=5, padx=8, sticky="w")

        self._lbl(pf, "Target Pi Username:", anchor="e", width=18).grid(row=1, column=0, pady=5, sticky="e")
        user_var = tk.StringVar(value=str(os.getenv("USER") or "user"))
        tk.Entry(pf, textvariable=user_var, font=F_NORM, width=22).grid(row=1, column=1, pady=5, padx=8, sticky="w")

        self._lbl(pf, "SD Card Size (GB):", anchor="e", width=18).grid(row=2, column=0, pady=5, sticky="e")
        size_var = tk.StringVar(value="128")
        tk.Entry(pf, textvariable=size_var, font=F_NORM, width=10).grid(row=2, column=1, pady=5, padx=8, sticky="w")

        self._lbl(pf, "Clerk Notes:", anchor="ne", width=18).grid(row=3, column=0, pady=5, sticky="ne")
        clerk_notes = tk.Text(pf, font=F_NORM, width=32, height=2, wrap="word")
        clerk_notes.grid(row=3, column=1, pady=5, padx=8, sticky="w")

        migrate_var = tk.BooleanVar(value=False)
        tk.Checkbutton(pf, text="Migrate data tables from this Pi into SD image",
                       variable=migrate_var, bg=BG, fg=FG, selectcolor=BG, font=F_NORM,
                       activebackground=BG, activeforeground=FG).grid(
                           row=4, column=1, pady=4, padx=8, sticky="w")

        selected_q: dict = {}  # holds the chosen queue row

        def on_q_select(event=None):
            sel = q_tree.selection()
            if not sel:
                variant_cb["values"] = []
                variant_var.set("")
                selected_q.clear()
                return
            qid = q_tree.item(sel[0])["values"][0]
            conn = self._db()
            c = conn.cursor()
            c.execute("SELECT queue_id, version, approved_variants FROM shipping_queue WHERE queue_id=?", (qid,))
            row = c.fetchone()
            conn.close()
            if not row:
                return
            approved = json.loads(row[2])
            selected_q.update({"queue_id": row[0], "version": row[1], "approved": approved})
            labels = [VARIANTS[k]["label"] for k in approved if k in VARIANTS]
            variant_cb["values"] = labels
            if labels:
                variant_cb.current(0)

        q_tree.bind("<<TreeviewSelect>>", on_q_select)

        def load_queue():
            for r in q_tree.get_children():
                q_tree.delete(r)
            selected_q.clear()
            variant_cb["values"] = []
            variant_var.set("")
            conn = self._db()
            c = conn.cursor()
            c.execute(
                "SELECT queue_id, version, queued_date, queued_by, approved_variants"
                " FROM shipping_queue WHERE status='pending' ORDER BY queue_id DESC"
            )
            for row in c.fetchall():
                qid, ver, dt, by, av = row
                try:
                    labels = ", ".join(VARIANTS[k]["label"].replace("PI ", "") for k in json.loads(av) if k in VARIANTS)
                except Exception:
                    labels = av
                q_tree.insert("", "end", values=(qid, ver, dt, by, labels))
            conn.close()

        load_queue()

        def create_sd():
            if not selected_q:
                messagebox.showwarning("No Build", "Select a build from the queue first.")
                return

            v_label = variant_var.get().strip()
            if not v_label:
                messagebox.showwarning("No Variant", "Select a variant.")
                return

            v_key = next((k for k, v in VARIANTS.items() if v["label"] == v_label), None)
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

            vinfo = VARIANTS[v_key]

            # Preflight: confirm app entry file exists on this machine
            entry_path = os.path.join(_DIR, vinfo["app_entry"])
            if not os.path.exists(entry_path):
                messagebox.showerror(
                    "File Missing",
                    f"App entry file not found on this machine:\n{entry_path}\n\n"
                    f"Rename the source file before creating this SD.",
                )
                return

            if not messagebox.askyesno(
                "Confirm",
                f"Create SD card:\n\n"
                f"  Build version : v{selected_q['version']}\n"
                f"  Variant       : {vinfo['label']}\n"
                f"  Target user   : {target_user}\n"
                f"  SD size       : {sd_size} GB\n\n"
                f"Proceed?",
            ):
                return

            serial = self._next_serial(v_key)
            log_dir = os.path.join(_DIR, "ship_records")
            os.makedirs(log_dir, exist_ok=True)
            log_file = os.path.join(log_dir, f"sd_{serial}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")

            migrate_host = "local" if migrate_var.get() else ""
            launched = self._launch_script(
                sd_size=sd_size,
                target_user=target_user,
                vinfo=vinfo,
                migrate_host=migrate_host,
                log_file=log_file,
                serial=serial,
            )

            if launched:
                conn = self._db()
                conn.execute(
                    "INSERT INTO shipping_log"
                    " (queue_id, serial_number, created_date, variant, app_entry,"
                    "  target_user, sd_size_gb, market_edition, created_by, log_file, notes)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (selected_q["queue_id"], serial,
                     datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                     v_key, vinfo["app_entry"], target_user, sd_size,
                     vinfo["edition"], self.session["user_id"], log_file,
                     clerk_notes.get("1.0", "end").strip()),
                )
                conn.execute(
                    "UPDATE shipping_queue SET status='in_progress' WHERE queue_id=?",
                    (selected_q["queue_id"],),
                )
                conn.commit()
                conn.close()
                messagebox.showinfo(
                    "SD Script Launched",
                    f"SD creation running in the terminal window.\n\n"
                    f"Serial Number : {serial}\n"
                    f"Variant       : {vinfo['label']}\n"
                    f"Log file      : {log_file}\n\n"
                    f"Follow the prompts in the terminal to complete imaging.",
                )
                load_queue()

        row = tk.Frame(outer, bg=BG)
        row.pack(pady=8)
        self._btn(row, "Create SD Card",  create_sd,          BTN_GREEN, 18).pack(side="left", padx=4)
        self._btn(row, "Refresh Queue",   load_queue,         BTN_BLUE,  14).pack(side="left", padx=4)
        self._btn(row, "Back",            self.show_main_menu, BTN_GRAY,  10).pack(side="left", padx=4)

    def _next_serial(self, variant_key: str) -> str:
        code     = VARIANTS[variant_key]["code"]
        date_str = datetime.now().strftime("%Y%m%d")
        today    = datetime.now().strftime("%Y-%m-%d")
        conn = self._db()
        c = conn.cursor()
        c.execute(
            "SELECT COUNT(*) FROM shipping_log WHERE created_date LIKE ? AND variant=?",
            (f"{today}%", variant_key),
        )
        seq = (c.fetchone()[0] or 0) + 1
        conn.close()
        return f"AISS-{code}-{date_str}-{seq:04d}"

    def _launch_script(self, *, sd_size: str, target_user: str, vinfo: dict,
                       migrate_host: str, log_file: str, serial: str) -> bool:
        script = os.path.join(_DIR, "create_shippable_pa_sd.sh")
        if not os.path.exists(script):
            messagebox.showerror("Script Missing", f"SD creator script not found:\n{script}")
            return False

        qd = shlex.quote(_DIR)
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
            mu = str(os.getenv("USER") or "janusgj").strip() or "janusgj"
            cmd += f" --migrate-from {shlex.quote(migrate_host)} --migrate-user {shlex.quote(mu)}"
        if log_file:
            cmd += f" 2>&1 | tee -a {shlex.quote(log_file)}"

        bash = ["bash", "-lc", cmd]
        terminals = [
            ["x-terminal-emulator", "-e", *bash],
            ["gnome-terminal", "--", *bash],
            ["xfce4-terminal", "--command", f"bash -lc {shlex.quote(cmd)}"],
            ["lxterminal", "--command", f"bash -lc {shlex.quote(cmd)}"],
            ["konsole", "-e", *bash],
            ["mate-terminal", "--", *bash],
            ["xterm", "-e", *bash],
        ]
        for attempt in terminals:
            try:
                subprocess.Popen(attempt)
                return True
            except FileNotFoundError:
                continue

        messagebox.showerror("No Terminal", "No terminal emulator found to launch the SD script.")
        return False

    # ── Shipping log ──────────────────────────────────────────────────────────

    def show_shipping_log(self):
        self._clear()
        self.root.title("AISS Shipping Station — Shipping Log")
        self.root.geometry("860x520")

        outer = tk.Frame(self.root, bg=BG, padx=14, pady=14)
        outer.pack(fill="both", expand=True)
        self._title(outer, "Shipping Log")

        cols = ("log_id", "serial_number", "created_date", "variant",
                "target_user", "sd_size_gb", "created_by", "version")
        widths = dict(log_id=40, serial_number=180, created_date=135, variant=110,
                      target_user=90, sd_size_gb=50, created_by=80, version=70)
        heads  = dict(log_id="ID", serial_number="Serial Number", created_date="Created",
                      variant="Variant", target_user="Pi User", sd_size_gb="GB",
                      created_by="Clerk", version="Build Ver")

        frame = tk.Frame(outer, bg=BG)
        frame.pack(fill="both", expand=True)

        tree = ttk.Treeview(frame, columns=cols, show="headings", height=14)
        for col in cols:
            tree.heading(col, text=heads[col])
            tree.column(col, width=widths[col], anchor="w")

        sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)

        conn = self._db()
        c = conn.cursor()
        c.execute("""
            SELECT l.log_id, l.serial_number, l.created_date, l.variant,
                   l.target_user, l.sd_size_gb, l.created_by,
                   COALESCE(q.version, '—')
              FROM shipping_log l
              LEFT JOIN shipping_queue q ON l.queue_id = q.queue_id
             ORDER BY l.log_id DESC
        """)
        for row in c.fetchall():
            tree.insert("", "end", values=row)
        conn.close()

        self._btn(outer, "Back", self.show_main_menu, BTN_GRAY, 14).pack(pady=10)

    # ── Staff management (developer) ──────────────────────────────────────────

    def show_staff_mgmt(self):
        self._clear()
        self.root.title("AISS Shipping Station — Staff")
        self.root.geometry("580x560")

        outer = tk.Frame(self.root, bg=BG, padx=22, pady=18)
        outer.pack(fill="both", expand=True)
        self._title(outer, "Staff Management")

        cols   = ("staff_id", "name", "user_id", "role", "active")
        widths = dict(staff_id=40, name=160, user_id=90, role=90, active=60)

        tree = ttk.Treeview(outer, columns=cols, show="headings", height=7, selectmode="browse")
        for col in cols:
            tree.heading(col, text=col.replace("_", " ").title())
            tree.column(col, width=widths[col], anchor="w")
        tree.pack(fill="x", pady=6)

        def load():
            for r in tree.get_children():
                tree.delete(r)
            conn = self._db()
            c = conn.cursor()
            c.execute("SELECT staff_id, name, user_id, role, active FROM staff ORDER BY staff_id")
            for row in c.fetchall():
                sid, name, uid, role, active = row
                tree.insert("", "end", values=(sid, name, uid, role, "Yes" if active else "No"))
            conn.close()

        load()

        # Add form
        af = tk.LabelFrame(outer, text="Add Staff Member", bg=BG, fg=FG, font=F_BOLD)
        af.pack(fill="x", pady=8)
        inner = tk.Frame(af, bg=BG, padx=10, pady=8)
        inner.pack(fill="x")

        self._lbl(inner, "Name:",    anchor="e", width=12).grid(row=0, column=0, pady=4, sticky="e")
        new_name = tk.StringVar()
        tk.Entry(inner, textvariable=new_name, font=F_NORM, width=22).grid(row=0, column=1, pady=4, padx=8, sticky="w")

        self._lbl(inner, "User ID:", anchor="e", width=12).grid(row=1, column=0, pady=4, sticky="e")
        new_uid = tk.StringVar()
        tk.Entry(inner, textvariable=new_uid, font=F_NORM, width=16).grid(row=1, column=1, pady=4, padx=8, sticky="w")

        self._lbl(inner, "PIN:",     anchor="e", width=12).grid(row=2, column=0, pady=4, sticky="e")
        new_pin = tk.StringVar()
        tk.Entry(inner, textvariable=new_pin, show="*", font=F_NORM, width=12).grid(row=2, column=1, pady=4, padx=8, sticky="w")

        self._lbl(inner, "Role:",    anchor="e", width=12).grid(row=3, column=0, pady=4, sticky="e")
        new_role = tk.StringVar(value="clerk")
        ttk.Combobox(inner, textvariable=new_role, values=["clerk", "developer"],
                     state="readonly", width=14).grid(row=3, column=1, pady=4, padx=8, sticky="w")

        def add_staff():
            name = new_name.get().strip()
            uid  = new_uid.get().strip()
            pin  = new_pin.get().strip()
            role = new_role.get().strip()
            if not name or not uid or not pin:
                messagebox.showwarning("Missing Fields", "Name, User ID, and PIN are required.")
                return
            try:
                conn = self._db()
                conn.execute("INSERT INTO staff (name, user_id, pin, role) VALUES (?,?,?,?)",
                             (name, uid, pin, role))
                conn.commit()
                conn.close()
                new_name.set(""); new_uid.set(""); new_pin.set("")
                load()
            except sqlite3.IntegrityError:
                messagebox.showerror("Duplicate", f"User ID '{uid}' already exists.")

        def toggle_active():
            sel = tree.selection()
            if not sel:
                return
            vals = tree.item(sel[0])["values"]
            if str(vals[1]) == self.session["name"]:
                messagebox.showwarning("Locked", "You cannot deactivate your own account.")
                return
            current = 1 if vals[4] == "Yes" else 0
            conn = self._db()
            conn.execute("UPDATE staff SET active=? WHERE staff_id=?", (0 if current else 1, vals[0]))
            conn.commit()
            conn.close()
            load()

        btn_row = tk.Frame(inner, bg=BG)
        btn_row.grid(row=4, column=0, columnspan=2, pady=8)
        self._btn(btn_row, "Add Member",    add_staff,     BTN_GREEN, 16).pack(side="left", padx=4)
        self._btn(btn_row, "Toggle Active", toggle_active, BTN_BLUE,  14).pack(side="left", padx=4)

        self._btn(outer, "Back", self.show_main_menu, BTN_GRAY, 14).pack(pady=8)


if __name__ == "__main__":
    root = tk.Tk()
    ShippingStation(root)
    root.mainloop()
