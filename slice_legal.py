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


class LegalSlice:
    """
    Vertical-market slice: legal matter / case management.

    Tables in zero_pi_assistant.db:
      q_case_types  — type_id, type_name
      q_case_status — status_id, status_name
      leg_matters   — matter_id, owner_user_id, type_id, peo_id,
                      matter_number, status_id, court_date, notes, created_at
    """

    # --------------------------------------------------------- nav hook

    def get_command_center_slice_buttons(self):
        return [("MATTERS", self.show_legal_matters_screen, "#1a5276")]

    # ------------------------------------------------------------------ schema

    def _leg_ensure_schema(self):
        conn = self._db()
        cur  = conn.cursor()
        cur.executescript("""
            CREATE TABLE IF NOT EXISTS q_case_types (
                type_id   INTEGER PRIMARY KEY AUTOINCREMENT,
                type_name TEXT    NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS q_case_status (
                status_id   INTEGER PRIMARY KEY AUTOINCREMENT,
                status_name TEXT    NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS leg_matters (
                matter_id     INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_user_id TEXT    NOT NULL,
                type_id       INTEGER,
                peo_id        INTEGER,
                matter_number TEXT    NOT NULL DEFAULT '',
                status_id     INTEGER,
                court_date    TEXT    NOT NULL DEFAULT '',
                notes         TEXT    NOT NULL DEFAULT '',
                created_at    TEXT    NOT NULL,
                FOREIGN KEY (type_id)   REFERENCES q_case_types(type_id),
                FOREIGN KEY (status_id) REFERENCES q_case_status(status_id),
                FOREIGN KEY (peo_id)    REFERENCES peo(peo_id)
            );
        """)
        for name in ["Criminal", "Civil", "Family", "Corporate", "Real Estate"]:
            cur.execute("INSERT OR IGNORE INTO q_case_types (type_name) VALUES (?)", (name,))
        for name in ["Open", "Pending", "Closed", "On Hold"]:
            cur.execute("INSERT OR IGNORE INTO q_case_status (status_name) VALUES (?)", (name,))
        conn.commit()
        cur.close()
        conn.close()

    def _leg_load_types(self):
        try:
            conn = self._db()
            cur  = conn.cursor()
            rows = cur.execute(
                "SELECT type_id, type_name FROM q_case_types ORDER BY type_name"
            ).fetchall()
            cur.close(); conn.close()
            return rows
        except Exception as e:
            self.log_error(f"_leg_load_types: {e}")
            return []

    def _leg_load_statuses(self):
        try:
            conn = self._db()
            cur  = conn.cursor()
            rows = cur.execute(
                "SELECT status_id, status_name FROM q_case_status ORDER BY status_name"
            ).fetchall()
            cur.close(); conn.close()
            return rows
        except Exception as e:
            self.log_error(f"_leg_load_statuses: {e}")
            return []

    def _leg_load_clients(self):
        owner = self.get_active_owner_user()
        try:
            conn = self._db()
            cur  = conn.cursor()
            rows = cur.execute(
                """SELECT peo_id, name FROM peo
                   WHERE COALESCE(owner_user_id,'')=?
                     AND TRIM(COALESCE(name,''))<>''
                   ORDER BY name COLLATE NOCASE""",
                (owner,),
            ).fetchall()
            cur.close(); conn.close()
            return rows
        except Exception as e:
            self.log_error(f"_leg_load_clients: {e}")
            return []

    # ------------------------------------------------------------------ screen

    def show_legal_matters_screen(self):
        if not self.prepare_screen():
            return
        self.current_screen_id = "LEGAL_MATTERS"
        self._leg_ensure_schema()

        self._leg_edit_id    = None
        self._leg_tree_map   = {}
        self._leg_type_map   = {}
        self._leg_status_map = {}
        self._leg_client_map = {}

        self._leg_type_var   = tk.StringVar()
        self._leg_client_var = tk.StringVar()
        self._leg_matter_var = tk.StringVar()
        self._leg_status_var = tk.StringVar()
        self._leg_date_var   = tk.StringVar()
        self._leg_notes_var  = tk.StringVar()
        self._leg_status_bar = tk.StringVar(value="Select a case type to begin.")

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

        shell = tk.Frame(self.root, bg=_BG)
        shell.pack(expand=True, fill="both")

        self.build_standard_action_header(
            shell, title_text="LEGAL MATTERS",
            show_return=True, show_logout=True,
        )

        # ── Zone 1 ──────────────────────────────────────────────────────────
        z1 = tk.LabelFrame(shell, text="Zone 1 | Matter Entry",
                           bg=_BG, fg=_LINE, font=("Helvetica", 11, "bold"),
                           highlightthickness=1, highlightbackground=_LINE)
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

        # Case Type — always first
        type_col = _col("Case Type")
        ttk.Combobox(type_col, textvariable=self._leg_type_var, values=type_names,
                     state="readonly", width=14, foreground="black").pack(anchor="w")

        _sep()

        # Client
        client_col = _col("Client")
        ttk.Combobox(client_col, textvariable=self._leg_client_var,
                     values=client_labels, state="readonly", width=20,
                     foreground="black").pack(anchor="w")
        if not client_labels:
            tk.Label(client_col, text="(add contacts first)",
                     bg=_BG, fg="#7fb3d3", font=_LBL_FONT).pack(anchor="w")

        _sep()

        # Matter number
        matter_col = _col("Matter #")
        matter_entry = tk.Entry(matter_col, textvariable=self._leg_matter_var,
                                width=14, bg="white", fg="black", font=_VAL_FONT)
        matter_entry.pack(anchor="w")

        _sep()

        # Status
        status_col = _col("Status")
        ttk.Combobox(status_col, textvariable=self._leg_status_var,
                     values=status_names, state="readonly", width=10,
                     foreground="black").pack(anchor="w")

        _sep()

        # Court Date
        date_col = _col("Court Date")
        date_entry = tk.Entry(date_col, textvariable=self._leg_date_var,
                              width=12, bg="white", fg="black", font=_VAL_FONT)
        date_entry.pack(anchor="w")
        tk.Button(date_col, text="Pick",
                  command=lambda: self.open_calendar_popup(self._leg_date_var, title="Court Date"),
                  bg="#1f5f8b", fg="white", relief="flat",
                  font=("Helvetica", 8, "bold"), padx=6, pady=2,
                  cursor="hand2").pack(anchor="w", pady=(2, 0))

        _sep()

        # Notes
        notes_col = _col("Notes")
        notes_entry = tk.Entry(notes_col, textvariable=self._leg_notes_var,
                               width=22, bg="white", fg="black", font=_VAL_FONT)
        notes_entry.pack(anchor="w")

        # ── CRUD bar ────────────────────────────────────────────────────────
        crud = tk.Frame(z1, bg=_BG)
        crud.pack(fill="x", padx=10, pady=(0, 8))

        tk.Button(crud, text="SAVE", command=self._leg_save,
                  bg="#1e8449", **_BTN).pack(side="left", padx=(0, 6))

        self._leg_del_btn = tk.Button(
            crud, text="DELETE", command=self._leg_delete,
            bg="#95a5a6", fg="#2f2f2f", relief="flat",
            font=_BTN["font"], padx=10, pady=4, state="disabled",
        )
        self._leg_del_btn.pack(side="left", padx=(0, 6))

        tk.Button(crud, text="CLEAR", command=self._leg_clear_form,
                  bg="#566573", **_BTN).pack(side="left")

        tk.Label(crud, textvariable=self._leg_status_bar,
                 bg=_BG, fg="#aab7c4", font=("Helvetica", 9)).pack(side="left", padx=(16, 0))

        self.bind_enter_navigation(
            [matter_entry, date_entry, notes_entry],
            on_submit=self._leg_save,
        )

        # ── Zone 3 ──────────────────────────────────────────────────────────
        z3 = tk.LabelFrame(shell, text="Zone 3 | Existing Matters",
                           bg=_BG, fg=_LINE, font=("Helvetica", 11, "bold"))
        z3.pack(fill="both", expand=True, padx=16, pady=(0, 10))

        cols   = ("type", "client", "matter", "status", "court_date")
        heads  = ("Case Type", "Client", "Matter #", "Status", "Court Date")
        widths = (110, 200, 100, 90, 100)

        tree_wrap = tk.Frame(z3, bg=_BG)
        tree_wrap.pack(fill="both", expand=True, padx=8, pady=6)

        style = ttk.Style()
        style.configure("Legal.Treeview",
                        font=("Helvetica", 10), rowheight=22,
                        background="#0e1726", foreground="#e0eaff",
                        fieldbackground="#0e1726")
        style.configure("Legal.Treeview.Heading",
                        font=("Helvetica", 10, "bold"), foreground=_LINE)

        self._leg_tree = ttk.Treeview(
            tree_wrap, columns=cols, show="headings",
            selectmode="browse", style="Legal.Treeview",
        )
        for col, head, width in zip(cols, heads, widths):
            self._leg_tree.heading(col, text=head)
            self._leg_tree.column(col, width=width, minwidth=40,
                                  stretch=(col == "client"))
        self._leg_tree.pack(side="left", fill="both", expand=True)
        self._leg_tree.bind("<<TreeviewSelect>>", self._leg_on_select)

        vsb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self._leg_tree.yview)
        vsb.pack(side="right", fill="y")
        hsb = ttk.Scrollbar(z3, orient="horizontal", command=self._leg_tree.xview)
        hsb.pack(fill="x", padx=8, pady=(0, 4))
        self._leg_tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self._leg_refresh_tree()

    # ------------------------------------------------------------------ CRUD

    def _leg_save(self):
        type_name   = self._leg_type_var.get().strip()
        client_key  = self._leg_client_var.get().strip()
        matter_num  = self._leg_matter_var.get().strip()
        status_name = self._leg_status_var.get().strip()
        court_date  = self._leg_date_var.get().strip()
        notes       = self._leg_notes_var.get().strip()

        if not type_name:
            self._leg_status_bar.set("Select a case type.")
            return
        if not matter_num:
            self._leg_status_bar.set("Matter number is required.")
            return

        type_id   = self._leg_type_map.get(type_name)
        status_id = self._leg_status_map.get(status_name)
        peo_id    = self._leg_client_map.get(client_key) if client_key else None
        owner     = self.get_active_owner_user()
        now       = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        conn = None
        try:
            conn = self._db()
            cur  = conn.cursor()
            if self._leg_edit_id is None:
                cur.execute(
                    """INSERT INTO leg_matters
                       (owner_user_id, type_id, peo_id, matter_number,
                        status_id, court_date, notes, created_at)
                       VALUES (?,?,?,?,?,?,?,?)""",
                    (owner, type_id, peo_id, matter_num,
                     status_id, court_date, notes, now),
                )
                self._leg_status_bar.set(f"Saved — {matter_num}")
            else:
                cur.execute(
                    """UPDATE leg_matters
                       SET type_id=?, peo_id=?, matter_number=?,
                           status_id=?, court_date=?, notes=?
                       WHERE matter_id=? AND owner_user_id=?""",
                    (type_id, peo_id, matter_num, status_id,
                     court_date, notes, self._leg_edit_id, owner),
                )
                self._leg_status_bar.set(f"Updated — {matter_num}")
            conn.commit()
            cur.close()
            conn.close()
        except Exception as e:
            self.log_error(f"_leg_save: {e}")
            try: conn.close()
            except Exception: pass
            self._leg_status_bar.set("Save failed — see log.")
            return

        self._leg_clear_form()
        self._leg_refresh_tree()

    def _leg_delete(self):
        if self._leg_edit_id is None:
            return
        if not messagebox.askyesno("Confirm Delete", "Delete this matter?"):
            return
        conn = None
        try:
            conn = self._db()
            cur  = conn.cursor()
            cur.execute(
                "DELETE FROM leg_matters WHERE matter_id=? AND owner_user_id=?",
                (self._leg_edit_id, self.get_active_owner_user()),
            )
            conn.commit()
            cur.close()
            conn.close()
        except Exception as e:
            self.log_error(f"_leg_delete: {e}")
            try: conn.close()
            except Exception: pass
            self._leg_status_bar.set("Delete failed — see log.")
            return
        self._leg_clear_form()
        self._leg_refresh_tree()

    def _leg_clear_form(self):
        self._leg_edit_id = None
        self._leg_client_var.set("")
        self._leg_matter_var.set("")
        self._leg_date_var.set("")
        self._leg_notes_var.set("")
        self._leg_del_btn.config(state="disabled")
        if hasattr(self, "_leg_tree"):
            for iid in self._leg_tree.selection():
                self._leg_tree.selection_remove(iid)

    def _leg_on_select(self, _event=None):
        sel = self._leg_tree.selection()
        if not sel:
            return
        matter_id = self._leg_tree_map.get(sel[0])
        if matter_id is None:
            return
        conn = None
        try:
            conn = self._db()
            cur  = conn.cursor()
            row  = cur.execute(
                """SELECT m.matter_id, t.type_name, p.name, m.peo_id,
                          m.matter_number, s.status_name, m.court_date, m.notes
                   FROM leg_matters m
                   LEFT JOIN q_case_types  t ON t.type_id   = m.type_id
                   LEFT JOIN q_case_status s ON s.status_id = m.status_id
                   LEFT JOIN peo           p ON p.peo_id    = m.peo_id
                   WHERE m.matter_id=?""",
                (matter_id,),
            ).fetchone()
            cur.close()
            conn.close()
        except Exception as e:
            self.log_error(f"_leg_on_select: {e}")
            return
        if not row:
            return

        self._leg_edit_id = row[0]
        if row[1]:
            self._leg_type_var.set(row[1])
        if row[2] and row[3]:
            key = f"{row[2]} (#{row[3]})"
            if key in self._leg_client_map:
                self._leg_client_var.set(key)
        self._leg_matter_var.set(row[4] or "")
        if row[5]:
            self._leg_status_var.set(row[5])
        self._leg_date_var.set(row[6] or "")
        self._leg_notes_var.set(row[7] or "")
        self._leg_del_btn.config(state="normal")
        self._leg_status_bar.set("Loaded for editing — Save to update.")

    def _leg_refresh_tree(self):
        if not hasattr(self, "_leg_tree"):
            return
        self._leg_tree.delete(*self._leg_tree.get_children())
        self._leg_tree_map.clear()
        owner = self.get_active_owner_user()
        conn = None
        try:
            conn = self._db()
            cur  = conn.cursor()
            rows = cur.execute(
                """SELECT m.matter_id, t.type_name, COALESCE(p.name, '—'),
                          m.matter_number, s.status_name, m.court_date
                   FROM leg_matters m
                   LEFT JOIN q_case_types  t ON t.type_id   = m.type_id
                   LEFT JOIN q_case_status s ON s.status_id = m.status_id
                   LEFT JOIN peo           p ON p.peo_id    = m.peo_id
                   WHERE m.owner_user_id=?
                   ORDER BY m.matter_id DESC""",
                (owner,),
            ).fetchall()
            cur.close()
            conn.close()
        except Exception as e:
            self.log_error(f"_leg_refresh_tree: {e}")
            return
        for row in rows:
            matter_id, type_name, client, matter_num, status, court_date = row
            iid = self._leg_tree.insert(
                "", "end",
                values=(type_name or "—", client, matter_num,
                        status or "—", court_date or ""),
            )
            self._leg_tree_map[iid] = matter_id
