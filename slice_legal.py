import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime

_BG       = "#070b17"
_LINE     = "#1f5f8b"
_LBL_FG   = "#e0eaff"
_LBL_FONT = ("Helvetica", 8, "bold")
_VAL_FONT = ("Helvetica", 10)
_BTN      = dict(fg="white", relief="flat", font=("Helvetica", 9, "bold"),
                 padx=10, pady=4, cursor="hand2", activeforeground="white")

_DETAIL_VIEWS = ("PARTIES", "EVENTS", "DOCUMENTS", "TIME", "NOTES", "TASKS")

_TASK_PRIORITIES = ["High", "Medium", "Low"]
_TASK_STATUSES   = ["Open", "In Progress", "Completed", "On Hold"]


class LegalSlice:
    """
    Vertical-market slice: legal matter / case management.

    Core tables:
      q_case_types    q_case_status   leg_matters
    Sub-tables per matter:
      q_party_roles   q_event_types   q_doc_types
      leg_matter_parties  leg_events  leg_documents
      leg_time            leg_notes
    """

    # --------------------------------------------------------- nav hook

    def get_command_center_slice_buttons(self):
        return [("MATTERS", self.show_legal_matters_screen, "#1a5276")]

    # ================================================================== schema

    def _leg_ensure_schema(self):
        self.ensure_sqlite_record_maintenance_schema()
        conn = self._db()
        cur  = conn.cursor()
        cur.executescript("""
            CREATE TABLE IF NOT EXISTS q_case_types (
                type_id   INTEGER PRIMARY KEY AUTOINCREMENT,
                type_name TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS q_case_status (
                status_id   INTEGER PRIMARY KEY AUTOINCREMENT,
                status_name TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS leg_matters (
                matter_id     INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_user_id TEXT NOT NULL,
                type_id       INTEGER,
                peo_id        INTEGER,
                matter_number TEXT NOT NULL DEFAULT '',
                status_id     INTEGER,
                court_date    TEXT NOT NULL DEFAULT '',
                notes         TEXT NOT NULL DEFAULT '',
                created_at    TEXT NOT NULL,
                FOREIGN KEY (type_id)   REFERENCES q_case_types(type_id),
                FOREIGN KEY (status_id) REFERENCES q_case_status(status_id),
                FOREIGN KEY (peo_id)    REFERENCES peo(peo_id)
            );
            CREATE TABLE IF NOT EXISTS q_party_roles (
                role_id   INTEGER PRIMARY KEY AUTOINCREMENT,
                role_name TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS q_event_types (
                event_type_id INTEGER PRIMARY KEY AUTOINCREMENT,
                type_name     TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS q_doc_types (
                doc_type_id INTEGER PRIMARY KEY AUTOINCREMENT,
                type_name   TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS leg_matter_parties (
                party_id  INTEGER PRIMARY KEY AUTOINCREMENT,
                matter_id INTEGER NOT NULL,
                peo_id    INTEGER,
                role_id   INTEGER,
                notes     TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (matter_id) REFERENCES leg_matters(matter_id),
                FOREIGN KEY (peo_id)    REFERENCES peo(peo_id),
                FOREIGN KEY (role_id)   REFERENCES q_party_roles(role_id)
            );
            CREATE TABLE IF NOT EXISTS leg_events (
                event_id      INTEGER PRIMARY KEY AUTOINCREMENT,
                matter_id     INTEGER NOT NULL,
                event_type_id INTEGER,
                event_date    TEXT NOT NULL DEFAULT '',
                event_time    TEXT NOT NULL DEFAULT '',
                location      TEXT NOT NULL DEFAULT '',
                notes         TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (matter_id)     REFERENCES leg_matters(matter_id),
                FOREIGN KEY (event_type_id) REFERENCES q_event_types(event_type_id)
            );
            CREATE TABLE IF NOT EXISTS leg_documents (
                doc_id       INTEGER PRIMARY KEY AUTOINCREMENT,
                matter_id    INTEGER NOT NULL,
                doc_type_id  INTEGER,
                doc_name     TEXT NOT NULL DEFAULT '',
                date_filed   TEXT NOT NULL DEFAULT '',
                description  TEXT NOT NULL DEFAULT '',
                location_ref TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (matter_id)   REFERENCES leg_matters(matter_id),
                FOREIGN KEY (doc_type_id) REFERENCES q_doc_types(doc_type_id)
            );
            CREATE TABLE IF NOT EXISTS leg_time (
                time_id       INTEGER PRIMARY KEY AUTOINCREMENT,
                matter_id     INTEGER NOT NULL,
                owner_user_id TEXT NOT NULL,
                entry_date    TEXT NOT NULL DEFAULT '',
                hours         REAL NOT NULL DEFAULT 0.0,
                rate          REAL NOT NULL DEFAULT 0.0,
                description   TEXT NOT NULL DEFAULT '',
                billable      TEXT NOT NULL DEFAULT 'Yes',
                FOREIGN KEY (matter_id) REFERENCES leg_matters(matter_id)
            );
            CREATE TABLE IF NOT EXISTS leg_notes (
                note_id       INTEGER PRIMARY KEY AUTOINCREMENT,
                matter_id     INTEGER NOT NULL,
                owner_user_id TEXT NOT NULL,
                note_date     TEXT NOT NULL DEFAULT '',
                author        TEXT NOT NULL DEFAULT '',
                note_body     TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (matter_id) REFERENCES leg_matters(matter_id)
            );
            CREATE TABLE IF NOT EXISTS leg_matter_appointments (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                matter_id      INTEGER NOT NULL,
                planning_item_id INTEGER NOT NULL,
                FOREIGN KEY (matter_id)        REFERENCES leg_matters(matter_id),
                UNIQUE (matter_id, planning_item_id)
            );
            CREATE TABLE IF NOT EXISTS q_note_types (
                note_type_id INTEGER PRIMARY KEY AUTOINCREMENT,
                type_name    TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS leg_tasks (
                task_id            INTEGER PRIMARY KEY AUTOINCREMENT,
                matter_id          INTEGER NOT NULL,
                assigned_to_peo_id INTEGER,
                assigned_by        TEXT NOT NULL DEFAULT '',
                due_date           TEXT NOT NULL DEFAULT '',
                priority           TEXT NOT NULL DEFAULT 'Medium',
                task_status        TEXT NOT NULL DEFAULT 'Open',
                description        TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (matter_id)          REFERENCES leg_matters(matter_id),
                FOREIGN KEY (assigned_to_peo_id) REFERENCES peo(peo_id)
            );
        """)
        # Migrations
        for _migration_sql in (
            "ALTER TABLE leg_notes ADD COLUMN note_type_id INTEGER",
            "ALTER TABLE leg_matters ADD COLUMN attorney_peo_id INTEGER REFERENCES peo(peo_id)",
            "ALTER TABLE leg_matters ADD COLUMN paralegal_peo_id INTEGER REFERENCES peo(peo_id)",
        ):
            try:
                cur.execute(_migration_sql)
                conn.commit()
            except Exception:
                pass  # column already exists

        # Seed Attorney + Paralegal as peo Category qualifiers
        try:
            for _cat in ("Attorney", "Paralegal"):
                cur.execute(
                    "INSERT OR IGNORE INTO qualifiers (parent_table, qualifier_kind, qualifier_text)"
                    " VALUES ('peo','Category',?)", (_cat,))
            conn.commit()
        except Exception:
            pass

        _seed = [
            ("q_case_types",  "type_name",  ["Criminal","Civil","Family","Corporate","Real Estate"]),
            ("q_case_status",  "status_name",["Open","Pending","Closed","On Hold"]),
            ("q_party_roles",  "role_name",  ["Client","Opposing Party","Opposing Counsel",
                                              "Co-Counsel","Expert Witness","Judge","Witness"]),
            ("q_event_types",  "type_name",  ["Court Hearing","Deposition","Filing Deadline",
                                              "Statute of Limitations","Meeting","Other"]),
            ("q_doc_types",    "type_name",  [
                "Pleading", "Discovery", "Filing", "Contract", "Evidence",
                "Correspondence", "Court Order", "Settlement",
                "Retainer/Fee Agreement", "Medical Records",
                "Financial Records", "Witness Statement", "Expert Report", "Other",
            ]),
            ("q_note_types",   "type_name",  [
                "Attorney Work Product", "Client Communication",
                "Court Notes", "Opposing Counsel Notes",
                "Research Notes", "Billing Narrative", "General",
            ]),
        ]
        for table, col, values in _seed:
            for v in values:
                cur.execute(f"INSERT OR IGNORE INTO {table} ({col}) VALUES (?)", (v,))
        conn.commit()
        cur.close()
        conn.close()

    # -------------------------------------------------------------- helpers

    def _leg_qrows(self, sql, params=()):
        try:
            conn = self._db()
            cur  = conn.cursor()
            rows = cur.execute(sql, params).fetchall()
            cur.close(); conn.close()
            return rows
        except Exception as e:
            self.log_error(f"_leg_qrows: {e}")
            return []

    def _leg_load_types(self):
        return self._leg_qrows("SELECT type_id, type_name FROM q_case_types ORDER BY type_name")

    def _leg_load_statuses(self):
        return self._leg_qrows("SELECT status_id, status_name FROM q_case_status ORDER BY status_name")

    def _leg_load_clients(self):
        owner = self.get_active_owner_user()
        return self._leg_qrows(
            "SELECT peo_id, name FROM peo WHERE COALESCE(owner_user_id,'')=?"
            " AND TRIM(COALESCE(name,''))<>'' ORDER BY name COLLATE NOCASE",
            (owner,),
        )

    def _leg_load_employees_by_category(self, category):
        """Return (peo_id, name, email) for Employee peo records with the given category."""
        return self._leg_qrows(
            "SELECT p.peo_id, p.name, COALESCE(p.email,'') FROM peo p "
            "WHERE p.peo_type_id = ("
            "  SELECT qualifier_id FROM qualifiers"
            "  WHERE parent_table='peo' AND qualifier_kind='Type' AND qualifier_text='Employee' LIMIT 1"
            ") AND p.peo_cat_id = ("
            "  SELECT qualifier_id FROM qualifiers"
            "  WHERE parent_table='peo' AND qualifier_kind='Category' AND qualifier_text=? LIMIT 1"
            ") AND TRIM(COALESCE(p.name,''))<>'' ORDER BY p.name COLLATE NOCASE",
            (category,)
        )

    def _leg_cb(self, parent, var, values, width=14):
        cb = ttk.Combobox(parent, textvariable=var, values=values,
                          state="readonly", width=width, foreground="black")
        cb.pack(anchor="w")
        return cb

    def _leg_entry(self, parent, var, width=14):
        e = tk.Entry(parent, textvariable=var, width=width,
                     bg="white", fg="black", font=_VAL_FONT)
        e.pack(anchor="w")
        return e

    def _leg_datepick(self, parent, var, label="Pick"):
        tk.Button(parent, text=label,
                  command=lambda: self.open_calendar_popup(var, title="Select Date"),
                  bg="#1f5f8b", fg="white", relief="flat",
                  font=("Helvetica", 8, "bold"), padx=6, pady=2,
                  cursor="hand2").pack(anchor="w", pady=(2, 0))

    def _leg_col(self, row_frame, label):
        c = tk.Frame(row_frame, bg=_BG)
        c.pack(side="left", padx=(0, 10), anchor="n")
        tk.Label(c, text=label, bg=_BG, fg=_LBL_FG, font=_LBL_FONT).pack(anchor="w")
        return c

    def _leg_sep(self, row_frame):
        tk.Frame(row_frame, bg=_LINE, width=1).pack(side="left", fill="y", padx=(0, 10))

    def _leg_crud_bar(self, parent, save_cmd, delete_attr, clear_cmd, status_var, bar_attr=None):
        bar = tk.Frame(parent, bg=_BG)
        bar.pack(fill="x", padx=10, pady=(0, 8))
        if bar_attr:
            setattr(self, bar_attr, bar)
        tk.Button(bar, text="SAVE", command=save_cmd,
                  bg="#1e8449", **_BTN).pack(side="left", padx=(0, 6))
        del_btn = tk.Button(bar, text="DELETE", command=lambda: None,
                            bg="#95a5a6", fg="#2f2f2f", relief="flat",
                            font=_BTN["font"], padx=10, pady=4, state="disabled")
        del_btn.pack(side="left", padx=(0, 6))
        tk.Button(bar, text="CLEAR", command=clear_cmd,
                  bg="#566573", **_BTN).pack(side="left")
        tk.Label(bar, textvariable=status_var, bg=_BG,
                 fg="#aab7c4", font=("Helvetica", 9)).pack(side="left", padx=(16, 0))
        setattr(self, delete_attr, del_btn)
        return del_btn

    def _leg_treeview(self, parent, style_name, cols, heads, widths, stretch_col, select_cb):
        style = ttk.Style()
        style.configure(f"{style_name}.Treeview",
                        font=("Helvetica", 10), rowheight=22,
                        background="#0e1726", foreground="#e0eaff",
                        fieldbackground="#0e1726")
        style.configure(f"{style_name}.Treeview.Heading",
                        font=("Helvetica", 10, "bold"), foreground=_LINE)
        wrap = tk.Frame(parent, bg=_BG)
        wrap.pack(fill="both", expand=True, padx=8, pady=6)
        tree = ttk.Treeview(wrap, columns=cols, show="headings",
                            selectmode="browse", style=f"{style_name}.Treeview")
        for col, head, width in zip(cols, heads, widths):
            tree.heading(col, text=head)
            tree.column(col, width=width, minwidth=40, stretch=(col == stretch_col))
        tree.pack(side="left", fill="both", expand=True)
        tree.bind("<<TreeviewSelect>>", select_cb)
        vsb = ttk.Scrollbar(wrap, orient="vertical", command=tree.yview)
        vsb.pack(side="right", fill="y")
        hsb = ttk.Scrollbar(parent, orient="horizontal", command=tree.xview)
        hsb.pack(fill="x", padx=8, pady=(0, 4))
        tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        return tree

    # ================================================================ MATTERS

    def show_legal_matters_screen(self):
        if not self.prepare_screen():
            return
        self.current_screen_id = "LEGAL_MATTERS"
        self._leg_ensure_schema()

        self._leg_edit_id       = None
        self._leg_tree_map      = {}
        self._leg_type_map      = {}
        self._leg_status_map    = {}
        self._leg_client_map    = {}
        self._leg_attorney_map  = {}
        self._leg_paralegal_map = {}
        self._leg_attorney_email_map  = {}
        self._leg_paralegal_email_map = {}

        self._leg_type_var      = tk.StringVar()
        self._leg_client_var    = tk.StringVar()
        self._leg_matter_var    = tk.StringVar()
        self._leg_status_var    = tk.StringVar()
        self._leg_date_var      = tk.StringVar()
        self._leg_notes_var     = tk.StringVar()
        self._leg_attorney_var  = tk.StringVar()
        self._leg_paralegal_var = tk.StringVar()
        self._leg_status_bar    = tk.StringVar(value="Select a case type to begin.")

        types = self._leg_load_types()
        type_names = [r[1] for r in types]
        for r in types:
            self._leg_type_map[r[1]] = r[0]
        if type_names:
            self._leg_type_var.set(type_names[0])

        statuses = self._leg_load_statuses()
        status_names = [r[1] for r in statuses]
        for r in statuses:
            self._leg_status_map[r[1]] = r[0]
        if status_names:
            self._leg_status_var.set(status_names[0])

        clients = self._leg_load_clients()
        client_labels = [f"{r[1]} (#{r[0]})" for r in clients]
        for r in clients:
            self._leg_client_map[f"{r[1]} (#{r[0]})"] = r[0]

        attorneys = self._leg_load_employees_by_category("Attorney")
        attorney_labels = [f"{r[1]} (#{r[0]})" for r in attorneys]
        for r in attorneys:
            lbl = f"{r[1]} (#{r[0]})"
            self._leg_attorney_map[lbl] = r[0]
            self._leg_attorney_email_map[lbl] = r[2]

        paralegals = self._leg_load_employees_by_category("Paralegal")
        paralegal_labels = [f"{r[1]} (#{r[0]})" for r in paralegals]
        for r in paralegals:
            lbl = f"{r[1]} (#{r[0]})"
            self._leg_paralegal_map[lbl] = r[0]
            self._leg_paralegal_email_map[lbl] = r[2]

        shell = tk.Frame(self.root, bg=_BG)
        shell.pack(expand=True, fill="both")
        self.build_standard_action_header(shell, title_text="LEGAL MATTERS",
                                          show_return=True, show_logout=True)

        z1 = tk.LabelFrame(shell, text="Zone 1 | Matter Entry",
                           bg=_BG, fg=_LINE, font=("Helvetica", 11, "bold"),
                           highlightthickness=1, highlightbackground=_LINE)
        z1.pack(fill="x", padx=16, pady=(0, 6))

        fr = tk.Frame(z1, bg=_BG)
        fr.pack(fill="x", padx=10, pady=(8, 4))

        type_col = self._leg_col(fr, "Case Type")
        self._leg_cb(type_col, self._leg_type_var, type_names, width=14)
        self._leg_sep(fr)

        client_col = self._leg_col(fr, "Client")
        self._leg_cb(client_col, self._leg_client_var, client_labels, width=20)
        if not client_labels:
            tk.Label(client_col, text="(add contacts first)",
                     bg=_BG, fg="#7fb3d3", font=_LBL_FONT).pack(anchor="w")
        self._leg_sep(fr)

        matter_col = self._leg_col(fr, "Matter #")
        matter_entry = self._leg_entry(matter_col, self._leg_matter_var, width=14)
        self._leg_sep(fr)

        status_col = self._leg_col(fr, "Status")
        self._leg_cb(status_col, self._leg_status_var, status_names, width=10)
        self._leg_sep(fr)

        date_col = self._leg_col(fr, "Court Date")
        date_entry = self._leg_entry(date_col, self._leg_date_var, width=12)
        self._leg_datepick(date_col, self._leg_date_var)
        self._leg_sep(fr)

        notes_col = self._leg_col(fr, "Notes")
        notes_entry = self._leg_entry(notes_col, self._leg_notes_var, width=22)

        # Row 2: Attorney + Paralegal
        fr2 = tk.Frame(z1, bg=_BG)
        fr2.pack(fill="x", padx=10, pady=(0, 6))

        atty_col = self._leg_col(fr2, "Attorney")
        self._leg_cb(atty_col, self._leg_attorney_var, attorney_labels, width=20)
        atty_email_btn = tk.Button(
            atty_col, text="EMAIL",
            command=lambda: self._send_email_to_address(
                self._leg_attorney_email_map.get(self._leg_attorney_var.get().strip(), "")),
            bg="#1f5f8b", fg="white", relief="flat",
            font=("Helvetica", 8, "bold"), padx=6, pady=2, cursor="hand2")
        atty_email_btn.pack(anchor="w", pady=(2, 0))
        self._leg_sep(fr2)

        para_col = self._leg_col(fr2, "Paralegal")
        self._leg_cb(para_col, self._leg_paralegal_var, paralegal_labels, width=20)
        para_email_btn = tk.Button(
            para_col, text="EMAIL",
            command=lambda: self._send_email_to_address(
                self._leg_paralegal_email_map.get(self._leg_paralegal_var.get().strip(), "")),
            bg="#1f5f8b", fg="white", relief="flat",
            font=("Helvetica", 8, "bold"), padx=6, pady=2, cursor="hand2")
        para_email_btn.pack(anchor="w", pady=(2, 0))

        crud = tk.Frame(z1, bg=_BG)
        crud.pack(fill="x", padx=10, pady=(0, 8))
        tk.Button(crud, text="SAVE", command=self._leg_save,
                  bg="#1e8449", **_BTN).pack(side="left", padx=(0, 6))
        self._leg_del_btn = tk.Button(
            crud, text="DELETE", command=self._leg_delete,
            bg="#95a5a6", fg="#2f2f2f", relief="flat",
            font=_BTN["font"], padx=10, pady=4, state="disabled")
        self._leg_del_btn.pack(side="left", padx=(0, 6))
        tk.Button(crud, text="CLEAR", command=self._leg_clear_form,
                  bg="#566573", **_BTN).pack(side="left")
        self._leg_open_btn = tk.Button(
            crud, text="OPEN MATTER ▶",
            command=lambda: self._leg_open_matter(),
            bg="#17618a", **_BTN, state="disabled")
        self._leg_open_btn.pack(side="left", padx=(12, 0))
        tk.Label(crud, textvariable=self._leg_status_bar,
                 bg=_BG, fg="#aab7c4", font=("Helvetica", 9)).pack(side="left", padx=(16, 0))

        self.bind_enter_navigation([matter_entry, date_entry, notes_entry],
                                   on_submit=self._leg_save)

        z3 = tk.LabelFrame(shell, text="Zone 3 | Existing Matters",
                           bg=_BG, fg=_LINE, font=("Helvetica", 11, "bold"))
        z3.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        self._leg_tree = self._leg_treeview(
            z3, "LegMatters",
            ("type","client","matter","status","court_date","attorney","paralegal"),
            ("Case Type","Client","Matter #","Status","Court Date","Attorney","Paralegal"),
            (100, 160, 90, 80, 90, 140, 140), "client", self._leg_on_select,
        )
        self._leg_refresh_tree()

    def _leg_open_matter(self):
        if self._leg_edit_id is None:
            return
        self.show_matter_detail_screen(self._leg_edit_id)

    def _leg_save(self):
        type_name    = self._leg_type_var.get().strip()
        client_key   = self._leg_client_var.get().strip()
        matter_num   = self._leg_matter_var.get().strip()
        status_name  = self._leg_status_var.get().strip()
        court_date   = self._leg_date_var.get().strip()
        notes        = self._leg_notes_var.get().strip()
        attorney_key = self._leg_attorney_var.get().strip()
        paralegal_key= self._leg_paralegal_var.get().strip()
        if not type_name:
            self._leg_status_bar.set("Select a case type."); return
        if not matter_num:
            self._leg_status_bar.set("Matter number is required."); return
        type_id        = self._leg_type_map.get(type_name)
        status_id      = self._leg_status_map.get(status_name)
        peo_id         = self._leg_client_map.get(client_key) if client_key else None
        attorney_id    = self._leg_attorney_map.get(attorney_key) if attorney_key else None
        paralegal_id   = self._leg_paralegal_map.get(paralegal_key) if paralegal_key else None
        owner          = self.get_active_owner_user()
        now            = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            if self._leg_edit_id is None:
                cur.execute(
                    "INSERT INTO leg_matters (owner_user_id,type_id,peo_id,matter_number,"
                    "status_id,court_date,notes,attorney_peo_id,paralegal_peo_id,created_at)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (owner,type_id,peo_id,matter_num,status_id,court_date,notes,
                     attorney_id,paralegal_id,now))
                self._leg_status_bar.set(f"Saved — {matter_num}")
            else:
                cur.execute(
                    "UPDATE leg_matters SET type_id=?,peo_id=?,matter_number=?,"
                    "status_id=?,court_date=?,notes=?,attorney_peo_id=?,paralegal_peo_id=?"
                    " WHERE matter_id=? AND owner_user_id=?",
                    (type_id,peo_id,matter_num,status_id,court_date,notes,
                     attorney_id,paralegal_id,self._leg_edit_id,owner))
                self._leg_status_bar.set(f"Updated — {matter_num}")
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_leg_save: {e}")
            try: conn.close()
            except Exception: pass
            self._leg_status_bar.set("Save failed."); return
        self._leg_clear_form()
        self._leg_refresh_tree()

    def _leg_delete(self):
        if self._leg_edit_id is None: return
        if not messagebox.askyesno("Confirm Delete", "Delete this matter and all its sub-records?"): return
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            for tbl in ("leg_matter_parties","leg_events","leg_documents","leg_time",
                        "leg_notes","leg_tasks","leg_matter_appointments"):
                cur.execute(f"DELETE FROM {tbl} WHERE matter_id=?", (self._leg_edit_id,))
            cur.execute("DELETE FROM leg_matters WHERE matter_id=? AND owner_user_id=?",
                        (self._leg_edit_id, self.get_active_owner_user()))
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_leg_delete: {e}")
            try: conn.close()
            except Exception: pass
            self._leg_status_bar.set("Delete failed."); return
        self._leg_clear_form()
        self._leg_refresh_tree()

    def _leg_clear_form(self):
        self._leg_edit_id = None
        self._leg_client_var.set(""); self._leg_matter_var.set("")
        self._leg_date_var.set(""); self._leg_notes_var.set("")
        self._leg_attorney_var.set(""); self._leg_paralegal_var.set("")
        self._leg_del_btn.config(state="disabled")
        self._leg_open_btn.config(state="disabled")
        if hasattr(self, "_leg_tree"):
            for iid in self._leg_tree.selection():
                self._leg_tree.selection_remove(iid)

    def _leg_on_select(self, _event=None):
        sel = self._leg_tree.selection()
        if not sel: return
        matter_id = self._leg_tree_map.get(sel[0])
        if matter_id is None: return
        rows = self._leg_qrows(
            "SELECT m.matter_id,t.type_name,p.name,m.peo_id,m.matter_number,"
            "s.status_name,m.court_date,m.notes,m.attorney_peo_id,m.paralegal_peo_id,"
            "atty.name,para.name "
            "FROM leg_matters m "
            "LEFT JOIN q_case_types t  ON t.type_id=m.type_id "
            "LEFT JOIN q_case_status s ON s.status_id=m.status_id "
            "LEFT JOIN peo p           ON p.peo_id=m.peo_id "
            "LEFT JOIN peo atty        ON atty.peo_id=m.attorney_peo_id "
            "LEFT JOIN peo para        ON para.peo_id=m.paralegal_peo_id "
            "WHERE m.matter_id=?", (matter_id,))
        if not rows: return
        row = rows[0]
        self._leg_edit_id = row[0]
        if row[1]: self._leg_type_var.set(row[1])
        if row[2] and row[3]:
            key = f"{row[2]} (#{row[3]})"
            if key in self._leg_client_map: self._leg_client_var.set(key)
        self._leg_matter_var.set(row[4] or "")
        if row[5]: self._leg_status_var.set(row[5])
        self._leg_date_var.set(row[6] or "")
        self._leg_notes_var.set(row[7] or "")
        if row[8] and row[10]:
            key = f"{row[10]} (#{row[8]})"
            if key in self._leg_attorney_map: self._leg_attorney_var.set(key)
        if row[9] and row[11]:
            key = f"{row[11]} (#{row[9]})"
            if key in self._leg_paralegal_map: self._leg_paralegal_var.set(key)
        self._leg_del_btn.config(state="normal")
        self._leg_open_btn.config(state="normal")
        self._leg_status_bar.set("Loaded — Save to update or OPEN MATTER for sub-records.")

    def _leg_refresh_tree(self):
        if not hasattr(self, "_leg_tree"): return
        self._leg_tree.delete(*self._leg_tree.get_children())
        self._leg_tree_map.clear()
        owner = self.get_active_owner_user()
        rows = self._leg_qrows(
            "SELECT m.matter_id,t.type_name,COALESCE(p.name,'—'),"
            "m.matter_number,s.status_name,m.court_date,"
            "COALESCE(atty.name,'—'),COALESCE(para.name,'—') "
            "FROM leg_matters m "
            "LEFT JOIN q_case_types t  ON t.type_id=m.type_id "
            "LEFT JOIN q_case_status s ON s.status_id=m.status_id "
            "LEFT JOIN peo p           ON p.peo_id=m.peo_id "
            "LEFT JOIN peo atty        ON atty.peo_id=m.attorney_peo_id "
            "LEFT JOIN peo para        ON para.peo_id=m.paralegal_peo_id "
            "WHERE m.owner_user_id=? ORDER BY m.matter_id DESC", (owner,))
        for row in rows:
            matter_id,type_name,client,matter_num,status,court_date,attorney,paralegal = row
            iid = self._leg_tree.insert("","end",
                values=(type_name or "—",client,matter_num,status or "—",
                        court_date or "",attorney,paralegal))
            self._leg_tree_map[iid] = matter_id

    # ============================================================ MATTER DETAIL

    def show_matter_detail_screen(self, matter_id):
        if not self.prepare_screen():
            return
        self.current_screen_id = "LEGAL_MATTER_DETAIL"
        self._legd_matter_id   = matter_id
        self._legd_active_view = "PARTIES"
        self._legd_edit_id     = None

        # Look up matter summary for header
        rows = self._leg_qrows(
            "SELECT m.matter_number,t.type_name,COALESCE(p.name,'—'),s.status_name "
            "FROM leg_matters m "
            "LEFT JOIN q_case_types t  ON t.type_id=m.type_id "
            "LEFT JOIN q_case_status s ON s.status_id=m.status_id "
            "LEFT JOIN peo p           ON p.peo_id=m.peo_id "
            "WHERE m.matter_id=?", (matter_id,))
        matter_num, case_type, client, status = (rows[0] if rows
                                                  else ("?","?","?","?"))

        shell = tk.Frame(self.root, bg=_BG)
        shell.pack(expand=True, fill="both")
        self._legd_shell = shell

        self.build_standard_action_header(shell, title_text="MATTER DETAIL",
                                          show_return=True, show_logout=True)

        # Matter summary + back
        hdr = tk.Frame(shell, bg="#0e1726", padx=12, pady=6)
        hdr.pack(fill="x", padx=16, pady=(0, 4))
        tk.Button(hdr, text="← ALL MATTERS", command=self.show_legal_matters_screen,
                  bg="#2c3e50", **_BTN).pack(side="left", padx=(0, 16))
        tk.Label(hdr, text=f"Matter: {matter_num}  |  {case_type}  |  {client}  |  {status}",
                 bg="#0e1726", fg="#f4c26b", font=("Helvetica", 11, "bold")).pack(side="left")

        # Sub-nav
        nav = tk.Frame(shell, bg=_BG)
        nav.pack(fill="x", padx=16, pady=(0, 4))
        self._legd_nav_btns = {}
        for view in _DETAIL_VIEWS:
            btn = tk.Button(nav, text=view,
                            command=lambda v=view: self._legd_switch_view(v),
                            bg="#17618a", fg="white", relief="flat",
                            font=("Helvetica", 9, "bold"), padx=12, pady=4,
                            cursor="hand2", activeforeground="white",
                            activebackground="#1f8aaa")
            btn.pack(side="left", padx=(0, 4))
            self._legd_nav_btns[view] = btn

        # Content area (swapped on view change)
        self._legd_content = tk.Frame(shell, bg=_BG)
        self._legd_content.pack(fill="both", expand=True)

        self._legd_switch_view("PARTIES")

    def _legd_switch_view(self, view_name):
        self._legd_active_view = view_name
        self._legd_edit_id = None
        for v, btn in self._legd_nav_btns.items():
            btn.config(bg="#1a5276" if v == view_name else "#17618a")
        for w in self._legd_content.winfo_children():
            w.destroy()
        {
            "PARTIES":   self._legd_build_parties,
            "EVENTS":    self._legd_build_events,
            "DOCUMENTS": self._legd_build_documents,
            "TIME":      self._legd_build_time,
            "NOTES":     self._legd_build_notes,
            "TASKS":     self._legd_build_tasks,
        }[view_name](self._legd_content)

    # -------------------------------------------------- PARTIES sub-view

    def _legd_build_parties(self, parent):
        self._legd_p_person_var = tk.StringVar()
        self._legd_p_role_var   = tk.StringVar()
        self._legd_p_notes_var  = tk.StringVar()
        self._legd_p_status_var = tk.StringVar(value="Select a role to begin.")

        roles    = self._leg_qrows("SELECT role_id, role_name FROM q_party_roles ORDER BY role_name")
        role_map = {r[1]: r[0] for r in roles}
        self._legd_p_role_map = role_map
        if roles: self._legd_p_role_var.set(roles[0][1])

        clients     = self._leg_load_clients()
        client_lbls = [f"{r[1]} (#{r[0]})" for r in clients]
        self._legd_p_client_map = {f"{r[1]} (#{r[0]})": r[0] for r in clients}

        z1 = tk.LabelFrame(parent, text="Zone 1 | Party Entry",
                           bg=_BG, fg=_LINE, font=("Helvetica", 10, "bold"))
        z1.pack(fill="x", padx=8, pady=(0, 4))
        fr = tk.Frame(z1, bg=_BG); fr.pack(fill="x", padx=8, pady=(6, 4))

        self._leg_cb(self._leg_col(fr, "Role"),   self._legd_p_role_var,
                     list(role_map.keys()), width=14)
        self._leg_sep(fr)
        self._leg_cb(self._leg_col(fr, "Person"), self._legd_p_person_var,
                     client_lbls, width=20)
        self._leg_sep(fr)
        self._leg_entry(self._leg_col(fr, "Notes"), self._legd_p_notes_var, width=24)

        self._leg_crud_bar(z1, self._legd_p_save, "_legd_p_del_btn",
                           self._legd_p_clear, self._legd_p_status_var,
                           bar_attr="_legd_p_crud_bar")
        self._legd_p_del_btn.config(command=self._legd_p_delete)
        self._legd_p_email_btn = tk.Button(
            self._legd_p_crud_bar, text="EMAIL PARTY",
            command=self._legd_p_email,
            bg="#1f5f8b", fg="white", relief="flat",
            font=("Helvetica", 9, "bold"), padx=10, pady=4,
            cursor="hand2", activeforeground="white", state="disabled")
        self._legd_p_email_btn.pack(side="left", padx=(6, 0))

        z3 = tk.LabelFrame(parent, text="Zone 3 | Parties",
                           bg=_BG, fg=_LINE, font=("Helvetica", 10, "bold"))
        z3.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        self._legd_p_tree = self._leg_treeview(
            z3, "LegParties",
            ("role","person","notes"), ("Role","Person","Notes"),
            (120, 200, 260), "person", self._legd_p_on_select)
        self._legd_p_refresh()

    def _legd_p_save(self):
        role_name  = self._legd_p_role_var.get().strip()
        client_key = self._legd_p_person_var.get().strip()
        notes      = self._legd_p_notes_var.get().strip()
        if not role_name:
            self._legd_p_status_var.set("Select a role."); return
        role_id = self._legd_p_role_map.get(role_name)
        peo_id  = self._legd_p_client_map.get(client_key) if client_key else None
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            if self._legd_edit_id is None:
                cur.execute(
                    "INSERT INTO leg_matter_parties (matter_id,peo_id,role_id,notes) VALUES (?,?,?,?)",
                    (self._legd_matter_id, peo_id, role_id, notes))
                self._legd_p_status_var.set("Party added.")
            else:
                cur.execute(
                    "UPDATE leg_matter_parties SET peo_id=?,role_id=?,notes=? WHERE party_id=?",
                    (peo_id, role_id, notes, self._legd_edit_id))
                self._legd_p_status_var.set("Party updated.")
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_legd_p_save: {e}")
            try: conn.close()
            except Exception: pass
            self._legd_p_status_var.set("Save failed."); return
        self._legd_p_clear(); self._legd_p_refresh()

    def _legd_p_delete(self):
        if self._legd_edit_id is None: return
        if not messagebox.askyesno("Confirm", "Remove this party?"): return
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            cur.execute("DELETE FROM leg_matter_parties WHERE party_id=?", (self._legd_edit_id,))
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_legd_p_delete: {e}")
            try: conn.close()
            except Exception: pass
            return
        self._legd_p_clear(); self._legd_p_refresh()

    def _legd_p_email(self):
        addr = str(getattr(self, "_legd_p_selected_email", "") or "").strip()
        if not addr:
            from tkinter import messagebox as _mb
            _mb.showwarning("No Email", "This party has no email address on file.")
            return
        self._send_email_to_address(addr)

    def _legd_p_clear(self):
        self._legd_edit_id = None
        self._legd_p_selected_email = ""
        self._legd_p_person_var.set(""); self._legd_p_notes_var.set("")
        self._legd_p_del_btn.config(state="disabled")
        if hasattr(self, "_legd_p_email_btn"):
            self._legd_p_email_btn.config(state="disabled")

    def _legd_p_on_select(self, _e=None):
        sel = self._legd_p_tree.selection()
        if not sel: return
        pid = getattr(self, "_legd_p_tree_map", {}).get(sel[0])
        if pid is None: return
        rows = self._leg_qrows(
            "SELECT lp.party_id,r.role_name,p.name,lp.peo_id,lp.notes,COALESCE(p.email,'') "
            "FROM leg_matter_parties lp "
            "LEFT JOIN q_party_roles r ON r.role_id=lp.role_id "
            "LEFT JOIN peo p ON p.peo_id=lp.peo_id "
            "WHERE lp.party_id=?", (pid,))
        if not rows: return
        row = rows[0]
        self._legd_edit_id = row[0]
        if row[1]: self._legd_p_role_var.set(row[1])
        if row[2] and row[3]:
            key = f"{row[2]} (#{row[3]})"
            if key in self._legd_p_client_map: self._legd_p_person_var.set(key)
        self._legd_p_notes_var.set(row[4] or "")
        self._legd_p_selected_email = row[5]
        self._legd_p_del_btn.config(state="normal")
        if hasattr(self, "_legd_p_email_btn"):
            self._legd_p_email_btn.config(state="normal" if row[5] else "disabled")
        self._legd_p_status_var.set("Loaded for editing.")

    def _legd_p_refresh(self):
        if not hasattr(self, "_legd_p_tree"): return
        self._legd_p_tree_map = {}
        self._legd_p_tree.delete(*self._legd_p_tree.get_children())
        rows = self._leg_qrows(
            "SELECT lp.party_id,r.role_name,COALESCE(p.name,'—'),lp.notes "
            "FROM leg_matter_parties lp "
            "LEFT JOIN q_party_roles r ON r.role_id=lp.role_id "
            "LEFT JOIN peo p ON p.peo_id=lp.peo_id "
            "WHERE lp.matter_id=? ORDER BY r.role_name,p.name", (self._legd_matter_id,))
        for row in rows:
            iid = self._legd_p_tree.insert("","end", values=(row[1] or "—", row[2], row[3] or ""))
            self._legd_p_tree_map[iid] = row[0]

    # -------------------------------------------------- EVENTS sub-view

    def _legd_build_events(self, parent):
        self._legd_e_type_var     = tk.StringVar()
        self._legd_e_date_var     = tk.StringVar()
        self._legd_e_time_var     = tk.StringVar()
        self._legd_e_loc_var      = tk.StringVar()
        self._legd_e_notes_var    = tk.StringVar()
        self._legd_e_status_var   = tk.StringVar(value="Select an event type.")

        etypes    = self._leg_qrows("SELECT event_type_id,type_name FROM q_event_types ORDER BY type_name")
        self._legd_e_type_map = {r[1]: r[0] for r in etypes}
        if etypes: self._legd_e_type_var.set(etypes[0][1])

        z1 = tk.LabelFrame(parent, text="Zone 1 | Event Entry",
                           bg=_BG, fg=_LINE, font=("Helvetica", 10, "bold"))
        z1.pack(fill="x", padx=8, pady=(0, 4))
        fr = tk.Frame(z1, bg=_BG); fr.pack(fill="x", padx=8, pady=(6, 4))

        self._leg_cb(self._leg_col(fr, "Event Type"), self._legd_e_type_var,
                     list(self._legd_e_type_map.keys()), width=16)
        self._leg_sep(fr)

        date_col = self._leg_col(fr, "Date")
        self._leg_entry(date_col, self._legd_e_date_var, width=12)
        self._leg_datepick(date_col, self._legd_e_date_var)
        self._leg_sep(fr)

        self._leg_entry(self._leg_col(fr, "Time (HH:MM)"), self._legd_e_time_var, width=8)
        self._leg_sep(fr)
        self._leg_entry(self._leg_col(fr, "Location"), self._legd_e_loc_var, width=18)
        self._leg_sep(fr)
        self._leg_entry(self._leg_col(fr, "Notes"), self._legd_e_notes_var, width=20)

        self._leg_crud_bar(z1, self._legd_e_save, "_legd_e_del_btn",
                           self._legd_e_clear, self._legd_e_status_var)
        self._legd_e_del_btn.config(command=self._legd_e_delete)

        z3 = tk.LabelFrame(parent, text="Zone 3 | Events",
                           bg=_BG, fg=_LINE, font=("Helvetica", 10, "bold"))
        z3.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        self._legd_e_tree = self._leg_treeview(
            z3, "LegEvents",
            ("type","date","time","location","notes"),
            ("Type","Date","Time","Location","Notes"),
            (130, 90, 70, 140, 160), "location", self._legd_e_on_select)
        self._legd_e_tree_map = {}
        self._legd_e_refresh()

    def _legd_e_save(self):
        type_name = self._legd_e_type_var.get().strip()
        if not type_name:
            self._legd_e_status_var.set("Select an event type."); return
        type_id = self._legd_e_type_map.get(type_name)
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            vals = (self._legd_matter_id, type_id,
                    self._legd_e_date_var.get().strip(),
                    self._legd_e_time_var.get().strip(),
                    self._legd_e_loc_var.get().strip(),
                    self._legd_e_notes_var.get().strip())
            if self._legd_edit_id is None:
                cur.execute("INSERT INTO leg_events (matter_id,event_type_id,event_date,"
                            "event_time,location,notes) VALUES (?,?,?,?,?,?)", vals)
                self._legd_e_status_var.set("Event added.")
            else:
                cur.execute("UPDATE leg_events SET event_type_id=?,event_date=?,event_time=?,"
                            "location=?,notes=? WHERE event_id=?",
                            (type_id,) + vals[2:] + (self._legd_edit_id,))
                self._legd_e_status_var.set("Event updated.")
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_legd_e_save: {e}")
            try: conn.close()
            except Exception: pass
            self._legd_e_status_var.set("Save failed."); return
        self._legd_e_clear(); self._legd_e_refresh()

    def _legd_e_delete(self):
        if self._legd_edit_id is None: return
        if not messagebox.askyesno("Confirm", "Delete this event?"): return
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            cur.execute("DELETE FROM leg_events WHERE event_id=?", (self._legd_edit_id,))
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_legd_e_delete: {e}")
            try: conn.close()
            except Exception: pass
            return
        self._legd_e_clear(); self._legd_e_refresh()

    def _legd_e_clear(self):
        self._legd_edit_id = None
        for v in (self._legd_e_date_var, self._legd_e_time_var,
                  self._legd_e_loc_var, self._legd_e_notes_var):
            v.set("")
        self._legd_e_del_btn.config(state="disabled")

    def _legd_e_on_select(self, _e=None):
        sel = self._legd_e_tree.selection()
        if not sel: return
        eid = self._legd_e_tree_map.get(sel[0])
        if eid is None: return
        rows = self._leg_qrows(
            "SELECT e.event_id,t.type_name,e.event_date,e.event_time,e.location,e.notes "
            "FROM leg_events e LEFT JOIN q_event_types t ON t.event_type_id=e.event_type_id "
            "WHERE e.event_id=?", (eid,))
        if not rows: return
        row = rows[0]
        self._legd_edit_id = row[0]
        if row[1]: self._legd_e_type_var.set(row[1])
        self._legd_e_date_var.set(row[2] or "")
        self._legd_e_time_var.set(row[3] or "")
        self._legd_e_loc_var.set(row[4] or "")
        self._legd_e_notes_var.set(row[5] or "")
        self._legd_e_del_btn.config(state="normal")
        self._legd_e_status_var.set("Loaded for editing.")

    def _legd_e_refresh(self):
        if not hasattr(self, "_legd_e_tree"): return
        self._legd_e_tree_map = {}
        self._legd_e_tree.delete(*self._legd_e_tree.get_children())
        rows = self._leg_qrows(
            "SELECT e.event_id,t.type_name,e.event_date,e.event_time,e.location,e.notes "
            "FROM leg_events e LEFT JOIN q_event_types t ON t.event_type_id=e.event_type_id "
            "WHERE e.matter_id=? ORDER BY e.event_date DESC,e.event_time", (self._legd_matter_id,))
        for row in rows:
            iid = self._legd_e_tree.insert("","end",
                values=(row[1] or "—", row[2] or "", row[3] or "", row[4] or "", row[5] or ""))
            self._legd_e_tree_map[iid] = row[0]

    # -------------------------------------------------- DOCUMENTS sub-view

    def _legd_build_documents(self, parent):
        self._legd_d_type_var   = tk.StringVar()
        self._legd_d_name_var   = tk.StringVar()
        self._legd_d_date_var   = tk.StringVar()
        self._legd_d_desc_var   = tk.StringVar()
        self._legd_d_loc_var    = tk.StringVar()
        self._legd_d_status_var = tk.StringVar(value="Select a document type.")

        dtypes    = self._leg_qrows("SELECT doc_type_id,type_name FROM q_doc_types ORDER BY type_name")
        self._legd_d_type_map = {r[1]: r[0] for r in dtypes}
        if dtypes: self._legd_d_type_var.set(dtypes[0][1])

        z1 = tk.LabelFrame(parent, text="Zone 1 | Document Entry",
                           bg=_BG, fg=_LINE, font=("Helvetica", 10, "bold"))
        z1.pack(fill="x", padx=8, pady=(0, 4))
        fr = tk.Frame(z1, bg=_BG); fr.pack(fill="x", padx=8, pady=(6, 4))

        self._leg_cb(self._leg_col(fr, "Doc Type"), self._legd_d_type_var,
                     list(self._legd_d_type_map.keys()), width=14)
        self._leg_sep(fr)
        self._leg_entry(self._leg_col(fr, "Document Name"), self._legd_d_name_var, width=20)
        self._leg_sep(fr)
        date_col = self._leg_col(fr, "Date Filed")
        self._leg_entry(date_col, self._legd_d_date_var, width=12)
        self._leg_datepick(date_col, self._legd_d_date_var)
        self._leg_sep(fr)
        self._leg_entry(self._leg_col(fr, "Location/Path"), self._legd_d_loc_var, width=18)
        self._leg_sep(fr)
        self._leg_entry(self._leg_col(fr, "Description"), self._legd_d_desc_var, width=22)

        self._leg_crud_bar(z1, self._legd_d_save, "_legd_d_del_btn",
                           self._legd_d_clear, self._legd_d_status_var)
        self._legd_d_del_btn.config(command=self._legd_d_delete)

        z3 = tk.LabelFrame(parent, text="Zone 3 | Documents",
                           bg=_BG, fg=_LINE, font=("Helvetica", 10, "bold"))
        z3.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        self._legd_d_tree = self._leg_treeview(
            z3, "LegDocs",
            ("type","name","date","location","desc"),
            ("Type","Document Name","Date Filed","Location","Description"),
            (100, 180, 90, 140, 160), "name", self._legd_d_on_select)
        self._legd_d_tree_map = {}
        self._legd_d_refresh()

    def _legd_d_save(self):
        type_name = self._legd_d_type_var.get().strip()
        doc_name  = self._legd_d_name_var.get().strip()
        if not type_name:
            self._legd_d_status_var.set("Select a document type."); return
        if not doc_name:
            self._legd_d_status_var.set("Document name is required."); return
        type_id = self._legd_d_type_map.get(type_name)
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            vals = (self._legd_matter_id, type_id, doc_name,
                    self._legd_d_date_var.get().strip(),
                    self._legd_d_desc_var.get().strip(),
                    self._legd_d_loc_var.get().strip())
            if self._legd_edit_id is None:
                cur.execute("INSERT INTO leg_documents (matter_id,doc_type_id,doc_name,"
                            "date_filed,description,location_ref) VALUES (?,?,?,?,?,?)", vals)
                self._legd_d_status_var.set("Document added.")
            else:
                cur.execute("UPDATE leg_documents SET doc_type_id=?,doc_name=?,date_filed=?,"
                            "description=?,location_ref=? WHERE doc_id=?",
                            (type_id,) + vals[2:] + (self._legd_edit_id,))
                self._legd_d_status_var.set("Document updated.")
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_legd_d_save: {e}")
            try: conn.close()
            except Exception: pass
            self._legd_d_status_var.set("Save failed."); return
        self._legd_d_clear(); self._legd_d_refresh()

    def _legd_d_delete(self):
        if self._legd_edit_id is None: return
        if not messagebox.askyesno("Confirm", "Delete this document record?"): return
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            cur.execute("DELETE FROM leg_documents WHERE doc_id=?", (self._legd_edit_id,))
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_legd_d_delete: {e}")
            try: conn.close()
            except Exception: pass
            return
        self._legd_d_clear(); self._legd_d_refresh()

    def _legd_d_clear(self):
        self._legd_edit_id = None
        for v in (self._legd_d_name_var, self._legd_d_date_var,
                  self._legd_d_desc_var, self._legd_d_loc_var):
            v.set("")
        self._legd_d_del_btn.config(state="disabled")

    def _legd_d_on_select(self, _e=None):
        sel = self._legd_d_tree.selection()
        if not sel: return
        did = self._legd_d_tree_map.get(sel[0])
        if did is None: return
        rows = self._leg_qrows(
            "SELECT d.doc_id,t.type_name,d.doc_name,d.date_filed,d.description,d.location_ref "
            "FROM leg_documents d LEFT JOIN q_doc_types t ON t.doc_type_id=d.doc_type_id "
            "WHERE d.doc_id=?", (did,))
        if not rows: return
        row = rows[0]
        self._legd_edit_id = row[0]
        if row[1]: self._legd_d_type_var.set(row[1])
        self._legd_d_name_var.set(row[2] or "")
        self._legd_d_date_var.set(row[3] or "")
        self._legd_d_desc_var.set(row[4] or "")
        self._legd_d_loc_var.set(row[5] or "")
        self._legd_d_del_btn.config(state="normal")
        self._legd_d_status_var.set("Loaded for editing.")

    def _legd_d_refresh(self):
        if not hasattr(self, "_legd_d_tree"): return
        self._legd_d_tree_map = {}
        self._legd_d_tree.delete(*self._legd_d_tree.get_children())
        rows = self._leg_qrows(
            "SELECT d.doc_id,t.type_name,d.doc_name,d.date_filed,d.location_ref,d.description "
            "FROM leg_documents d LEFT JOIN q_doc_types t ON t.doc_type_id=d.doc_type_id "
            "WHERE d.matter_id=? ORDER BY d.date_filed DESC,d.doc_name", (self._legd_matter_id,))
        for row in rows:
            iid = self._legd_d_tree.insert("","end",
                values=(row[1] or "—", row[2] or "", row[3] or "",
                        row[4] or "", row[5] or ""))
            self._legd_d_tree_map[iid] = row[0]

    # -------------------------------------------------- TIME sub-view

    def _legd_build_time(self, parent):
        self._legd_t_date_var     = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d"))
        self._legd_t_hours_var    = tk.StringVar()
        self._legd_t_rate_var     = tk.StringVar(value="0.00")
        self._legd_t_bill_var     = tk.StringVar(value="Yes")
        self._legd_t_desc_var     = tk.StringVar()
        self._legd_t_status_var   = tk.StringVar(value="Enter hours and description.")

        z1 = tk.LabelFrame(parent, text="Zone 1 | Time Entry",
                           bg=_BG, fg=_LINE, font=("Helvetica", 10, "bold"))
        z1.pack(fill="x", padx=8, pady=(0, 4))
        fr = tk.Frame(z1, bg=_BG); fr.pack(fill="x", padx=8, pady=(6, 4))

        date_col = self._leg_col(fr, "Date")
        self._leg_entry(date_col, self._legd_t_date_var, width=12)
        self._leg_datepick(date_col, self._legd_t_date_var)
        self._leg_sep(fr)
        self._leg_entry(self._leg_col(fr, "Hours"), self._legd_t_hours_var, width=8)
        self._leg_sep(fr)
        self._leg_entry(self._leg_col(fr, "Rate ($/hr)"), self._legd_t_rate_var, width=8)
        self._leg_sep(fr)
        self._leg_cb(self._leg_col(fr, "Billable"), self._legd_t_bill_var,
                     ["Yes", "No"], width=6)
        self._leg_sep(fr)
        self._leg_entry(self._leg_col(fr, "Description"), self._legd_t_desc_var, width=28)

        self._leg_crud_bar(z1, self._legd_t_save, "_legd_t_del_btn",
                           self._legd_t_clear, self._legd_t_status_var)
        self._legd_t_del_btn.config(command=self._legd_t_delete)

        z3 = tk.LabelFrame(parent, text="Zone 3 | Time Entries",
                           bg=_BG, fg=_LINE, font=("Helvetica", 10, "bold"))
        z3.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        self._legd_t_tree = self._leg_treeview(
            z3, "LegTime",
            ("date","hours","rate","bill","total","desc"),
            ("Date","Hours","Rate","Billable","Total","Description"),
            (90, 60, 70, 70, 80, 200), "desc", self._legd_t_on_select)
        self._legd_t_tree_map = {}
        self._legd_t_refresh()

    def _legd_t_save(self):
        hours_s = self._legd_t_hours_var.get().strip()
        rate_s  = self._legd_t_rate_var.get().strip()
        if not hours_s:
            self._legd_t_status_var.set("Enter hours."); return
        try:
            hours = float(hours_s)
            rate  = float(rate_s or "0")
        except ValueError:
            self._legd_t_status_var.set("Hours and rate must be numbers."); return
        owner = self.get_active_owner_user()
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            vals = (self._legd_matter_id, owner,
                    self._legd_t_date_var.get().strip(), hours, rate,
                    self._legd_t_desc_var.get().strip(),
                    self._legd_t_bill_var.get().strip())
            if self._legd_edit_id is None:
                cur.execute("INSERT INTO leg_time (matter_id,owner_user_id,entry_date,"
                            "hours,rate,description,billable) VALUES (?,?,?,?,?,?,?)", vals)
                self._legd_t_status_var.set(f"Added — {hours:.2f} hrs @ ${rate:.2f}")
            else:
                cur.execute("UPDATE leg_time SET entry_date=?,hours=?,rate=?,"
                            "description=?,billable=? WHERE time_id=?",
                            vals[2:] + (self._legd_edit_id,))
                self._legd_t_status_var.set("Updated.")
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_legd_t_save: {e}")
            try: conn.close()
            except Exception: pass
            self._legd_t_status_var.set("Save failed."); return
        self._legd_t_clear(); self._legd_t_refresh()

    def _legd_t_delete(self):
        if self._legd_edit_id is None: return
        if not messagebox.askyesno("Confirm", "Delete this time entry?"): return
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            cur.execute("DELETE FROM leg_time WHERE time_id=?", (self._legd_edit_id,))
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_legd_t_delete: {e}")
            try: conn.close()
            except Exception: pass
            return
        self._legd_t_clear(); self._legd_t_refresh()

    def _legd_t_clear(self):
        self._legd_edit_id = None
        self._legd_t_hours_var.set("")
        self._legd_t_desc_var.set("")
        self._legd_t_del_btn.config(state="disabled")

    def _legd_t_on_select(self, _e=None):
        sel = self._legd_t_tree.selection()
        if not sel: return
        tid = self._legd_t_tree_map.get(sel[0])
        if tid is None: return
        rows = self._leg_qrows(
            "SELECT time_id,entry_date,hours,rate,description,billable "
            "FROM leg_time WHERE time_id=?", (tid,))
        if not rows: return
        row = rows[0]
        self._legd_edit_id = row[0]
        self._legd_t_date_var.set(row[1] or "")
        self._legd_t_hours_var.set(str(row[2]))
        self._legd_t_rate_var.set(str(row[3]))
        self._legd_t_desc_var.set(row[4] or "")
        self._legd_t_bill_var.set(row[5] or "Yes")
        self._legd_t_del_btn.config(state="normal")
        self._legd_t_status_var.set("Loaded for editing.")

    def _legd_t_refresh(self):
        if not hasattr(self, "_legd_t_tree"): return
        self._legd_t_tree_map = {}
        self._legd_t_tree.delete(*self._legd_t_tree.get_children())
        rows = self._leg_qrows(
            "SELECT time_id,entry_date,hours,rate,billable,description "
            "FROM leg_time WHERE matter_id=? ORDER BY entry_date DESC", (self._legd_matter_id,))
        total_hrs = 0.0
        for row in rows:
            hrs = float(row[2] or 0)
            rate = float(row[3] or 0)
            total_hrs += hrs
            iid = self._legd_t_tree.insert("","end",
                values=(row[1] or "", f"{hrs:.2f}", f"${rate:.2f}",
                        row[4] or "Yes", f"${hrs*rate:,.2f}", row[5] or ""))
            self._legd_t_tree_map[iid] = row[0]
        if rows:
            self._legd_t_status_var.set(f"Total hours on matter: {total_hrs:.2f}")

    # -------------------------------------------------- NOTES sub-view

    def _legd_build_notes(self, parent):
        self._legd_n_type_var   = tk.StringVar(value="General")
        self._legd_n_date_var   = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d"))
        self._legd_n_author_var = tk.StringVar(value=str(getattr(self, "session_user", "") or ""))
        self._legd_n_body_var   = tk.StringVar()
        self._legd_n_status_var = tk.StringVar(value="Select a note type to begin.")

        note_types    = self._leg_qrows("SELECT note_type_id, type_name FROM q_note_types ORDER BY type_name")
        self._legd_n_type_map = {r[1]: r[0] for r in note_types}
        type_names    = [r[1] for r in note_types]

        z1 = tk.LabelFrame(parent, text="Zone 1 | Note Entry",
                           bg=_BG, fg=_LINE, font=("Helvetica", 10, "bold"))
        z1.pack(fill="x", padx=8, pady=(0, 4))
        fr = tk.Frame(z1, bg=_BG); fr.pack(fill="x", padx=8, pady=(6, 4))

        # Note Type — first field per convention
        self._leg_cb(self._leg_col(fr, "Note Type"), self._legd_n_type_var,
                     type_names, width=20)
        self._leg_sep(fr)

        date_col = self._leg_col(fr, "Date")
        self._leg_entry(date_col, self._legd_n_date_var, width=12)
        self._leg_datepick(date_col, self._legd_n_date_var)
        self._leg_sep(fr)
        self._leg_entry(self._leg_col(fr, "Author"), self._legd_n_author_var, width=16)
        self._leg_sep(fr)
        note_col = self._leg_col(fr, "Note")
        note_entry = self._leg_entry(note_col, self._legd_n_body_var, width=38)

        self._leg_crud_bar(z1, self._legd_n_save, "_legd_n_del_btn",
                           self._legd_n_clear, self._legd_n_status_var)
        self._legd_n_del_btn.config(command=self._legd_n_delete)

        self.bind_enter_navigation([note_entry], on_submit=self._legd_n_save)

        z3 = tk.LabelFrame(parent, text="Zone 3 | Notes",
                           bg=_BG, fg=_LINE, font=("Helvetica", 10, "bold"))
        z3.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        self._legd_n_tree = self._leg_treeview(
            z3, "LegNotes",
            ("type","date","author","note"),
            ("Note Type","Date","Author","Note"),
            (160, 90, 110, 320), "note", self._legd_n_on_select)
        self._legd_n_tree_map = {}
        self._legd_n_refresh()

    def _legd_n_save(self):
        note_body  = self._legd_n_body_var.get().strip()
        type_name  = self._legd_n_type_var.get().strip()
        if not note_body:
            self._legd_n_status_var.set("Note body is required."); return
        note_type_id = self._legd_n_type_map.get(type_name)
        owner = self.get_active_owner_user()
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            vals = (self._legd_matter_id, owner,
                    self._legd_n_date_var.get().strip(),
                    self._legd_n_author_var.get().strip(),
                    note_body, note_type_id)
            if self._legd_edit_id is None:
                cur.execute("INSERT INTO leg_notes (matter_id,owner_user_id,note_date,"
                            "author,note_body,note_type_id) VALUES (?,?,?,?,?,?)", vals)
                self._legd_n_status_var.set(f"Note added — {type_name}.")
            else:
                cur.execute("UPDATE leg_notes SET note_date=?,author=?,note_body=?,"
                            "note_type_id=? WHERE note_id=?",
                            vals[2:] + (self._legd_edit_id,))
                self._legd_n_status_var.set("Note updated.")
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_legd_n_save: {e}")
            try: conn.close()
            except Exception: pass
            self._legd_n_status_var.set("Save failed."); return
        self._legd_n_clear(); self._legd_n_refresh()

    def _legd_n_delete(self):
        if self._legd_edit_id is None: return
        if not messagebox.askyesno("Confirm", "Delete this note?"): return
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            cur.execute("DELETE FROM leg_notes WHERE note_id=?", (self._legd_edit_id,))
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_legd_n_delete: {e}")
            try: conn.close()
            except Exception: pass
            return
        self._legd_n_clear(); self._legd_n_refresh()

    def _legd_n_clear(self):
        self._legd_edit_id = None
        self._legd_n_type_var.set("General")
        self._legd_n_body_var.set("")
        self._legd_n_del_btn.config(state="disabled")

    def _legd_n_on_select(self, _e=None):
        sel = self._legd_n_tree.selection()
        if not sel: return
        nid = self._legd_n_tree_map.get(sel[0])
        if nid is None: return
        rows = self._leg_qrows(
            "SELECT n.note_id, n.note_date, n.author, n.note_body, "
            "COALESCE(t.type_name,'General') "
            "FROM leg_notes n "
            "LEFT JOIN q_note_types t ON t.note_type_id=n.note_type_id "
            "WHERE n.note_id=?", (nid,))
        if not rows: return
        row = rows[0]
        self._legd_edit_id = row[0]
        self._legd_n_date_var.set(row[1] or "")
        self._legd_n_author_var.set(row[2] or "")
        self._legd_n_body_var.set(row[3] or "")
        if row[4]: self._legd_n_type_var.set(row[4])
        self._legd_n_del_btn.config(state="normal")
        self._legd_n_status_var.set("Loaded for editing.")

    def _legd_n_refresh(self):
        if not hasattr(self, "_legd_n_tree"): return
        self._legd_n_tree_map = {}
        self._legd_n_tree.delete(*self._legd_n_tree.get_children())
        rows = self._leg_qrows(
            "SELECT n.note_id, COALESCE(t.type_name,'General'), "
            "n.note_date, n.author, n.note_body "
            "FROM leg_notes n "
            "LEFT JOIN q_note_types t ON t.note_type_id=n.note_type_id "
            "WHERE n.matter_id=? ORDER BY n.note_date DESC, n.note_id DESC",
            (self._legd_matter_id,))
        for row in rows:
            body_preview = (row[4] or "")[:80]
            iid = self._legd_n_tree.insert("","end",
                values=(row[1], row[2] or "", row[3] or "", body_preview))
            self._legd_n_tree_map[iid] = row[0]

    # -------------------------------------------------- TASKS sub-view

    def _legd_build_tasks(self, parent):
        self._legd_tk_assignee_var = tk.StringVar()
        self._legd_tk_priority_var = tk.StringVar(value="Medium")
        self._legd_tk_status_var   = tk.StringVar(value="Open")
        self._legd_tk_due_var      = tk.StringVar()
        self._legd_tk_desc_var     = tk.StringVar()
        self._legd_tk_status_bar   = tk.StringVar(value="Assign a task to a paralegal.")

        # Build assignee list from peo table
        clients     = self._leg_load_clients()
        client_lbls = [f"{r[1]} (#{r[0]})" for r in clients]
        self._legd_tk_client_map = {f"{r[1]} (#{r[0]})": r[0] for r in clients}

        assigned_by = str(getattr(self, "session_user", "") or "")

        z1 = tk.LabelFrame(parent, text="Zone 1 | Task Assignment",
                           bg=_BG, fg=_LINE, font=("Helvetica", 10, "bold"))
        z1.pack(fill="x", padx=8, pady=(0, 4))
        fr = tk.Frame(z1, bg=_BG); fr.pack(fill="x", padx=8, pady=(6, 4))

        # Assign To (paralegal from peo)
        assignee_col = self._leg_col(fr, "Assign To (Paralegal)")
        self._leg_cb(assignee_col, self._legd_tk_assignee_var, client_lbls, width=20)
        if not client_lbls:
            tk.Label(assignee_col, text="(add contacts first)",
                     bg=_BG, fg="#7fb3d3", font=_LBL_FONT).pack(anchor="w")
        self._leg_sep(fr)

        # Priority
        self._leg_cb(self._leg_col(fr, "Priority"), self._legd_tk_priority_var,
                     _TASK_PRIORITIES, width=8)
        self._leg_sep(fr)

        # Status
        self._leg_cb(self._leg_col(fr, "Status"), self._legd_tk_status_var,
                     _TASK_STATUSES, width=10)
        self._leg_sep(fr)

        # Due Date
        due_col = self._leg_col(fr, "Due Date")
        self._leg_entry(due_col, self._legd_tk_due_var, width=12)
        self._leg_datepick(due_col, self._legd_tk_due_var)
        self._leg_sep(fr)

        # Description
        desc_entry = self._leg_entry(
            self._leg_col(fr, "Description"), self._legd_tk_desc_var, width=30)

        # Assigned-by label (read-only, shows current user)
        by_col = self._leg_col(fr, "Assigned By")
        tk.Label(by_col, text=assigned_by or "—",
                 bg=_BG, fg="#7fb3d3", font=_VAL_FONT).pack(anchor="w")

        self._leg_crud_bar(z1, self._legd_tk_save, "_legd_tk_del_btn",
                           self._legd_tk_clear, self._legd_tk_status_bar)
        self._legd_tk_del_btn.config(command=self._legd_tk_delete)

        self.bind_enter_navigation([desc_entry], on_submit=self._legd_tk_save)

        z3 = tk.LabelFrame(parent, text="Zone 3 | Tasks",
                           bg=_BG, fg=_LINE, font=("Helvetica", 10, "bold"))
        z3.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        self._legd_tk_tree = self._leg_treeview(
            z3, "LegTasks",
            ("assignee","priority","status","due","assigned_by","desc"),
            ("Assigned To","Priority","Status","Due Date","Assigned By","Description"),
            (160, 70, 90, 90, 100, 240), "desc", self._legd_tk_on_select)
        self._legd_tk_tree_map = {}
        self._legd_tk_refresh()

    def _legd_tk_save(self):
        assignee_key = self._legd_tk_assignee_var.get().strip()
        desc         = self._legd_tk_desc_var.get().strip()
        if not desc:
            self._legd_tk_status_bar.set("Description is required."); return
        peo_id      = self._legd_tk_client_map.get(assignee_key) if assignee_key else None
        assigned_by = str(getattr(self, "session_user", "") or "")
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            vals = (self._legd_matter_id, peo_id, assigned_by,
                    self._legd_tk_due_var.get().strip(),
                    self._legd_tk_priority_var.get().strip(),
                    self._legd_tk_status_var.get().strip(),
                    desc)
            if self._legd_edit_id is None:
                cur.execute(
                    "INSERT INTO leg_tasks (matter_id,assigned_to_peo_id,assigned_by,"
                    "due_date,priority,task_status,description) VALUES (?,?,?,?,?,?,?)", vals)
                self._legd_tk_status_bar.set("Task assigned.")
            else:
                cur.execute(
                    "UPDATE leg_tasks SET assigned_to_peo_id=?,assigned_by=?,due_date=?,"
                    "priority=?,task_status=?,description=? WHERE task_id=?",
                    vals[1:] + (self._legd_edit_id,))
                self._legd_tk_status_bar.set("Task updated.")
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_legd_tk_save: {e}")
            try: conn.close()
            except Exception: pass
            self._legd_tk_status_bar.set("Save failed."); return
        self._legd_tk_clear(); self._legd_tk_refresh()

    def _legd_tk_delete(self):
        if self._legd_edit_id is None: return
        if not messagebox.askyesno("Confirm", "Delete this task?"): return
        conn = None
        try:
            conn = self._db(); cur = conn.cursor()
            cur.execute("DELETE FROM leg_tasks WHERE task_id=?", (self._legd_edit_id,))
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            self.log_error(f"_legd_tk_delete: {e}")
            try: conn.close()
            except Exception: pass
            return
        self._legd_tk_clear(); self._legd_tk_refresh()

    def _legd_tk_clear(self):
        self._legd_edit_id = None
        self._legd_tk_assignee_var.set("")
        self._legd_tk_priority_var.set("Medium")
        self._legd_tk_status_var.set("Open")
        self._legd_tk_due_var.set("")
        self._legd_tk_desc_var.set("")
        self._legd_tk_del_btn.config(state="disabled")

    def _legd_tk_on_select(self, _e=None):
        sel = self._legd_tk_tree.selection()
        if not sel: return
        tid = self._legd_tk_tree_map.get(sel[0])
        if tid is None: return
        rows = self._leg_qrows(
            "SELECT t.task_id,p.name,t.assigned_to_peo_id,t.assigned_by,"
            "t.due_date,t.priority,t.task_status,t.description "
            "FROM leg_tasks t LEFT JOIN peo p ON p.peo_id=t.assigned_to_peo_id "
            "WHERE t.task_id=?", (tid,))
        if not rows: return
        row = rows[0]
        self._legd_edit_id = row[0]
        if row[1] and row[2]:
            key = f"{row[1]} (#{row[2]})"
            if key in self._legd_tk_client_map:
                self._legd_tk_assignee_var.set(key)
        self._legd_tk_due_var.set(row[4] or "")
        if row[5]: self._legd_tk_priority_var.set(row[5])
        if row[6]: self._legd_tk_status_var.set(row[6])
        self._legd_tk_desc_var.set(row[7] or "")
        self._legd_tk_del_btn.config(state="normal")
        self._legd_tk_status_bar.set("Loaded for editing.")

    def _legd_tk_refresh(self):
        if not hasattr(self, "_legd_tk_tree"): return
        self._legd_tk_tree_map = {}
        self._legd_tk_tree.delete(*self._legd_tk_tree.get_children())
        rows = self._leg_qrows(
            "SELECT t.task_id,COALESCE(p.name,'Unassigned'),t.priority,"
            "t.task_status,t.due_date,t.assigned_by,t.description "
            "FROM leg_tasks t LEFT JOIN peo p ON p.peo_id=t.assigned_to_peo_id "
            "WHERE t.matter_id=? "
            "ORDER BY CASE t.priority WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END,"
            "t.due_date ASC", (self._legd_matter_id,))
        for row in rows:
            iid = self._legd_tk_tree.insert("","end",
                values=(row[1], row[2] or "", row[3] or "", row[4] or "",
                        row[5] or "", row[6] or ""))
            self._legd_tk_tree_map[iid] = row[0]

    # ========================================= scheduler type overrides

    def get_scheduler_type_options(self):
        """Append 'Case' to the standard type list."""
        base = super().get_scheduler_type_options()
        if "Case" not in base:
            base = list(base) + ["Case"]
        return base

    def on_scheduler_type_change(self, *args):
        """Intercept 'Case' selection; delegate everything else to core."""
        current = str(getattr(self, "quick_type_var",
                               __import__("tkinter").StringVar()).get() or "").strip()
        if current == "Case":
            self._leg_show_case_picker()
            return
        super().on_scheduler_type_change(*args)

    def _leg_show_case_picker(self):
        """Popup listing all active matters; selecting one opens the detail screen."""
        self._leg_ensure_schema()
        owner = self.get_active_owner_user()
        matters = self._leg_qrows(
            "SELECT m.matter_id, m.matter_number, COALESCE(t.type_name,'—'), "
            "COALESCE(p.name,'—'), COALESCE(s.status_name,'—') "
            "FROM leg_matters m "
            "LEFT JOIN q_case_types  t ON t.type_id=m.type_id "
            "LEFT JOIN q_case_status s ON s.status_id=m.status_id "
            "LEFT JOIN peo           p ON p.peo_id=m.peo_id "
            "WHERE m.owner_user_id=? "
            "ORDER BY m.matter_number COLLATE NOCASE",
            (owner,),
        )

        popup = __import__("tkinter").Toplevel(self.root)
        popup.title("Select Case")
        popup.configure(bg="#0e1726")
        popup.geometry("700x420+100+100")
        popup.transient(self.root)
        popup.grab_set()

        import tkinter as tk
        import tkinter.ttk as ttk

        tk.Label(popup, text="Select a Case to open",
                 bg="#0e1726", fg="#f4c26b",
                 font=("Helvetica", 13, "bold")).pack(anchor="w", padx=16, pady=(12, 4))
        tk.Label(popup, text="Double-click or select and press Open.",
                 bg="#0e1726", fg="#9bd1ff",
                 font=("Helvetica", 9)).pack(anchor="w", padx=16, pady=(0, 8))

        frame = tk.Frame(popup, bg="#0e1726")
        frame.pack(fill="both", expand=True, padx=16, pady=(0, 8))

        cols   = ("matter", "type", "client", "status")
        heads  = ("Matter #", "Case Type", "Client", "Status")
        widths = (120, 120, 200, 100)

        style = ttk.Style()
        style.configure("CasePicker.Treeview",
                        font=("Helvetica", 10), rowheight=24,
                        background="#0e1726", foreground="#e0eaff",
                        fieldbackground="#0e1726")
        style.configure("CasePicker.Treeview.Heading",
                        font=("Helvetica", 10, "bold"), foreground=_LINE)

        tree = ttk.Treeview(frame, columns=cols, show="headings",
                            selectmode="browse", style="CasePicker.Treeview")
        for col, head, width in zip(cols, heads, widths):
            tree.heading(col, text=head)
            tree.column(col, width=width, minwidth=40, stretch=(col == "client"))
        tree.pack(side="left", fill="both", expand=True)

        vsb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        vsb.pack(side="right", fill="y")
        tree.configure(yscrollcommand=vsb.set)

        tree_map = {}
        for matter_id, mnum, mtype, client, status in matters:
            iid = tree.insert("", "end", values=(mnum, mtype, client, status))
            tree_map[iid] = matter_id

        def open_selected():
            sel = tree.selection()
            if not sel:
                return
            matter_id = tree_map.get(sel[0])
            if matter_id:
                popup.destroy()
                self.show_matter_detail_screen(matter_id)

        tree.bind("<Double-1>", lambda _e: open_selected())

        btn_row = tk.Frame(popup, bg="#0e1726")
        btn_row.pack(fill="x", padx=16, pady=(0, 12))
        tk.Button(btn_row, text="OPEN CASE", command=open_selected,
                  bg="#1a5276", fg="white", relief="flat",
                  font=("Helvetica", 10, "bold"), padx=14, pady=5,
                  cursor="hand2").pack(side="left")
        tk.Button(btn_row, text="Cancel", command=popup.destroy,
                  bg="#566573", fg="white", relief="flat",
                  font=("Helvetica", 10, "bold"), padx=14, pady=5,
                  cursor="hand2").pack(side="left", padx=(8, 0))

        if matters:
            first = tree.get_children()[0]
            tree.selection_set(first)
            tree.focus(first)

    # ============================================ scheduler matter hooks

    def build_scheduler_matter_panel(self, parent):
        """Inject a Matter selector row into the appointment scheduler form."""
        self._leg_ensure_schema()
        owner = self.get_active_owner_user()
        matters = self._leg_qrows(
            "SELECT m.matter_id, m.matter_number, COALESCE(t.type_name,''), "
            "COALESCE(p.name,'—') "
            "FROM leg_matters m "
            "LEFT JOIN q_case_types t  ON t.type_id=m.type_id "
            "LEFT JOIN peo p           ON p.peo_id=m.peo_id "
            "WHERE m.owner_user_id=? AND m.status_id NOT IN ("
            "  SELECT status_id FROM q_case_status WHERE status_name IN ('Closed','On Hold')"
            ") ORDER BY m.matter_number COLLATE NOCASE",
            (owner,),
        )
        self._sched_matter_map = {}
        labels = []
        for mid, mnum, mtype, client in matters:
            label = f"{mnum} — {mtype} | {client}"
            labels.append(label)
            self._sched_matter_map[label] = mid

        self._sched_matter_var = tk.StringVar(value="")
        row = tk.Frame(parent, bg="#0a1220")
        row.pack(fill="x", padx=10, pady=2)
        import tkinter.ttk as _ttk
        tk.Label(row, text="Matter:", bg="#0a1220", fg="#9bd1ff",
                 font=("Helvetica", 10)).pack(side="left", padx=(0, 4))
        cb = _ttk.Combobox(row, textvariable=self._sched_matter_var,
                           values=labels, state="readonly", width=36,
                           foreground="black")
        cb.pack(side="left")
        if labels:
            cb.set("")  # blank until user picks

    def on_scheduler_appointment_saved(self, planning_item_id):
        """Link the saved appointment to the selected matter."""
        if not planning_item_id:
            return
        matter_label = str(getattr(self, "_sched_matter_var",
                                   __import__("tkinter").StringVar()).get() or "").strip()
        matter_id = getattr(self, "_sched_matter_map", {}).get(matter_label)
        if not matter_id:
            return
        conn = None
        try:
            conn = self._db()
            cur  = conn.cursor()
            cur.execute(
                "INSERT OR IGNORE INTO leg_matter_appointments "
                "(matter_id, planning_item_id) VALUES (?,?)",
                (matter_id, planning_item_id),
            )
            conn.commit()
            cur.close()
            conn.close()
            # Reset selector for next entry
            self._sched_matter_var.set("")
        except Exception as e:
            self.log_error(f"on_scheduler_appointment_saved: {e}")
            try: conn.close()
            except Exception: pass

    # ============================================================ COMMAND CENTER

    def show_appointment_scheduler(self):
        """Legal-specific command center: Today's Agenda + Cases."""
        if not self.prepare_screen():
            return
        self.current_screen_id = "LEGAL_COMMAND_CENTER"
        self._leg_ensure_schema()

        shell = tk.Frame(self.root, bg=_BG)
        shell.pack(expand=True, fill="both")
        self.build_standard_action_header(shell, title_text="PI PARALEGAL ASSISTANT",
                                          show_return=False, show_logout=True)

        # Bottom action bar
        bottom = tk.Frame(shell, bg=_BG)
        bottom.pack(side="bottom", fill="x", padx=16, pady=(0, 10))
        tk.Button(bottom, text="MATTERS", command=self.show_legal_matters_screen,
                  bg="#1a5276", fg="white", relief="flat",
                  font=("Helvetica", 10, "bold"), padx=12, pady=5).pack(side="left", padx=(0, 6))
        tk.Button(bottom, text="RECORD MAINTENANCE", command=self.show_record_maintenance,
                  bg="#1f5f8b", fg="white", relief="flat",
                  font=("Helvetica", 10, "bold"), padx=12, pady=5).pack(side="left", padx=(0, 6))
        tk.Button(bottom, text="REFRESH", command=self._legal_cc_refresh,
                  bg="#0ea5e9", fg="white", relief="flat",
                  font=("Helvetica", 10, "bold"), padx=12, pady=5).pack(side="left", padx=(0, 6))
        tk.Button(bottom, text="LOGOUT", command=self.logout,
                  bg="#c0392b", fg="white", relief="flat",
                  font=("Helvetica", 10, "bold"), padx=12, pady=5).pack(side="right")

        body = tk.Frame(shell, bg=_BG)
        body.pack(fill="both", expand=True, padx=16, pady=(0, 6))

        # ---- New Case button strip ----
        new_case_bar = tk.Frame(body, bg=_BG)
        new_case_bar.pack(fill="x", pady=(0, 8))
        tk.Button(
            new_case_bar, text="+ NEW CASE",
            command=self._legal_cc_new_case,
            bg="#1e8449", fg="white", relief="flat",
            font=("Helvetica", 11, "bold"), padx=18, pady=6,
            cursor="hand2", activebackground="#27ae60", activeforeground="white",
        ).pack(side="left")

        # ---- Zone 1: Today's Agenda ----
        z1 = tk.LabelFrame(body, text="Zone 1 | Today's Agenda",
                           bg=_BG, fg=_LINE, font=("Helvetica", 11, "bold"))
        z1.pack(fill="x", pady=(0, 8))

        agenda_style = ttk.Style()
        agenda_style.configure("LegalAgenda.Treeview", font=("Helvetica", 10), rowheight=22,
                               background="#0e1726", foreground="#e0eaff", fieldbackground="#0e1726")
        agenda_style.configure("LegalAgenda.Treeview.Heading",
                               font=("Helvetica", 10, "bold"), foreground=_LINE)

        agenda_wrap = tk.Frame(z1, bg=_BG)
        agenda_wrap.pack(fill="both", expand=True, padx=8, pady=6)
        self._legal_cc_agenda_tree = ttk.Treeview(
            agenda_wrap,
            columns=("time", "type", "matter", "title", "location"),
            show="headings", selectmode="browse",
            style="LegalAgenda.Treeview", height=5,
        )
        for col, head, width in (
            ("time",     "Time",     70),
            ("type",     "Type",    100),
            ("matter",   "Matter",  100),
            ("title",    "Title",   220),
            ("location", "Location",180),
        ):
            self._legal_cc_agenda_tree.heading(col, text=head)
            self._legal_cc_agenda_tree.column(col, width=width, minwidth=40,
                                               stretch=(col == "title"))
        self._legal_cc_agenda_tree.pack(side="left", fill="both", expand=True)
        ttk.Scrollbar(agenda_wrap, orient="vertical",
                      command=self._legal_cc_agenda_tree.yview).pack(side="right", fill="y")
        self._legal_cc_agenda_tree.bind("<Double-Button-1>", self._legal_cc_agenda_open)

        # ---- Zone 2: Cases ----
        z2 = tk.LabelFrame(body, text="Zone 2 | Cases",
                           bg=_BG, fg=_LINE, font=("Helvetica", 11, "bold"))
        z2.pack(fill="both", expand=True)

        cases_style = ttk.Style()
        cases_style.configure("LegalCases.Treeview", font=("Helvetica", 10), rowheight=22,
                              background="#0e1726", foreground="#e0eaff", fieldbackground="#0e1726")
        cases_style.configure("LegalCases.Treeview.Heading",
                              font=("Helvetica", 10, "bold"), foreground=_LINE)

        cases_wrap = tk.Frame(z2, bg=_BG)
        cases_wrap.pack(fill="both", expand=True, padx=8, pady=6)
        self._legal_cc_cases_tree = ttk.Treeview(
            cases_wrap,
            columns=("matter", "type", "client", "attorney", "paralegal", "status", "court_date"),
            show="headings", selectmode="browse",
            style="LegalCases.Treeview",
        )
        for col, head, width in (
            ("matter",     "Matter #",   90),
            ("type",       "Case Type", 100),
            ("client",     "Client",    160),
            ("attorney",   "Attorney",  140),
            ("paralegal",  "Paralegal", 140),
            ("status",     "Status",     80),
            ("court_date", "Court Date", 90),
        ):
            self._legal_cc_cases_tree.heading(col, text=head)
            self._legal_cc_cases_tree.column(col, width=width, minwidth=40,
                                              stretch=(col == "client"))
        self._legal_cc_cases_tree.pack(side="left", fill="both", expand=True)
        vsb2 = ttk.Scrollbar(cases_wrap, orient="vertical",
                              command=self._legal_cc_cases_tree.yview)
        vsb2.pack(side="right", fill="y")
        hsb2 = ttk.Scrollbar(z2, orient="horizontal",
                              command=self._legal_cc_cases_tree.xview)
        hsb2.pack(fill="x", padx=8, pady=(0, 4))
        self._legal_cc_cases_tree.configure(yscrollcommand=vsb2.set, xscrollcommand=hsb2.set)
        self._legal_cc_cases_tree.bind("<Double-Button-1>", self._legal_cc_case_open)

        self._legal_cc_tree_map = {}
        self._legal_cc_refresh()

    def _legal_cc_new_case(self):
        self.show_legal_matters_screen()

    def _legal_cc_refresh(self):
        self._legal_cc_load_agenda()
        self._legal_cc_load_cases()

    def _legal_cc_load_agenda(self):
        if not hasattr(self, "_legal_cc_agenda_tree"):
            return
        tree = self._legal_cc_agenda_tree
        tree.delete(*tree.get_children())
        today = datetime.now().strftime("%Y-%m-%d")
        owner = self.get_active_owner_user()

        # Case events for today (from leg_events)
        event_rows = self._leg_qrows(
            "SELECT e.event_time, et.type_name, m.matter_number, e.notes, e.location "
            "FROM leg_events e "
            "JOIN leg_matters m ON m.matter_id = e.matter_id "
            "LEFT JOIN q_event_types et ON et.event_type_id = e.event_type_id "
            "WHERE m.owner_user_id=? AND e.event_date=? "
            "ORDER BY e.event_time",
            (owner, today),
        )
        for row in event_rows:
            tree.insert("", "end", values=(
                row[0] or "—", row[1] or "Event",
                row[2] or "—", row[3] or "", row[4] or "",
            ))

        # Scheduled planning items linked to matters via leg_matter_appointments
        plan_rows = self._leg_qrows(
            "SELECT strftime('%H:%M', p.due_at), p.item_type, m.matter_number, "
            "p.title, COALESCE(p.notes,'') "
            "FROM planning_items p "
            "JOIN leg_matter_appointments la ON la.planning_item_id = p.id "
            "JOIN leg_matters m ON m.matter_id = la.matter_id "
            "WHERE m.owner_user_id=? AND date(p.due_at)=? "
            "AND p.status NOT IN ('Done','Completed','Cancelled','Closed') "
            "ORDER BY p.due_at",
            (owner, today),
        )
        for row in plan_rows:
            tree.insert("", "end", values=(
                row[0] or "—", row[1] or "Appointment",
                row[2] or "—", row[3] or "", row[4] or "",
            ))

        # Matters with court_date = today
        court_rows = self._leg_qrows(
            "SELECT m.matter_number, t.type_name, COALESCE(p.name,'—'), m.notes "
            "FROM leg_matters m "
            "LEFT JOIN q_case_types t ON t.type_id = m.type_id "
            "LEFT JOIN peo p ON p.peo_id = m.peo_id "
            "WHERE m.owner_user_id=? AND m.court_date=? "
            "ORDER BY m.matter_number",
            (owner, today),
        )
        for row in court_rows:
            tree.insert("", "end", values=(
                "—", "Court Date",
                row[0] or "—", f"{row[1] or ''} | {row[2] or ''} — {row[3] or ''}".strip(" |—"),
                "",
            ))

        if not tree.get_children():
            tree.insert("", "end", values=("", "", "", "No appointments scheduled for today.", ""))

    def _legal_cc_load_cases(self):
        if not hasattr(self, "_legal_cc_cases_tree"):
            return
        tree = self._legal_cc_cases_tree
        tree.delete(*tree.get_children())
        self._legal_cc_tree_map = {}
        owner = self.get_active_owner_user()
        rows = self._leg_qrows(
            "SELECT m.matter_id, m.matter_number, t.type_name, "
            "COALESCE(cl.name,'—'), COALESCE(atty.name,'—'), COALESCE(para.name,'—'), "
            "COALESCE(s.status_name,'—'), COALESCE(m.court_date,'') "
            "FROM leg_matters m "
            "LEFT JOIN q_case_types  t    ON t.type_id     = m.type_id "
            "LEFT JOIN q_case_status s    ON s.status_id   = m.status_id "
            "LEFT JOIN peo           cl   ON cl.peo_id     = m.peo_id "
            "LEFT JOIN peo           atty ON atty.peo_id   = m.attorney_peo_id "
            "LEFT JOIN peo           para ON para.peo_id   = m.paralegal_peo_id "
            "WHERE m.owner_user_id=? "
            "ORDER BY m.matter_number COLLATE NOCASE",
            (owner,),
        )
        for row in rows:
            matter_id, matter_num, case_type, client, attorney, paralegal, status, court_date = row
            iid = tree.insert("", "end", values=(
                matter_num, case_type, client, attorney, paralegal, status, court_date,
            ))
            self._legal_cc_tree_map[iid] = matter_id

        if not tree.get_children():
            tree.insert("", "end", values=("", "", "No cases on file.", "", "", "", ""))

    def _legal_cc_agenda_open(self, _event=None):
        """Double-click on agenda row — no-op placeholder (events are read-only here)."""
        pass

    def _legal_cc_case_open(self, _event=None):
        sel = self._legal_cc_cases_tree.selection()
        if not sel:
            return
        matter_id = self._legal_cc_tree_map.get(sel[0])
        if matter_id:
            self.show_matter_detail_screen(matter_id)
