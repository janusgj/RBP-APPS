import json
import importlib
import os
import tkinter as tk
from tkinter import messagebox

import pi_zero_assistant
pi_zero_assistant.COMPANY_NAME = "Pi LEGAL ASSISTANT"
from pi_zero_assistant import JAIE_Master_System, SingleInstanceLock


class LegalAppMixin:
    """Removes non-legal features (Jobs, Estimator) from the assembled app."""

    def get_record_maintenance_sidebar_rows(self, table_names):
        rows = super().get_record_maintenance_sidebar_rows(table_names)
        return [(label, tbl) for label, tbl in rows if tbl != "job"]

    def show_tasks_record_maintenance_chooser(self):
        # Rebuild the chooser without the Jobs and Estimator entries.
        chooser = tk.Toplevel(self.root)
        chooser.title("Tasks: Select Maintenance Area")
        chooser.configure(bg="#0e1726")
        chooser.resizable(False, False)
        chooser.transient(self.root)
        chooser.grab_set()

        shell = tk.Frame(chooser, bg="#0e1726", padx=14, pady=12)
        shell.pack(fill="both", expand=True)

        tk.Label(shell, text="Select what you want to maintain:",
                 bg="#0e1726", fg="black",
                 font=("Helvetica", 11, "bold"), anchor="w").pack(fill="x", pady=(0, 8))

        options = [
            ("People",                    ["peo"]),
            ("Places",                    ["pla"]),
            ("Things",                    ["ite"]),
            ("Combo Boxes (qualifiers)",  ["qualifiers"]),
            ("Install FeatherPad + Browser (Optional)", ["__install_optional_apps__"]),
            ("Format Backup drive",       ["__format_backup_drive__"]),
            ("Recover Data From Backup",  ["__recover_data_backup__"]),
            ("Prepare Backup Drive.",     ["__prepare_backup_drive__"]),
            ("MOVE DB",                   ["__move_db__"]),
        ]

        def open_choice(preferred_tables):
            if preferred_tables == ["__format_backup_drive__"]:
                chooser.destroy(); self.create_format_backup_drive_task("Format Backup drive"); return
            if preferred_tables == ["__install_optional_apps__"]:
                if not self.confirm_owner_operator_for_optional_installer(): return
                chooser.destroy(); self.create_install_optional_apps_task("Install FeatherPad + Browser (Optional)"); return
            if preferred_tables == ["__recover_data_backup__"]:
                chooser.destroy(); self.create_recover_data_backup_task("Recover Data From Backup"); return
            if preferred_tables == ["__prepare_backup_drive__"]:
                chooser.destroy(); self.prepare_backup_drive_task(); return
            if preferred_tables == ["__move_db__"]:
                chooser.destroy(); self.create_move_db_task("MOVE DB"); return
            chooser.destroy()
            self.show_record_maintenance()
            if not self.focus_record_maintenance_table(preferred_tables):
                messagebox.showwarning("Not Available", "That table is not available in this build.")

        for label, preferred in options:
            tk.Button(shell, text=label, command=lambda p=preferred: open_choice(p),
                      bg="#1f5f8b", fg="white", relief="flat",
                      font=("Helvetica", 10, "bold"), padx=12, pady=5,
                      cursor="hand2", activebackground="#2980b9",
                      activeforeground="white").pack(fill="x", pady=3)

        tk.Button(shell, text="Cancel", command=chooser.destroy,
                  bg="#7f8c8d", fg="white", relief="flat",
                  font=("Helvetica", 10, "bold"), padx=12, pady=5,
                  cursor="hand2").pack(fill="x", pady=(8, 0))

        chooser.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width()  - chooser.winfo_width())  // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - chooser.winfo_height()) // 3)
        chooser.geometry(f"+{x}+{y}")

    def _show_qualifier_parent_chooser(self):
        popup = tk.Toplevel(self.root)
        popup.title("Qualifiers — Select Table")
        popup.configure(bg="#e6f4e6")
        popup.resizable(False, False)
        popup.transient(self.root)
        popup.grab_set()

        shell = tk.Frame(popup, bg="#e6f4e6", padx=14, pady=12)
        shell.pack(fill="both", expand=True)

        tk.Label(shell, text="Which table's qualifiers do you want to manage?",
                 bg="#e6f4e6", fg="black", font=("Helvetica", 11, "bold"), anchor="w").pack(fill="x", pady=(0, 4))
        tk.Label(shell, text='Add or edit the "Type" and "Category" values for the selected table.',
                 bg="#e6f4e6", fg="black", font=("Helvetica", 9),
                 anchor="w", justify="left", wraplength=340).pack(fill="x", pady=(0, 10))

        options = [
            ("People  (peo)", "peo", "#1a5f2a"),
            ("Places  (pla)", "pla", "#1a4a7a"),
            ("Things  (ite)", "ite", "#5b3f00"),
        ]

        def select_parent(parent_table):
            popup.destroy()
            self.qualifier_context_parent = parent_table
            self.open_record_maintenance_table("qualifiers")

        for label, tbl, bg_color in options:
            tk.Button(shell, text=label, command=lambda t=tbl: select_parent(t),
                      bg=bg_color, fg="white", relief="flat",
                      font=("Helvetica", 10, "bold"), padx=12, pady=6,
                      cursor="hand2", activeforeground="white").pack(fill="x", pady=3)

        tk.Button(shell, text="Cancel", command=popup.destroy,
                  bg="#7f8c8d", fg="white", relief="flat",
                  font=("Helvetica", 10, "bold"), padx=12, pady=5,
                  cursor="hand2").pack(fill="x", pady=(10, 0))

        popup.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width()  - popup.winfo_width())  // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - popup.winfo_height()) // 3)
        popup.geometry(f"+{x}+{y}")

    def show_estimator_screen(self):
        pass


def _build_app_class():
    """
    Assemble the application class from enabled slices.

    Reads build_output/generated_build_config.json (or $AISS_BUILD_CONFIG).
    Each enabled blade names a module and class (a mixin) that overrides stubs
    in JAIE_Master_System via Python MRO.  No config = dev mode: bare
    JAIE_Master_System with all stubs active and no feature gating.
    """
    config_path = os.getenv("AISS_BUILD_CONFIG", "").strip()
    if not config_path:
        config_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "build_output",
            "legal_build_config.json",
        )

    config = {}
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                config = json.load(f)
        except Exception as e:
            print(f"[ASSEMBLER] Warning: could not read build config: {e}")

    bases = []
    for blade in config.get("enabled_blades", []):
        module_name = blade.get("module", "").strip()
        class_name = blade.get("class", "").strip()
        if not module_name or not class_name:
            continue
        try:
            mod = importlib.import_module(module_name)
            cls = getattr(mod, class_name)
            bases.append(cls)
            print(f"[ASSEMBLER] Loaded blade: {module_name}.{class_name}")
        except Exception as e:
            print(f"[ASSEMBLER] Error loading blade {module_name}.{class_name}: {e}")

    _db_dir = os.path.dirname(os.path.abspath(__file__))

    def _legal_get_sqlite_db_path(self):
        return os.path.join(_db_dir, "legal_assistant.db")

    bases.append(JAIE_Master_System)
    return type("AssembledApp", (LegalAppMixin, *bases), {
        "get_sqlite_db_path": _legal_get_sqlite_db_path,
    })


if __name__ == "__main__":
    app_lock = SingleInstanceLock()
    if not app_lock.acquire():
        temp_root = tk.Tk()
        temp_root.withdraw()
        messagebox.showwarning(
            "Already Running",
            "Only one instance of AISS Master Control can run at a time.",
        )
        temp_root.destroy()
        raise SystemExit(0)

    AppClass = _build_app_class()
    root = tk.Tk()
    app = AppClass(root)
    try:
        root.mainloop()
    finally:
        app_lock.release()
