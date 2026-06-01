import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime
import csv
import os

_SEVERITY_MULTIPLIERS = {"Minor": 1.0, "Moderate": 1.4, "Major": 1.8}
_SEVERITY_OPTIONS = list(_SEVERITY_MULTIPLIERS.keys())

_BG       = "#070b17"
_LINE     = "#1f5f8b"
_LBL_FG   = "#e0eaff"
_LBL_FONT = ("Helvetica", 8, "bold")
_VAL_FONT = ("Helvetica", 10)
_BTN      = dict(bg="#1f5f8b", fg="white", relief="flat",
                 font=("Helvetica", 9, "bold"), padx=10, pady=4, cursor="hand2",
                 activeforeground="white")


class EstimatorSlice:
    """
    Vertical-market slice: job estimating for trades (roofing, painting, etc.).

    Tables created in zero_pi_assistant.db:
      q_trades    — lookup: trade_id, trade_name, unit_label, base_rate
      est_estimates — records: est_id, owner_user_id, trade_id, address,
                                units, severity, total_est, created_at
    """

    # --------------------------------------------------------- nav hook

    def get_extra_nav_actions(self):
        # Do not inject into the crowded header nav — use command center instead.
        return []

    def get_command_center_slice_buttons(self):
        return [("ESTIMATE", self.show_estimator_screen, "#6c3483")]

    def get_record_zone4_extra_left_buttons(self):
        # Replaced by on_record_maintenance_table_opened for correct timing.
        return []

    # ================================================= SW paint product seed

    _SW_PRODUCTS = [
        # (name, sku, unit, cost, price, description, type_qual, cat_qual)
        # Interior
        ("Emerald Interior Latex",          "K38W00051", "Gallon", "0.00", "89.99",
         "Premium interior latex — scrubbable, stain resistant", "Paint", "Interior"),
        ("Duration Home Interior",          "K35W00051", "Gallon", "0.00", "79.99",
         "Lifetime guarantee, mildew resistant interior", "Paint", "Interior"),
        ("SuperPaint Interior Latex",       "K11W00051", "Gallon", "0.00", "67.99",
         "One-coat hide, durable interior finish", "Paint", "Interior"),
        ("Cashmere Interior Latex",         "K95W00051", "Gallon", "0.00", "74.99",
         "Smooth, velvet-like finish — touch-up friendly", "Paint", "Interior"),
        ("Harmony Interior Latex",          "K62W00051", "Gallon", "0.00", "64.99",
         "Zero-VOC, odor-eliminating interior", "Paint", "Interior"),
        ("Ceiling Flat Latex",              "K40W00651", "Gallon", "0.00", "42.99",
         "Ultra-flat ceiling paint, hides imperfections", "Paint", "Ceiling"),
        # Exterior
        ("Emerald Exterior Latex",          "K38E00051", "Gallon", "0.00", "89.99",
         "Premium exterior, self-priming, fade resistant", "Paint", "Exterior"),
        ("Duration Exterior",               "K35E00051", "Gallon", "0.00", "79.99",
         "Lifetime guarantee exterior, flexible film", "Paint", "Exterior"),
        ("SuperPaint Exterior Latex",       "K11E00051", "Gallon", "0.00", "64.99",
         "All-purpose exterior, excellent coverage", "Paint", "Exterior"),
        ("A-100 Exterior Latex",            "K09E00051", "Gallon", "0.00", "52.99",
         "Value exterior, durable flat or satin finish", "Paint", "Exterior"),
        # Primer
        ("ProBlock All-Purpose Primer",     "K03W00001", "Gallon", "0.00", "44.99",
         "Stain-blocking water-based primer", "Primer", "Interior"),
        ("Premium Wall & Wood Primer",      "K06W00001", "Gallon", "0.00", "38.99",
         "Fast dry, sandable wall/wood primer", "Primer", "Interior"),
        ("Extreme Bond Primer",             "K55W00001", "Gallon", "0.00", "49.99",
         "Adheres to hard-to-paint surfaces", "Primer", "Interior"),
        ("Loxon Concrete/Masonry Primer",   "K13E00001", "Gallon", "0.00", "46.99",
         "Deep penetrating masonry primer", "Primer", "Exterior"),
        # Trim / Specialty
        ("Emerald Urethane Trim Enamel",    "K38T00151", "Quart", "0.00", "42.99",
         "Brush/roll trim enamel — cabinet/door grade", "Paint", "Trim"),
        ("Porch & Floor Enamel",            "K42F00151", "Gallon", "0.00", "54.99",
         "Hard-wearing latex for porch floors", "Paint", "Specialty"),
        ("All Surface Enamel",              "K44W00151", "Quart", "0.00", "29.99",
         "Metal, wood, masonry enamel", "Paint", "Specialty"),
    ]

    def _est_seed_sw_products(self):
        """Seed SW paint product lines into the ite table (runs once per owner)."""
        owner = self.get_active_owner_user()
        conn = self._db()
        cur  = conn.cursor()

        # Check if already seeded (look for any ite row with our SKUs)
        existing = {r[0] for r in cur.execute(
            "SELECT sku FROM ite WHERE COALESCE(owner_user_id,'')=? AND sku IS NOT NULL",
            (owner,)
        ).fetchall()}

        def _qual_id(parent, kind, text):
            row = cur.execute(
                "SELECT qualifier_id FROM qualifiers "
                "WHERE parent_table=? AND qualifier_kind=? AND qualifier_text=?",
                (parent, kind, text)
            ).fetchone()
            if row:
                return row[0]
            cur.execute(
                "INSERT INTO qualifiers (parent_table,qualifier_kind,qualifier_text,"
                "sort_order,is_active) VALUES (?,?,?,0,1)",
                (parent, kind, text)
            )
            return cur.lastrowid

        inserted = 0
        for name, sku, unit, cost, price, desc, type_q, cat_q in self._SW_PRODUCTS:
            if sku in existing:
                continue
            type_id = _qual_id("ite", "Type", type_q)
            cat_id  = _qual_id("ite", "Category", cat_q)
            cur.execute(
                "INSERT INTO ite (owner_user_id,ite_type_id,ite_cat_id,name,"
                "sku,unit,cost,price,description) VALUES (?,?,?,?,?,?,?,?,?)",
                (owner, type_id, cat_id, name, sku, unit, cost, price, desc)
            )
            inserted += 1

        conn.commit(); cur.close(); conn.close()
        return inserted

    # ================================================== CSV import screen

    def show_ite_csv_import_screen(self):
        """Import paint / product catalog from CSV into the ite (Things) table."""
        if not self.prepare_screen():
            return
        self.current_screen_id = "ITE_CSV_IMPORT"

        self._csv_file_var   = tk.StringVar(value="No file selected")
        self._csv_status_var = tk.StringVar(value="Choose a CSV file to begin.")
        self._csv_rows       = []   # list of dicts from parsed CSV
        self._csv_col_map    = {}   # ite field -> csv header

        _BG = "#070b17"; _LINE = "#1f5f8b"
        _EBTN = dict(fg="white", relief="flat", font=("Helvetica", 9, "bold"),
                     padx=10, pady=4, cursor="hand2", activeforeground="white")

        shell = tk.Frame(self.root, bg=_BG)
        shell.pack(expand=True, fill="both")
        self.build_standard_action_header(shell, title_text="IMPORT PRODUCT CATALOG",
                                          show_return=True, show_logout=True)

        # ── File picker ────────────────────────────────────────────────────
        fp = tk.LabelFrame(shell, text="Step 1 | Select CSV File",
                           bg=_BG, fg=_LINE, font=("Helvetica", 10, "bold"))
        fp.pack(fill="x", padx=16, pady=(0, 6))
        fr = tk.Frame(fp, bg=_BG)
        fr.pack(fill="x", padx=10, pady=8)
        tk.Button(fr, text="BROWSE…", command=self._csv_browse,
                  bg="#17618a", **_EBTN).pack(side="left", padx=(0, 10))
        tk.Label(fr, textvariable=self._csv_file_var,
                 bg=_BG, fg="#e0eaff", font=("Helvetica", 9),
                 wraplength=700, anchor="w").pack(side="left")

        # Expected format hint
        hint = ('Expected columns (any order, header row required):\n'
                '  name*, sku, unit, cost, price, description, type, category\n'
                '  (* required)   Columns not recognised are ignored.')
        tk.Label(fp, text=hint, bg=_BG, fg="#7fb3d3",
                 font=("Helvetica", 8), justify="left", anchor="w").pack(
            anchor="w", padx=10, pady=(0, 8))

        # ── Column mapping ─────────────────────────────────────────────────
        self._csv_map_frame = tk.LabelFrame(
            shell, text="Step 2 | Column Mapping (auto-detected)",
            bg=_BG, fg=_LINE, font=("Helvetica", 10, "bold"))
        self._csv_map_frame.pack(fill="x", padx=16, pady=(0, 6))
        tk.Label(self._csv_map_frame, text="Load a CSV file to see mapping.",
                 bg=_BG, fg="#7fb3d3", font=("Helvetica", 9)).pack(
            anchor="w", padx=10, pady=8)

        # ── Preview + Import ───────────────────────────────────────────────
        act = tk.Frame(shell, bg=_BG)
        act.pack(fill="x", padx=16, pady=(0, 4))
        self._csv_import_btn = tk.Button(
            act, text="IMPORT ALL ROWS", command=self._csv_do_import,
            bg="#1e8449", state="disabled", **_EBTN)
        self._csv_import_btn.pack(side="left", padx=(0, 8))
        tk.Button(act, text="SEED SW PRODUCTS", command=self._csv_seed_sw,
                  bg="#6c3483", **_EBTN).pack(side="left", padx=(0, 8))
        tk.Label(act, textvariable=self._csv_status_var,
                 bg=_BG, fg="#27ae60", font=("Helvetica", 9)).pack(
            side="left", padx=(8, 0))

        # Preview tree
        z3 = tk.LabelFrame(shell, text="Preview (first 20 rows)",
                           bg=_BG, fg=_LINE, font=("Helvetica", 10, "bold"))
        z3.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        self._csv_preview_tree = None
        self._csv_z3 = z3

    def _csv_browse(self):
        path = filedialog.askopenfilename(
            title="Select CSV file",
            filetypes=[("CSV files","*.csv"), ("All files","*.*")]
        )
        if not path:
            return
        self._csv_file_var.set(path)
        self._csv_load(path)

    def _csv_load(self, path):
        try:
            with open(path, newline="", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                self._csv_rows = list(reader)
                headers = reader.fieldnames or []
        except Exception as e:
            self._csv_status_var.set(f"Error reading file: {e}")
            return

        if not self._csv_rows:
            self._csv_status_var.set("File is empty.")
            return

        # Auto-map headers → ite fields
        _aliases = {
            "name": ["name","product","product name","item","item name","paint"],
            "sku":  ["sku","item no","item#","code","product code","number","sw#","sw number"],
            "unit": ["unit","uom","measure"],
            "cost": ["cost","wholesale","dealer cost"],
            "price":["price","retail","list price","msrp"],
            "description":["description","desc","notes","details"],
            "type": ["type","product type","item type","paint type"],
            "category":["category","cat","group","section","line"],
        }
        detected = {}
        headers_lc = {h.strip().lower(): h for h in headers}
        for field, aliases in _aliases.items():
            for alias in aliases:
                if alias in headers_lc:
                    detected[field] = headers_lc[alias]
                    break

        self._csv_col_map = detected

        # Rebuild mapping display
        for w in self._csv_map_frame.winfo_children():
            w.destroy()
        mrow = tk.Frame(self._csv_map_frame, bg="#070b17")
        mrow.pack(fill="x", padx=10, pady=6)
        for field, col in detected.items():
            tk.Label(mrow, text=f"{field} ← '{col}'",
                     bg="#070b17", fg="#e0eaff",
                     font=("Helvetica", 9)).pack(side="left", padx=(0, 14))
        missing = [f for f in ("name",) if f not in detected]
        if missing:
            tk.Label(mrow, text=f"⚠ Required missing: {missing}",
                     bg="#070b17", fg="#e74c3c",
                     font=("Helvetica", 9, "bold")).pack(side="left")
            self._csv_import_btn.config(state="disabled")
        else:
            self._csv_import_btn.config(state="normal")

        # Build preview tree
        if self._csv_preview_tree:
            try: self._csv_preview_tree.destroy()
            except Exception: pass

        preview_cols = list(self._csv_rows[0].keys())[:8]
        wrap = tk.Frame(self._csv_z3, bg="#070b17")
        wrap.pack(fill="both", expand=True, padx=8, pady=6)

        style = ttk.Style()
        style.configure("CSV.Treeview", font=("Helvetica", 9), rowheight=20,
                        background="#0e1726", foreground="#e0eaff",
                        fieldbackground="#0e1726")
        style.configure("CSV.Treeview.Heading",
                        font=("Helvetica", 9, "bold"), foreground="#1f5f8b")

        tree = ttk.Treeview(wrap, columns=preview_cols, show="headings",
                            height=12, style="CSV.Treeview")
        for col in preview_cols:
            tree.heading(col, text=col)
            tree.column(col, width=120, minwidth=60, stretch=True)
        tree.pack(side="left", fill="both", expand=True)
        vsb = ttk.Scrollbar(wrap, orient="vertical", command=tree.yview)
        vsb.pack(side="right", fill="y")
        tree.configure(yscrollcommand=vsb.set)

        for row in self._csv_rows[:20]:
            tree.insert("", "end",
                        values=[str(row.get(c,""))[:40] for c in preview_cols])

        self._csv_preview_tree = tree
        self._csv_status_var.set(
            f"Loaded {len(self._csv_rows)} rows — {len(detected)} columns mapped.")

    def _csv_do_import(self):
        if not self._csv_rows or "name" not in self._csv_col_map:
            return
        owner = self.get_active_owner_user()
        conn = self._db(); cur = conn.cursor()

        def _qual_id(kind, text):
            if not text: return None
            row = cur.execute(
                "SELECT qualifier_id FROM qualifiers "
                "WHERE parent_table='ite' AND qualifier_kind=? AND qualifier_text=?",
                (kind, text)
            ).fetchone()
            if row: return row[0]
            cur.execute(
                "INSERT INTO qualifiers (parent_table,qualifier_kind,qualifier_text,"
                "sort_order,is_active) VALUES ('ite',?,?,0,1)", (kind, text)
            )
            return cur.lastrowid

        cm = self._csv_col_map
        inserted = skipped = 0
        for row in self._csv_rows:
            name = str(row.get(cm.get("name",""), "") or "").strip()
            if not name: skipped += 1; continue
            sku  = str(row.get(cm.get("sku",""), "") or "").strip() or None
            # Skip exact duplicates (same name + sku)
            exists = cur.execute(
                "SELECT 1 FROM ite WHERE owner_user_id=? AND name=? "
                "AND COALESCE(sku,'')=COALESCE(?,'')",
                (owner, name, sku)
            ).fetchone()
            if exists: skipped += 1; continue

            type_id = _qual_id("Type",     str(row.get(cm.get("type",""),"") or "").strip() or None)
            cat_id  = _qual_id("Category", str(row.get(cm.get("category",""),"") or "").strip() or None)
            cur.execute(
                "INSERT INTO ite (owner_user_id,ite_type_id,ite_cat_id,name,"
                "sku,unit,cost,price,description) VALUES (?,?,?,?,?,?,?,?,?)",
                (owner, type_id, cat_id, name, sku,
                 str(row.get(cm.get("unit",""),"") or "").strip() or None,
                 str(row.get(cm.get("cost",""),"") or "").strip() or None,
                 str(row.get(cm.get("price",""),"") or "").strip() or None,
                 str(row.get(cm.get("description",""),"") or "").strip() or None,
                 )
            )
            inserted += 1

        conn.commit(); cur.close(); conn.close()
        self._csv_status_var.set(
            f"Done — {inserted} imported, {skipped} skipped (duplicates/blank).")

    def _csv_seed_sw(self):
        n = self._est_seed_sw_products()
        if n == 0:
            self._csv_status_var.set(
                "SW products already seeded — nothing new to add.")
        else:
            self._csv_status_var.set(
                f"Seeded {n} Sherwin Williams product lines into Things.")

    def on_record_maintenance_table_opened(self, table_name):
        """Show ESTIMATE button in the CRUD bar when the job table is active."""
        import tkinter as tk
        btn = getattr(self, "_est_job_btn", None)
        bar = getattr(self, "rm_buttons_left", None)

        if str(table_name or "").strip().lower() == "job":
            if bar is None or not bar.winfo_exists():
                return
            if btn is None or not btn.winfo_exists():
                self._est_job_btn = tk.Button(
                    bar,
                    text="ESTIMATE",
                    command=self._open_estimator_from_job,
                    bg="#6c3483", fg="white", relief="flat",
                    font=("Helvetica", 9, "bold"),
                    padx=10, pady=4, cursor="hand2",
                    activeforeground="white",
                    activebackground="#8e44ad",
                )
            self._est_job_btn.pack(side="left", padx=(6, 0))
        else:
            if btn and btn.winfo_exists():
                btn.pack_forget()

    # ======================================================= construction estimate

    def _cest_ensure_schema(self):
        conn = self._db()
        cur  = conn.cursor()
        cur.executescript("""
            CREATE TABLE IF NOT EXISTS q_paint_types (
                paint_id   INTEGER PRIMARY KEY AUTOINCREMENT,
                type_name  TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS est_construction (
                est_id        INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id        INTEGER NOT NULL,
                owner_user_id TEXT    NOT NULL,
                scope         TEXT    NOT NULL DEFAULT 'Both',
                structure_sq_ft REAL  NOT NULL DEFAULT 0,
                num_stories   INTEGER NOT NULL DEFAULT 1,
                ext_windows   INTEGER NOT NULL DEFAULT 0,
                ext_doors     INTEGER NOT NULL DEFAULT 0,
                created_at    TEXT    NOT NULL,
                FOREIGN KEY (job_id) REFERENCES job(job_id)
            );
            CREATE TABLE IF NOT EXISTS est_rooms (
                room_id        INTEGER PRIMARY KEY AUTOINCREMENT,
                est_id         INTEGER NOT NULL,
                room_name      TEXT    NOT NULL DEFAULT '',
                ceiling_ht     REAL    NOT NULL DEFAULT 8,
                length         REAL    NOT NULL DEFAULT 0,
                width          REAL    NOT NULL DEFAULT 0,
                num_doors      INTEGER NOT NULL DEFAULT 0,
                num_windows    INTEGER NOT NULL DEFAULT 0,
                has_sash       INTEGER NOT NULL DEFAULT 0,
                has_baseboards INTEGER NOT NULL DEFAULT 0,
                wall_paint_id    INTEGER,
                ceiling_paint_id INTEGER,
                sash_paint_id    INTEGER,
                FOREIGN KEY (est_id) REFERENCES est_construction(est_id),
                FOREIGN KEY (wall_paint_id)    REFERENCES q_paint_types(paint_id),
                FOREIGN KEY (ceiling_paint_id) REFERENCES q_paint_types(paint_id),
                FOREIGN KEY (sash_paint_id)    REFERENCES q_paint_types(paint_id)
            );
        """)
        # Seed paint types
        for name in ["Flat", "Eggshell", "Satin", "Semi-Gloss",
                     "Gloss", "High-Gloss", "Primer", "Specialty"]:
            cur.execute("INSERT OR IGNORE INTO q_paint_types (type_name) VALUES (?)", (name,))
        # Migration: add paint columns to existing est_rooms tables
        for col in ("wall_paint_id", "ceiling_paint_id", "sash_paint_id"):
            try:
                cur.execute(f"ALTER TABLE est_rooms ADD COLUMN {col} INTEGER")
            except Exception:
                pass
        conn.commit()
        cur.close()
        conn.close()

    def _cest_get_or_create(self, job_id):
        """Return est_id for job, creating a blank record if none exists."""
        owner = self.get_active_owner_user()
        conn = self._db()
        cur  = conn.cursor()
        row  = cur.execute(
            "SELECT est_id FROM est_construction WHERE job_id=? AND owner_user_id=?",
            (job_id, owner)
        ).fetchone()
        if row:
            est_id = row[0]
        else:
            cur.execute(
                "INSERT INTO est_construction (job_id,owner_user_id,scope,structure_sq_ft,"
                "num_stories,ext_windows,ext_doors,created_at) VALUES (?,?,?,?,?,?,?,?)",
                (job_id, owner, "Both", 0, 1, 0, 0,
                 datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            )
            est_id = cur.lastrowid
            conn.commit()
        cur.close(); conn.close()
        return est_id

    def show_construction_estimate_screen(self, job_id, job_label=""):
        if not self.prepare_screen():
            return
        self.current_screen_id = "CONSTRUCTION_ESTIMATE"
        self._cest_ensure_schema()

        est_id = self._cest_get_or_create(job_id)
        self._cest_job_id  = job_id
        self._cest_est_id  = est_id

        # Load existing scope/exterior data
        conn = self._db()
        cur  = conn.cursor()
        row  = cur.execute(
            "SELECT scope,structure_sq_ft,num_stories,ext_windows,ext_doors "
            "FROM est_construction WHERE est_id=?", (est_id,)
        ).fetchone()
        cur.close(); conn.close()
        scope, sqft, stories, e_win, e_door = row if row else ("Both", 0, 1, 0, 0)

        # ── StringVars ────────────────────────────────────────────────────
        self._cest_scope_var   = tk.StringVar(value=scope or "Both")
        self._cest_sqft_var    = tk.StringVar(value=str(sqft or ""))
        self._cest_stories_var = tk.StringVar(value=str(stories or "1"))
        self._cest_ewin_var    = tk.StringVar(value=str(e_win or ""))
        self._cest_edoor_var   = tk.StringVar(value=str(e_door or ""))
        self._cest_status_var  = tk.StringVar(value="")

        # Load paint types
        paint_rows = []
        try:
            conn = self._db()
            paint_rows = conn.execute(
                "SELECT paint_id, type_name FROM q_paint_types ORDER BY type_name"
            ).fetchall()
            conn.close()
        except Exception:
            pass
        self._cest_paint_names = [r[1] for r in paint_rows]
        self._cest_paint_map   = {r[1]: r[0] for r in paint_rows}
        self._cest_paint_by_id = {r[0]: r[1] for r in paint_rows}

        # Room form vars
        self._cest_rname_var   = tk.StringVar()
        self._cest_rcht_var    = tk.StringVar(value="8")
        self._cest_rlen_var    = tk.StringVar()
        self._cest_rwid_var    = tk.StringVar()
        self._cest_rdoor_var   = tk.StringVar(value="0")
        self._cest_rwin_var    = tk.StringVar(value="0")
        self._cest_rsash_var   = tk.StringVar(value="No")
        self._cest_rbase_var   = tk.StringVar(value="No")
        self._cest_wpt_var     = tk.StringVar(value=self._cest_paint_names[0] if self._cest_paint_names else "")
        self._cest_cpt_var     = tk.StringVar(value=self._cest_paint_names[0] if self._cest_paint_names else "")
        self._cest_spt_var     = tk.StringVar(value=self._cest_paint_names[0] if self._cest_paint_names else "")
        self._cest_room_edit   = None
        self._cest_room_map    = {}

        _BG2  = "#070b17"
        _LINE2 = "#1f5f8b"
        _LBL  = ("Helvetica", 8, "bold")
        _VAL  = ("Helvetica", 10)
        _EBTN = dict(fg="white", relief="flat", font=("Helvetica", 9, "bold"),
                     padx=10, pady=4, cursor="hand2", activeforeground="white")

        shell = tk.Frame(self.root, bg=_BG2)
        shell.pack(expand=True, fill="both")

        self.build_standard_action_header(shell, title_text="CONSTRUCTION ESTIMATE",
                                          show_return=True, show_logout=True)

        # Back + job label
        hdr = tk.Frame(shell, bg="#0e1726", padx=12, pady=6)
        hdr.pack(fill="x", padx=16, pady=(0, 4))
        tk.Button(hdr, text="← BACK TO JOB",
                  command=lambda: self._cest_back_to_job(),
                  bg="#2c3e50", **_EBTN).pack(side="left", padx=(0, 16))
        tk.Label(hdr, text=job_label or f"Job #{job_id}",
                 bg="#0e1726", fg="#f4c26b",
                 font=("Helvetica", 11, "bold")).pack(side="left")

        # ── Scope + Exterior ─────────────────────────────────────────────
        scope_frame = tk.LabelFrame(shell, text="Zone 1 | Scope & Structure",
                                    bg=_BG2, fg=_LINE2, font=("Helvetica", 10, "bold"),
                                    highlightthickness=1, highlightbackground=_LINE2)
        scope_frame.pack(fill="x", padx=16, pady=(0, 4))

        row1 = tk.Frame(scope_frame, bg=_BG2)
        row1.pack(fill="x", padx=10, pady=(8, 4))

        def _col(parent, label):
            c = tk.Frame(parent, bg=_BG2)
            c.pack(side="left", padx=(0, 10), anchor="n")
            tk.Label(c, text=label, bg=_BG2, fg="#e0eaff", font=_LBL).pack(anchor="w")
            return c

        def _sep(parent):
            tk.Frame(parent, bg=_LINE2, width=1).pack(side="left", fill="y", padx=(0, 10))

        scope_cb = ttk.Combobox(_col(row1, "Scope"),
                                textvariable=self._cest_scope_var,
                                values=["Interior", "Exterior", "Both"],
                                state="readonly", width=10, foreground="black")
        scope_cb.pack(anchor="w")
        _sep(row1)

        tk.Entry(_col(row1, "Structure Sq Ft"),
                 textvariable=self._cest_sqft_var,
                 width=10, bg="white", fg="black", font=_VAL).pack(anchor="w")
        _sep(row1)

        # Exterior panel (conditional)
        self._cest_ext_frame = tk.Frame(row1, bg=_BG2)
        self._cest_ext_frame.pack(side="left", anchor="n")

        ext_inner = tk.Frame(self._cest_ext_frame, bg=_BG2)
        ext_inner.pack(fill="x")
        tk.Label(ext_inner, text="EXTERIOR DETAILS",
                 bg=_BG2, fg=_LINE2, font=("Helvetica", 8, "bold")).pack(anchor="w")
        ext_row = tk.Frame(ext_inner, bg=_BG2)
        ext_row.pack(fill="x")

        tk.Entry(_col(ext_row, "Stories"), textvariable=self._cest_stories_var,
                 width=4, bg="white", fg="black", font=_VAL).pack(anchor="w")
        _sep(ext_row)
        tk.Entry(_col(ext_row, "Windows"), textvariable=self._cest_ewin_var,
                 width=5, bg="white", fg="black", font=_VAL).pack(anchor="w")
        _sep(ext_row)
        tk.Entry(_col(ext_row, "Doors"), textvariable=self._cest_edoor_var,
                 width=5, bg="white", fg="black", font=_VAL).pack(anchor="w")

        scope_cb.bind("<<ComboboxSelected>>", lambda _e: self._cest_on_scope_change())

        # Scope save bar
        sbar = tk.Frame(scope_frame, bg=_BG2)
        sbar.pack(fill="x", padx=10, pady=(0, 8))
        tk.Button(sbar, text="SAVE SCOPE", command=self._cest_save_scope,
                  bg="#1e8449", **_EBTN).pack(side="left")
        tk.Label(sbar, textvariable=self._cest_status_var,
                 bg=_BG2, fg="#aab7c4", font=("Helvetica", 9)).pack(side="left", padx=(12, 0))

        # ── Interior room entry ───────────────────────────────────────────
        self._cest_int_frame = tk.LabelFrame(
            shell, text="Zone 2 | Interior — Room Entry",
            bg=_BG2, fg=_LINE2, font=("Helvetica", 10, "bold"),
            highlightthickness=1, highlightbackground=_LINE2)
        self._cest_int_frame.pack(fill="x", padx=16, pady=(0, 4))

        rrow = tk.Frame(self._cest_int_frame, bg=_BG2)
        rrow.pack(fill="x", padx=10, pady=(8, 4))

        rname_e = tk.Entry(_col(rrow, "Room Name"), textvariable=self._cest_rname_var,
                           width=14, bg="white", fg="black", font=_VAL)
        rname_e.pack(anchor="w")
        _sep(rrow)
        tk.Entry(_col(rrow, "Ceiling Ht (ft)"), textvariable=self._cest_rcht_var,
                 width=6, bg="white", fg="black", font=_VAL).pack(anchor="w")
        _sep(rrow)
        tk.Entry(_col(rrow, "Length (ft)"), textvariable=self._cest_rlen_var,
                 width=6, bg="white", fg="black", font=_VAL).pack(anchor="w")
        _sep(rrow)
        tk.Entry(_col(rrow, "Width (ft)"), textvariable=self._cest_rwid_var,
                 width=6, bg="white", fg="black", font=_VAL).pack(anchor="w")
        _sep(rrow)
        tk.Entry(_col(rrow, "Doors"), textvariable=self._cest_rdoor_var,
                 width=4, bg="white", fg="black", font=_VAL).pack(anchor="w")
        _sep(rrow)
        tk.Entry(_col(rrow, "Windows"), textvariable=self._cest_rwin_var,
                 width=4, bg="white", fg="black", font=_VAL).pack(anchor="w")
        _sep(rrow)
        ttk.Combobox(_col(rrow, "Sash"), textvariable=self._cest_rsash_var,
                     values=["Yes","No"], state="readonly",
                     width=5, foreground="black").pack(anchor="w")
        _sep(rrow)
        ttk.Combobox(_col(rrow, "Baseboards"), textvariable=self._cest_rbase_var,
                     values=["Yes","No"], state="readonly",
                     width=5, foreground="black").pack(anchor="w")
        _sep(rrow)
        ttk.Combobox(_col(rrow, "Wall Paint"), textvariable=self._cest_wpt_var,
                     values=self._cest_paint_names, state="readonly",
                     width=10, foreground="black").pack(anchor="w")
        _sep(rrow)
        ttk.Combobox(_col(rrow, "Ceiling Paint"), textvariable=self._cest_cpt_var,
                     values=self._cest_paint_names, state="readonly",
                     width=10, foreground="black").pack(anchor="w")
        _sep(rrow)
        ttk.Combobox(_col(rrow, "Sash Paint"), textvariable=self._cest_spt_var,
                     values=self._cest_paint_names, state="readonly",
                     width=10, foreground="black").pack(anchor="w")

        rcrud = tk.Frame(self._cest_int_frame, bg=_BG2)
        rcrud.pack(fill="x", padx=10, pady=(0, 8))
        tk.Button(rcrud, text="ADD / UPDATE ROOM", command=self._cest_save_room,
                  bg="#1e8449", **_EBTN).pack(side="left", padx=(0, 6))
        self._cest_rdel_btn = tk.Button(rcrud, text="DELETE ROOM",
                                        command=self._cest_delete_room,
                                        bg="#95a5a6", fg="#2f2f2f", relief="flat",
                                        font=("Helvetica", 9, "bold"), padx=10, pady=4,
                                        state="disabled")
        self._cest_rdel_btn.pack(side="left", padx=(0, 6))
        tk.Button(rcrud, text="CLEAR", command=self._cest_clear_room,
                  bg="#566573", **_EBTN).pack(side="left")
        tk.Button(rcrud, text="SUMMARY ▶", command=self._cest_show_summary,
                  bg="#17618a", **_EBTN).pack(side="right")

        self.bind_enter_navigation([rname_e], on_submit=self._cest_save_room)

        # ── Room treeview ─────────────────────────────────────────────────
        z3 = tk.LabelFrame(shell, text="Zone 3 | Rooms",
                           bg=_BG2, fg=_LINE2, font=("Helvetica", 10, "bold"))
        z3.pack(fill="both", expand=True, padx=16, pady=(0, 10))

        cols   = ("room","cht","wall_sqft","ceil_sqft","doors","win","sash","base","wpt","cpt","spt")
        heads  = ("Room","Cht ft","Wall Sq Ft","Ceil Sq Ft","Doors","Win","Sash","Base","Wall Paint","Ceil Paint","Sash Paint")
        widths = (120, 55, 80, 80, 50, 45, 45, 45, 90, 90, 90)

        tw = tk.Frame(z3, bg=_BG2)
        tw.pack(fill="both", expand=True, padx=8, pady=6)

        style = ttk.Style()
        style.configure("Cest.Treeview", font=("Helvetica", 10), rowheight=22,
                        background="#0e1726", foreground="#e0eaff",
                        fieldbackground="#0e1726")
        style.configure("Cest.Treeview.Heading",
                        font=("Helvetica", 10, "bold"), foreground=_LINE2)

        self._cest_tree = ttk.Treeview(tw, columns=cols, show="headings",
                                       selectmode="browse", style="Cest.Treeview")
        for col, head, width in zip(cols, heads, widths):
            self._cest_tree.heading(col, text=head)
            self._cest_tree.column(col, width=width, minwidth=40,
                                   stretch=(col == "room"))
        self._cest_tree.pack(side="left", fill="both", expand=True)
        self._cest_tree.bind("<<TreeviewSelect>>", self._cest_on_room_select)

        vsb = ttk.Scrollbar(tw, orient="vertical", command=self._cest_tree.yview)
        vsb.pack(side="right", fill="y")
        self._cest_tree.configure(yscrollcommand=vsb.set)

        self._cest_on_scope_change()
        self._cest_refresh_rooms()

    def _cest_show_summary(self):
        """Popup: totals of wall sq ft, ceiling sq ft, and sash windows by paint type."""
        try:
            conn = self._db(); cur = conn.cursor()
            rows = cur.execute(
                "SELECT r.ceiling_ht, r.length, r.width, r.has_sash,"
                "r.num_windows, r.wall_paint_id, r.ceiling_paint_id, r.sash_paint_id "
                "FROM est_rooms r WHERE r.est_id=?",
                (self._cest_est_id,)
            ).fetchall()
            cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_cest_show_summary: {e}"); return

        wall_totals  = {}   # paint_name -> sq ft
        ceil_totals  = {}
        sash_totals  = {}   # paint_name -> window count

        for cht, ln, wd, sash, wins, wpt_id, cpt_id, spt_id in rows:
            h = float(cht or 8); l = float(ln or 0); w = float(wd or 0)
            wall_sf = round(2 * (l + w) * h, 1)
            ceil_sf = round(l * w, 1)

            wname = self._cest_paint_by_id.get(wpt_id, "Unspecified")
            cname = self._cest_paint_by_id.get(cpt_id, "Unspecified")
            wall_totals[wname] = wall_totals.get(wname, 0) + wall_sf
            ceil_totals[cname] = ceil_totals.get(cname, 0) + ceil_sf

            if sash and wins and spt_id:
                sname = self._cest_paint_by_id.get(spt_id, "Unspecified")
                sash_totals[sname] = sash_totals.get(sname, 0) + int(wins)

        popup = tk.Toplevel(self.root)
        popup.title("Estimate Summary — Paint Totals")
        popup.configure(bg="#0e1726")
        popup.geometry("540x440+120+80")
        popup.transient(self.root)
        popup.grab_set()

        shell = tk.Frame(popup, bg="#0e1726", padx=16, pady=12)
        shell.pack(fill="both", expand=True)

        tk.Label(shell, text="Paint Type Totals",
                 bg="#0e1726", fg="#f4c26b",
                 font=("Helvetica", 13, "bold")).pack(anchor="w", pady=(0, 10))

        def _section(title, data, unit):
            tk.Label(shell, text=title, bg="#0e1726", fg="#88b8de",
                     font=("Helvetica", 10, "bold")).pack(anchor="w", pady=(6, 2))
            if not data:
                tk.Label(shell, text="  (none)", bg="#0e1726", fg="#7fb3d3",
                         font=("Helvetica", 9)).pack(anchor="w")
                return
            total = 0
            for paint, qty in sorted(data.items()):
                tk.Label(shell,
                         text=f"  {paint:<18}  {qty:,.1f} {unit}",
                         bg="#0e1726", fg="#e0eaff",
                         font=("Helvetica", 10, "bold" if paint=="Unspecified" else "normal")
                         ).pack(anchor="w")
                total += qty
            tk.Frame(shell, bg="#1f5f8b", height=1).pack(fill="x", pady=(4, 0))
            tk.Label(shell,
                     text=f"  {'TOTAL':<18}  {total:,.1f} {unit}",
                     bg="#0e1726", fg="#27ae60",
                     font=("Helvetica", 10, "bold")).pack(anchor="w")

        _section("WALLS", wall_totals, "sq ft")
        _section("CEILINGS", ceil_totals, "sq ft")
        _section("SASH (windows)", sash_totals, "windows")

        tk.Button(shell, text="Close", command=popup.destroy,
                  bg="#566573", fg="white", relief="flat",
                  font=("Helvetica", 10, "bold"), padx=14, pady=5,
                  cursor="hand2").pack(pady=(16, 0))

    def _cest_back_to_job(self):
        self.show_record_maintenance()
        self.open_record_maintenance_table("job")

    def _cest_on_scope_change(self):
        scope = self._cest_scope_var.get()
        show_ext = scope in ("Exterior", "Both")
        show_int = scope in ("Interior", "Both")
        if show_ext:
            self._cest_ext_frame.pack(side="left", anchor="n")
        else:
            self._cest_ext_frame.pack_forget()
        if show_int:
            self._cest_int_frame.pack(fill="x", padx=16, pady=(0, 4))
        else:
            self._cest_int_frame.pack_forget()

    def _cest_save_scope(self):
        try:
            sqft    = float(self._cest_sqft_var.get() or 0)
            stories = int(self._cest_stories_var.get() or 1)
            ewin    = int(self._cest_ewin_var.get() or 0)
            edoor   = int(self._cest_edoor_var.get() or 0)
        except ValueError:
            self._cest_status_var.set("Check numeric fields.")
            return
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            cur.execute(
                "UPDATE est_construction SET scope=?,structure_sq_ft=?,num_stories=?,"
                "ext_windows=?,ext_doors=? WHERE est_id=?",
                (self._cest_scope_var.get(), sqft, stories, ewin, edoor,
                 self._cest_est_id)
            )
            conn.commit(); cur.close(); conn.close()
            self._cest_status_var.set("Scope saved.")
        except Exception as e:
            self.log_error(f"_cest_save_scope: {e}")
            try: conn.close()
            except Exception: pass
            self._cest_status_var.set("Save failed.")

    def _cest_save_room(self):
        name = self._cest_rname_var.get().strip()
        if not name:
            self._cest_status_var.set("Room name is required."); return
        try:
            cht   = float(self._cest_rcht_var.get() or 8)
            length = float(self._cest_rlen_var.get() or 0)
            width  = float(self._cest_rwid_var.get() or 0)
            doors  = int(self._cest_rdoor_var.get() or 0)
            wins   = int(self._cest_rwin_var.get() or 0)
        except ValueError:
            self._cest_status_var.set("Check numeric room fields."); return
        sash  = 1 if self._cest_rsash_var.get() == "Yes" else 0
        base  = 1 if self._cest_rbase_var.get() == "Yes" else 0
        wpt   = self._cest_paint_map.get(self._cest_wpt_var.get())
        cpt   = self._cest_paint_map.get(self._cest_cpt_var.get())
        spt   = self._cest_paint_map.get(self._cest_spt_var.get()) if sash else None
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            if self._cest_room_edit is None:
                cur.execute(
                    "INSERT INTO est_rooms (est_id,room_name,ceiling_ht,length,width,"
                    "num_doors,num_windows,has_sash,has_baseboards,"
                    "wall_paint_id,ceiling_paint_id,sash_paint_id) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (self._cest_est_id, name, cht, length, width,
                     doors, wins, sash, base, wpt, cpt, spt))
                self._cest_status_var.set(f"Room '{name}' added.")
            else:
                cur.execute(
                    "UPDATE est_rooms SET room_name=?,ceiling_ht=?,length=?,width=?,"
                    "num_doors=?,num_windows=?,has_sash=?,has_baseboards=?,"
                    "wall_paint_id=?,ceiling_paint_id=?,sash_paint_id=? WHERE room_id=?",
                    (name, cht, length, width, doors, wins, sash, base,
                     wpt, cpt, spt, self._cest_room_edit))
                self._cest_status_var.set(f"Room '{name}' updated.")
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_cest_save_room: {e}")
            try: conn.close()
            except Exception: pass
            self._cest_status_var.set("Save failed."); return
        self._cest_clear_room()
        self._cest_refresh_rooms()

    def _cest_delete_room(self):
        if self._cest_room_edit is None: return
        if not messagebox.askyesno("Confirm", "Delete this room?"): return
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            cur.execute("DELETE FROM est_rooms WHERE room_id=?", (self._cest_room_edit,))
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_cest_delete_room: {e}")
            try: conn.close()
            except Exception: pass
            return
        self._cest_clear_room()
        self._cest_refresh_rooms()

    def _cest_clear_room(self):
        self._cest_room_edit = None
        self._cest_rname_var.set("")
        self._cest_rcht_var.set("8")
        self._cest_rlen_var.set("")
        self._cest_rwid_var.set("")
        self._cest_rdoor_var.set("0")
        self._cest_rwin_var.set("0")
        self._cest_rsash_var.set("No")
        self._cest_rbase_var.set("No")
        first = self._cest_paint_names[0] if self._cest_paint_names else ""
        self._cest_wpt_var.set(first)
        self._cest_cpt_var.set(first)
        self._cest_spt_var.set(first)
        self._cest_rdel_btn.config(state="disabled")
        if hasattr(self, "_cest_tree"):
            for iid in self._cest_tree.selection():
                self._cest_tree.selection_remove(iid)

    def _cest_on_room_select(self, _e=None):
        sel = self._cest_tree.selection()
        if not sel: return
        rid = self._cest_room_map.get(sel[0])
        if rid is None: return
        try:
            conn = self._db(); cur = conn.cursor()
            row = cur.execute(
                "SELECT room_id,room_name,ceiling_ht,length,width,"
                "num_doors,num_windows,has_sash,has_baseboards,"
                "wall_paint_id,ceiling_paint_id,sash_paint_id "
                "FROM est_rooms WHERE room_id=?", (rid,)
            ).fetchone()
            cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_cest_on_room_select: {e}"); return
        if not row: return
        self._cest_room_edit = row[0]
        self._cest_rname_var.set(row[1] or "")
        self._cest_rcht_var.set(str(row[2]))
        self._cest_rlen_var.set(str(row[3]))
        self._cest_rwid_var.set(str(row[4]))
        self._cest_rdoor_var.set(str(row[5]))
        self._cest_rwin_var.set(str(row[6]))
        self._cest_rsash_var.set("Yes" if row[7] else "No")
        self._cest_rbase_var.set("Yes" if row[8] else "No")
        self._cest_wpt_var.set(self._cest_paint_by_id.get(row[9], ""))
        self._cest_cpt_var.set(self._cest_paint_by_id.get(row[10], ""))
        self._cest_spt_var.set(self._cest_paint_by_id.get(row[11], ""))
        self._cest_rdel_btn.config(state="normal")
        self._cest_status_var.set("Loaded for editing.")

    def _cest_refresh_rooms(self):
        if not hasattr(self, "_cest_tree"): return
        self._cest_tree.delete(*self._cest_tree.get_children())
        self._cest_room_map.clear()
        try:
            conn = self._db(); cur = conn.cursor()
            rows = cur.execute(
                "SELECT room_id,room_name,ceiling_ht,length,width,"
                "num_doors,num_windows,has_sash,has_baseboards,"
                "wall_paint_id,ceiling_paint_id,sash_paint_id "
                "FROM est_rooms WHERE est_id=? ORDER BY room_id ASC",
                (self._cest_est_id,)
            ).fetchall()
            cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_cest_refresh_rooms: {e}"); return
        for row in rows:
            rid, name, cht, ln, wd, doors, wins, sash, base, wpt, cpt, spt = row
            l, w, h = float(ln or 0), float(wd or 0), float(cht or 8)
            wall_sqft = round(2 * (l + w) * h, 1)   # perimeter × height
            ceil_sqft = round(l * w, 1)               # L × W
            iid = self._cest_tree.insert("", "end", values=(
                name, f"{h:.1f}", f"{wall_sqft}", f"{ceil_sqft}",
                doors, wins,
                "Y" if sash else "N", "Y" if base else "N",
                self._cest_paint_by_id.get(wpt, "—"),
                self._cest_paint_by_id.get(cpt, "—"),
                self._cest_paint_by_id.get(spt, "—") if sash else "N/A",
            ))
            self._cest_room_map[iid] = rid

    def _open_estimator_from_job(self):
        """Open the construction estimate screen for the selected job record."""
        job_id = None
        job_label = ""
        if self.current_record_index is not None and self.current_records:
            try:
                record = self.current_records[self.current_record_index]
                cols = {c: i for i, c in enumerate(self.current_table_columns or [])}
                pk_idx = cols.get("job_id", 0)
                job_id = record[pk_idx]
                # Build label: type | category | peo name
                peo_idx = cols.get("peo_id")
                peo_name = ""
                if peo_idx is not None and record[peo_idx]:
                    try:
                        conn = self._db()
                        r = conn.execute(
                            "SELECT COALESCE(name,'') FROM peo WHERE peo_id=?",
                            (record[peo_idx],)
                        ).fetchone()
                        conn.close()
                        if r: peo_name = r[0]
                    except Exception:
                        pass
                job_label = f"Job #{job_id}" + (f"  |  {peo_name}" if peo_name else "")
            except Exception as e:
                self.log_error(f"_open_estimator_from_job: {e}")

        if not job_id:
            messagebox.showwarning("No Job Selected",
                                   "Select a job record first, then click ESTIMATE.")
            return
        self.show_construction_estimate_screen(job_id, job_label)

    # ------------------------------------------------- combobox style helper

    def _est_apply_cb_style(self):
        """Force combobox field and button area to be white/black on any TTK theme."""
        s = ttk.Style()
        s.configure("Estimator.TCombobox",
                    foreground="black",
                    background="white",
                    fieldbackground="white",
                    arrowcolor="#1f5f8b",
                    selectforeground="black",
                    selectbackground="#cce0ff",
                    padding=(2, 2))
        s.map("Estimator.TCombobox",
              foreground=[("readonly", "black"), ("disabled", "#888"), ("!disabled", "black")],
              fieldbackground=[("readonly", "white"), ("disabled", "#e0e0e0"), ("!disabled", "white")],
              background=[("readonly", "white"), ("active", "#f0f8ff"), ("!disabled", "white")])

    # ------------------------------------------------------------------ schema

    def _est_ensure_schema(self):
        conn = self._db()
        cur = conn.cursor()
        cur.executescript("""
            CREATE TABLE IF NOT EXISTS q_trades (
                trade_id   INTEGER PRIMARY KEY AUTOINCREMENT,
                trade_name TEXT    NOT NULL UNIQUE,
                unit_label TEXT    NOT NULL,
                base_rate  REAL    NOT NULL
            );

            CREATE TABLE IF NOT EXISTS est_estimates (
                est_id        INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_user_id TEXT    NOT NULL,
                trade_id      INTEGER NOT NULL,
                address       TEXT    NOT NULL,
                units         REAL    NOT NULL,
                severity      TEXT    NOT NULL,
                total_est     REAL    NOT NULL,
                created_at    TEXT    NOT NULL,
                FOREIGN KEY (trade_id) REFERENCES q_trades(trade_id)
            );
        """)
        # Seed default trades only when table is empty.
        count = cur.execute("SELECT COUNT(*) FROM q_trades").fetchone()[0]
        if count == 0:
            cur.executemany(
                "INSERT INTO q_trades (trade_name, unit_label, base_rate) VALUES (?,?,?)",
                [
                    ("Roofing",    "Squares",   450.00),
                    ("Painting",   "Sq Ft",       2.10),
                    ("Plumbing",   "Fix/Hr",    150.00),
                    ("Structural", "Lin Ft",    125.00),
                ],
            )
        conn.commit()
        cur.close()
        conn.close()

    def _est_load_trades(self):
        """Return list of (trade_id, trade_name, unit_label, base_rate)."""
        try:
            conn = self._db()
            cur = conn.cursor()
            rows = cur.execute(
                "SELECT trade_id, trade_name, unit_label, base_rate FROM q_trades ORDER BY trade_name"
            ).fetchall()
            cur.close()
            conn.close()
            return rows
        except Exception as e:
            self.log_error(f"_est_load_trades: {e}")
            return []

    # ------------------------------------------------------------------ screen

    def show_estimator_screen(self):
        if not self.prepare_screen():
            return
        self.current_screen_id = "ESTIMATOR"
        self._est_ensure_schema()
        self._est_apply_cb_style()

        # Instance state for this screen — no __init__ override needed.
        self._est_edit_id      = None          # est_id being edited, or None for new
        self._est_trade_map    = {}            # trade_name -> (trade_id, unit_label, base_rate)
        self._est_tree_map     = {}            # tree iid -> est_id
        self._est_trade_var    = tk.StringVar()
        self._est_unit_hint    = tk.StringVar(value="")
        self._est_address_var  = tk.StringVar()
        self._est_units_var    = tk.StringVar()
        self._est_severity_var = tk.StringVar(value=_SEVERITY_OPTIONS[0])
        self._est_total_var    = tk.StringVar(value="—")
        self._est_status_var   = tk.StringVar(value="Select a trade to begin.")

        trades = self._est_load_trades()
        trade_names = [r[1] for r in trades]
        for r in trades:
            self._est_trade_map[r[1]] = (r[0], r[2], r[3])   # name -> (id, unit_label, rate)
        if trade_names:
            self._est_trade_var.set(trade_names[0])
            self._est_update_unit_hint()

        shell = tk.Frame(self.root, bg=_BG)
        shell.pack(expand=True, fill="both")

        self.build_standard_action_header(
            shell,
            title_text="ESTIMATOR",
            show_return=True,
            show_logout=True,
        )

        # ── Zone 1: input form ──────────────────────────────────────────────
        z1 = tk.LabelFrame(
            shell,
            text="Zone 1 | New Estimate",
            bg=_BG, fg=_LINE,
            font=("Helvetica", 11, "bold"),
            highlightthickness=1,
            highlightbackground=_LINE,
        )
        z1.pack(fill="x", padx=16, pady=(0, 6))

        fields_row = tk.Frame(z1, bg=_BG)
        fields_row.pack(fill="x", padx=10, pady=(8, 4))

        def _col(label):
            c = tk.Frame(fields_row, bg=_BG)
            c.pack(side="left", padx=(0, 10), anchor="n")
            tk.Label(c, text=label, bg=_BG, fg=_LBL_FG, font=_LBL_FONT).pack(anchor="w")
            return c

        def _sep():
            tk.Frame(fields_row, bg=_LINE, width=1).pack(side="left", fill="y", padx=(0, 10))

        # Trade
        trade_col = _col("Trade")
        trade_cb = ttk.Combobox(
            trade_col,
            textvariable=self._est_trade_var,
            values=trade_names,
            state="readonly",
            width=14,
            style="Estimator.TCombobox",
        )
        trade_cb.pack(anchor="w")
        tk.Label(trade_col, textvariable=self._est_unit_hint,
                 bg=_BG, fg="#7fb3d3", font=_LBL_FONT).pack(anchor="w")
        trade_cb.bind("<<ComboboxSelected>>", lambda _e: self._est_update_unit_hint())

        _sep()

        # Address
        addr_col = _col("Address / Site")
        addr_entry = tk.Entry(addr_col, textvariable=self._est_address_var,
                              width=22, bg="white", fg="#1a3a1a", font=_VAL_FONT)
        addr_entry.pack(anchor="w")

        _sep()

        # Units
        units_col = _col("Units")
        units_entry = tk.Entry(units_col, textvariable=self._est_units_var,
                               width=8, bg="white", fg="#1a3a1a", font=_VAL_FONT)
        units_entry.pack(anchor="w")
        self._est_units_var.trace_add("write", lambda *_: self._est_recalculate())

        _sep()

        # Severity
        sev_col = _col("Severity")
        ttk.Combobox(
            sev_col,
            textvariable=self._est_severity_var,
            values=_SEVERITY_OPTIONS,
            state="readonly",
            width=10,
            style="Estimator.TCombobox",
        ).pack(anchor="w")
        self._est_severity_var.trace_add("write", lambda *_: self._est_recalculate())

        _sep()

        # Total (read-only display)
        total_col = _col("Total Est.")
        tk.Label(total_col, textvariable=self._est_total_var,
                 bg=_BG, fg="#27ae60",
                 font=("Helvetica", 14, "bold")).pack(anchor="w", pady=(4, 0))

        # ── CRUD bar ────────────────────────────────────────────────────────
        crud = tk.Frame(z1, bg=_BG)
        crud.pack(fill="x", padx=10, pady=(0, 8))

        self._est_save_btn = tk.Button(
            crud, text="SAVE", command=self._est_save,
            bg="#1e8449", **{k: v for k, v in _BTN.items() if k not in ("bg",)},
        )
        self._est_save_btn.pack(side="left", padx=(0, 6))

        self._est_del_btn = tk.Button(
            crud, text="DELETE", command=self._est_delete,
            bg="#95a5a6", fg="#2f2f2f",
            relief="flat", font=_BTN["font"], padx=10, pady=4,
            state="disabled",
        )
        self._est_del_btn.pack(side="left", padx=(0, 6))

        tk.Button(
            crud, text="CLEAR", command=self._est_clear_form,
            bg="#566573", **{k: v for k, v in _BTN.items() if k not in ("bg",)},
        ).pack(side="left")

        tk.Label(crud, textvariable=self._est_status_var,
                 bg=_BG, fg="#aab7c4", font=("Helvetica", 9)).pack(side="left", padx=(16, 0))

        tk.Button(
            crud, text="TRADES", command=self.show_trades_screen,
            bg="#17618a", **{k: v for k, v in _BTN.items() if k not in ("bg",)},
        ).pack(side="right")

        self.bind_enter_navigation(
            [addr_entry, units_entry],
            on_submit=self._est_save,
        )

        # ── Zone 3: existing estimates ──────────────────────────────────────
        z3 = tk.LabelFrame(
            shell,
            text="Zone 3 | Existing Estimates",
            bg=_BG, fg=_LINE,
            font=("Helvetica", 11, "bold"),
        )
        z3.pack(fill="both", expand=True, padx=16, pady=(0, 10))

        cols = ("trade", "address", "units", "severity", "total")
        col_heads = ("Trade", "Address / Site", "Units", "Severity", "Total Est.")
        col_widths = (120, 260, 60, 80, 100)

        tree_wrap = tk.Frame(z3, bg=_BG)
        tree_wrap.pack(fill="both", expand=True, padx=8, pady=6)

        style = ttk.Style()
        style.configure("Est.Treeview",
                        font=("Helvetica", 10), rowheight=22,
                        background="#0e1726", foreground="#e0eaff",
                        fieldbackground="#0e1726")
        style.configure("Est.Treeview.Heading",
                        font=("Helvetica", 10, "bold"), foreground=_LINE)

        self._est_tree = ttk.Treeview(
            tree_wrap, columns=cols, show="headings",
            selectmode="browse", style="Est.Treeview",
        )
        for col, head, width in zip(cols, col_heads, col_widths):
            self._est_tree.heading(col, text=head)
            self._est_tree.column(col, width=width, minwidth=40, stretch=(col == "address"))
        self._est_tree.pack(side="left", fill="both", expand=True)
        self._est_tree.bind("<<TreeviewSelect>>", self._est_on_select)

        vsb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self._est_tree.yview)
        vsb.pack(side="right", fill="y")
        hsb = ttk.Scrollbar(z3, orient="horizontal", command=self._est_tree.xview)
        hsb.pack(fill="x", padx=8, pady=(0, 4))
        self._est_tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self._est_refresh_tree()

    # ------------------------------------------------------------------ helpers

    def _est_update_unit_hint(self):
        name = self._est_trade_var.get()
        info = self._est_trade_map.get(name)
        if info:
            self._est_unit_hint.set(f"({info[1]})")
        else:
            self._est_unit_hint.set("")
        self._est_recalculate()

    def _est_recalculate(self):
        name = self._est_trade_var.get()
        info = self._est_trade_map.get(name)
        if not info:
            self._est_total_var.set("—")
            return
        try:
            units = float(self._est_units_var.get())
        except ValueError:
            self._est_total_var.set("—")
            return
        rate = info[2]
        mult = _SEVERITY_MULTIPLIERS.get(self._est_severity_var.get(), 1.0)
        total = rate * units * mult
        self._est_total_var.set(f"${total:,.2f}")

    def _est_get_total_float(self):
        val = self._est_total_var.get()
        try:
            return float(val.replace("$", "").replace(",", ""))
        except ValueError:
            return None

    # ------------------------------------------------------------------ CRUD

    def _est_save(self):
        name     = self._est_trade_var.get().strip()
        address  = self._est_address_var.get().strip()
        units_s  = self._est_units_var.get().strip()
        severity = self._est_severity_var.get()

        if not name:
            self._est_status_var.set("Select a trade.")
            return
        if not address:
            self._est_status_var.set("Address is required.")
            return
        try:
            units = float(units_s)
            if units <= 0:
                raise ValueError
        except ValueError:
            self._est_status_var.set("Enter a positive number for Units.")
            return

        total = self._est_get_total_float()
        if total is None:
            self._est_status_var.set("Cannot calculate total — check trade/units.")
            return

        trade_id = self._est_trade_map[name][0]
        owner    = self.get_active_owner_user()
        now      = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        try:
            conn = self._db()
            cur  = conn.cursor()
            if self._est_edit_id is None:
                cur.execute(
                    """INSERT INTO est_estimates
                       (owner_user_id, trade_id, address, units, severity, total_est, created_at)
                       VALUES (?,?,?,?,?,?,?)""",
                    (owner, trade_id, address, units, severity, total, now),
                )
                self._est_status_var.set(f"Saved — ${total:,.2f}")
            else:
                cur.execute(
                    """UPDATE est_estimates
                       SET trade_id=?, address=?, units=?, severity=?, total_est=?
                       WHERE est_id=? AND owner_user_id=?""",
                    (trade_id, address, units, severity, total,
                     self._est_edit_id, owner),
                )
                self._est_status_var.set(f"Updated — ${total:,.2f}")
            conn.commit()
            cur.close()
            conn.close()
        except Exception as e:
            self.log_error(f"_est_save: {e}")
            try:
                conn.close()
            except Exception:
                pass
            self._est_status_var.set("Save failed — see log.")
            return

        self._est_clear_form()
        self._est_refresh_tree()

    def _est_delete(self):
        if self._est_edit_id is None:
            return
        if not messagebox.askyesno("Confirm Delete", "Delete this estimate?"):
            return
        try:
            conn = self._db()
            cur  = conn.cursor()
            cur.execute(
                "DELETE FROM est_estimates WHERE est_id=? AND owner_user_id=?",
                (self._est_edit_id, self.get_active_owner_user()),
            )
            conn.commit()
            cur.close()
            conn.close()
        except Exception as e:
            self.log_error(f"_est_delete: {e}")
            try:
                conn.close()
            except Exception:
                pass
            self._est_status_var.set("Delete failed — see log.")
            return
        self._est_clear_form()
        self._est_refresh_tree()

    def _est_clear_form(self):
        self._est_edit_id = None
        self._est_address_var.set("")
        self._est_units_var.set("")
        self._est_severity_var.set(_SEVERITY_OPTIONS[0])
        self._est_total_var.set("—")
        self._est_del_btn.config(state="disabled")
        if hasattr(self, "_est_tree"):
            for iid in self._est_tree.selection():
                self._est_tree.selection_remove(iid)

    def _est_on_select(self, _event=None):
        sel = self._est_tree.selection()
        if not sel:
            return
        est_id = self._est_tree_map.get(sel[0])
        if est_id is None:
            return
        try:
            conn = self._db()
            cur  = conn.cursor()
            row  = cur.execute(
                """SELECT e.est_id, t.trade_name, e.address, e.units, e.severity, e.total_est
                   FROM est_estimates e
                   JOIN q_trades t ON t.trade_id = e.trade_id
                   WHERE e.est_id=?""",
                (est_id,),
            ).fetchone()
            cur.close()
            conn.close()
        except Exception as e:
            self.log_error(f"_est_on_select: {e}")
            return
        if not row:
            return
        self._est_edit_id = row[0]
        self._est_trade_var.set(row[1])
        self._est_update_unit_hint()
        self._est_address_var.set(row[2])
        self._est_units_var.set(str(row[3]))
        self._est_severity_var.set(row[4])
        self._est_total_var.set(f"${row[5]:,.2f}")
        self._est_del_btn.config(state="normal")
        self._est_status_var.set("Loaded for editing — Save to update.")

    def _est_refresh_tree(self):
        if not hasattr(self, "_est_tree"):
            return
        self._est_tree.delete(*self._est_tree.get_children())
        self._est_tree_map.clear()
        owner = self.get_active_owner_user()
        try:
            conn = self._db()
            cur  = conn.cursor()
            rows = cur.execute(
                """SELECT e.est_id, t.trade_name, e.address, e.units, e.severity, e.total_est
                   FROM est_estimates e
                   JOIN q_trades t ON t.trade_id = e.trade_id
                   WHERE e.owner_user_id=?
                   ORDER BY e.est_id DESC""",
                (owner,),
            ).fetchall()
            cur.close()
            conn.close()
        except Exception as e:
            self.log_error(f"_est_refresh_tree: {e}")
            return
        for row in rows:
            est_id, trade, address, units, severity, total = row
            iid = self._est_tree.insert(
                "", "end",
                values=(trade, address, units, severity, f"${total:,.2f}"),
            )
            self._est_tree_map[iid] = est_id

    # ============================================================ trades screen

    def show_trades_screen(self):
        if not self.prepare_screen():
            return
        self.current_screen_id = "ESTIMATOR_TRADES"
        self._est_ensure_schema()

        self._trd_edit_id   = None
        self._trd_tree_map  = {}
        self._trd_name_var  = tk.StringVar()
        self._trd_unit_var  = tk.StringVar()
        self._trd_rate_var  = tk.StringVar()
        self._trd_status_var = tk.StringVar(value="Select a trade to edit, or enter a new one.")

        shell = tk.Frame(self.root, bg=_BG)
        shell.pack(expand=True, fill="both")

        self.build_standard_action_header(
            shell,
            title_text="TRADES",
            show_return=True,
            show_logout=True,
        )

        # ── back strip ──────────────────────────────────────────────────────
        back_strip = tk.Frame(shell, bg=_BG)
        back_strip.pack(fill="x", padx=16, pady=(0, 4))
        tk.Button(
            back_strip, text="← BACK TO ESTIMATES",
            command=self.show_estimator_screen,
            bg="#2c3e50", **{k: v for k, v in _BTN.items() if k not in ("bg",)},
        ).pack(side="left")

        # ── Zone 1: input form ──────────────────────────────────────────────
        z1 = tk.LabelFrame(
            shell,
            text="Zone 1 | Trade Entry",
            bg=_BG, fg=_LINE,
            font=("Helvetica", 11, "bold"),
            highlightthickness=1,
            highlightbackground=_LINE,
        )
        z1.pack(fill="x", padx=16, pady=(0, 6))

        fields_row = tk.Frame(z1, bg=_BG)
        fields_row.pack(fill="x", padx=10, pady=(8, 4))

        def _col(label):
            c = tk.Frame(fields_row, bg=_BG)
            c.pack(side="left", padx=(0, 10), anchor="n")
            tk.Label(c, text=label, bg=_BG, fg=_LBL_FG, font=_LBL_FONT).pack(anchor="w")
            return c

        def _sep():
            tk.Frame(fields_row, bg=_LINE, width=1).pack(side="left", fill="y", padx=(0, 10))

        name_col = _col("Trade Name")
        name_entry = tk.Entry(name_col, textvariable=self._trd_name_var,
                              width=18, bg="white", fg="#1a3a1a", font=_VAL_FONT)
        name_entry.pack(anchor="w")

        _sep()

        unit_col = _col("Unit Label")
        unit_entry = tk.Entry(unit_col, textvariable=self._trd_unit_var,
                              width=12, bg="white", fg="#1a3a1a", font=_VAL_FONT)
        unit_entry.pack(anchor="w")
        tk.Label(unit_col, text="e.g. Squares, Sq Ft, Fix/Hr",
                 bg=_BG, fg="#7fb3d3", font=_LBL_FONT).pack(anchor="w")

        _sep()

        rate_col = _col("Base Rate ($)")
        rate_entry = tk.Entry(rate_col, textvariable=self._trd_rate_var,
                              width=10, bg="white", fg="#1a3a1a", font=_VAL_FONT)
        rate_entry.pack(anchor="w")
        tk.Label(rate_col, text="per unit, before severity",
                 bg=_BG, fg="#7fb3d3", font=_LBL_FONT).pack(anchor="w")

        # ── CRUD bar ────────────────────────────────────────────────────────
        crud = tk.Frame(z1, bg=_BG)
        crud.pack(fill="x", padx=10, pady=(0, 8))

        tk.Button(
            crud, text="SAVE", command=self._trd_save,
            bg="#1e8449", **{k: v for k, v in _BTN.items() if k not in ("bg",)},
        ).pack(side="left", padx=(0, 6))

        self._trd_del_btn = tk.Button(
            crud, text="DELETE", command=self._trd_delete,
            bg="#95a5a6", fg="#2f2f2f",
            relief="flat", font=_BTN["font"], padx=10, pady=4,
            state="disabled",
        )
        self._trd_del_btn.pack(side="left", padx=(0, 6))

        tk.Button(
            crud, text="CLEAR", command=self._trd_clear_form,
            bg="#566573", **{k: v for k, v in _BTN.items() if k not in ("bg",)},
        ).pack(side="left")

        tk.Label(crud, textvariable=self._trd_status_var,
                 bg=_BG, fg="#aab7c4", font=("Helvetica", 9)).pack(side="left", padx=(16, 0))

        self.bind_enter_navigation(
            [name_entry, unit_entry, rate_entry],
            on_submit=self._trd_save,
        )

        # ── Zone 3: existing trades ─────────────────────────────────────────
        z3 = tk.LabelFrame(
            shell,
            text="Zone 3 | Existing Trades",
            bg=_BG, fg=_LINE,
            font=("Helvetica", 11, "bold"),
        )
        z3.pack(fill="both", expand=True, padx=16, pady=(0, 10))

        cols     = ("name", "unit", "rate")
        heads    = ("Trade Name", "Unit Label", "Base Rate ($)")
        widths   = (200, 150, 120)

        tree_wrap = tk.Frame(z3, bg=_BG)
        tree_wrap.pack(fill="both", expand=True, padx=8, pady=6)

        self._trd_tree = ttk.Treeview(
            tree_wrap, columns=cols, show="headings",
            selectmode="browse", style="Est.Treeview",
        )
        for col, head, width in zip(cols, heads, widths):
            self._trd_tree.heading(col, text=head)
            self._trd_tree.column(col, width=width, minwidth=60, stretch=(col == "name"))
        self._trd_tree.pack(side="left", fill="both", expand=True)
        self._trd_tree.bind("<<TreeviewSelect>>", self._trd_on_select)

        vsb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self._trd_tree.yview)
        vsb.pack(side="right", fill="y")
        self._trd_tree.configure(yscrollcommand=vsb.set)

        self._trd_refresh_tree()

    # -------------------------------------------------- trades helpers / CRUD

    def _trd_save(self):
        name = self._trd_name_var.get().strip()
        unit = self._trd_unit_var.get().strip()
        rate_s = self._trd_rate_var.get().strip()

        if not name:
            self._trd_status_var.set("Trade name is required.")
            return
        if not unit:
            self._trd_status_var.set("Unit label is required.")
            return
        try:
            rate = float(rate_s)
            if rate <= 0:
                raise ValueError
        except ValueError:
            self._trd_status_var.set("Enter a positive base rate.")
            return

        try:
            conn = self._db()
            cur  = conn.cursor()
            if self._trd_edit_id is None:
                cur.execute(
                    "INSERT INTO q_trades (trade_name, unit_label, base_rate) VALUES (?,?,?)",
                    (name, unit, rate),
                )
                self._trd_status_var.set(f"Trade '{name}' added.")
            else:
                cur.execute(
                    "UPDATE q_trades SET trade_name=?, unit_label=?, base_rate=? WHERE trade_id=?",
                    (name, unit, rate, self._trd_edit_id),
                )
                self._trd_status_var.set(f"Trade '{name}' updated.")
            conn.commit()
            cur.close()
            conn.close()
        except Exception as e:
            self.log_error(f"_trd_save: {e}")
            try:
                conn.close()
            except Exception:
                pass
            if "UNIQUE" in str(e).upper():
                self._trd_status_var.set(f"'{name}' already exists.")
            else:
                self._trd_status_var.set("Save failed — see log.")
            return

        self._trd_clear_form()
        self._trd_refresh_tree()

    def _trd_delete(self):
        if self._trd_edit_id is None:
            return
        # Block deletion if estimates reference this trade.
        try:
            conn = self._db()
            cur  = conn.cursor()
            count = cur.execute(
                "SELECT COUNT(*) FROM est_estimates WHERE trade_id=?",
                (self._trd_edit_id,),
            ).fetchone()[0]
            cur.close()
            conn.close()
        except Exception as e:
            self.log_error(f"_trd_delete check: {e}")
            return

        if count > 0:
            messagebox.showwarning(
                "Cannot Delete",
                f"This trade has {count} estimate(s) on record.\n"
                "Delete or reassign those estimates first.",
            )
            return

        name = self._trd_name_var.get().strip()
        if not messagebox.askyesno("Confirm Delete", f"Delete trade '{name}'?"):
            return

        try:
            conn = self._db()
            cur  = conn.cursor()
            cur.execute("DELETE FROM q_trades WHERE trade_id=?", (self._trd_edit_id,))
            conn.commit()
            cur.close()
            conn.close()
        except Exception as e:
            self.log_error(f"_trd_delete: {e}")
            try:
                conn.close()
            except Exception:
                pass
            self._trd_status_var.set("Delete failed — see log.")
            return

        self._trd_clear_form()
        self._trd_refresh_tree()

    def _trd_clear_form(self):
        self._trd_edit_id = None
        self._trd_name_var.set("")
        self._trd_unit_var.set("")
        self._trd_rate_var.set("")
        self._trd_del_btn.config(state="disabled")
        if hasattr(self, "_trd_tree"):
            for iid in self._trd_tree.selection():
                self._trd_tree.selection_remove(iid)

    def _trd_on_select(self, _event=None):
        sel = self._trd_tree.selection()
        if not sel:
            return
        trade_id = self._trd_tree_map.get(sel[0])
        if trade_id is None:
            return
        try:
            conn = self._db()
            cur  = conn.cursor()
            row  = cur.execute(
                "SELECT trade_id, trade_name, unit_label, base_rate FROM q_trades WHERE trade_id=?",
                (trade_id,),
            ).fetchone()
            cur.close()
            conn.close()
        except Exception as e:
            self.log_error(f"_trd_on_select: {e}")
            return
        if not row:
            return
        self._trd_edit_id = row[0]
        self._trd_name_var.set(row[1])
        self._trd_unit_var.set(row[2])
        self._trd_rate_var.set(str(row[3]))
        self._trd_del_btn.config(state="normal")
        self._trd_status_var.set("Loaded for editing — Save to update.")

    def _trd_refresh_tree(self):
        if not hasattr(self, "_trd_tree"):
            return
        self._trd_tree.delete(*self._trd_tree.get_children())
        self._trd_tree_map.clear()
        try:
            conn = self._db()
            cur  = conn.cursor()
            rows = cur.execute(
                "SELECT trade_id, trade_name, unit_label, base_rate FROM q_trades ORDER BY trade_name"
            ).fetchall()
            cur.close()
            conn.close()
        except Exception as e:
            self.log_error(f"_trd_refresh_tree: {e}")
            return
        for trade_id, name, unit, rate in rows:
            iid = self._trd_tree.insert(
                "", "end",
                values=(name, unit, f"{rate:,.2f}"),
            )
            self._trd_tree_map[iid] = trade_id
