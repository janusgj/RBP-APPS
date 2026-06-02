import math
import calendar
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import sqlite3
import fcntl
import os
import json
import shutil
import subprocess
import logging
import tempfile
import re
import tarfile
import hashlib
import sys
import shlex
import traceback
import urllib.request
import xml.etree.ElementTree as ET
import time
from typing import Any, cast
from urllib.parse import quote, urlsplit, urlunsplit
from datetime import datetime, timedelta
from decimal import Decimal

# --- HOME BUSINESS-USE CONSTANTS (IRS Form 8829) ---
# Updated: 2026-05-20  |  Review annually or when property/use changes
HOME_TOTAL_SQFT          = 1500        # Total finished sq ft of primary residence
HOME_OFFICE_SQFT         = 100         # Dedicated home office (exclusive business use)
GARAGE_LENGTH_FT         = 23          # Garage length
GARAGE_WIDTH_FT          = 19          # Garage width
GARAGE_SQFT              = GARAGE_LENGTH_FT * GARAGE_WIDTH_FT   # 437 sq ft — warehouse/production facility
BUSINESS_USE_SQFT        = HOME_OFFICE_SQFT + GARAGE_SQFT       # 537 sq ft
BUSINESS_USE_PCT         = round(BUSINESS_USE_SQFT / HOME_TOTAL_SQFT, 4)  # 0.358 = 35.8%
# CoA accounts for facility expenses: 5205, 5210, 5215, 5220
# Post the BUSINESS_USE_PCT share of shared expenses to those accounts.
# Depreciation basis (structure only — land is not depreciable):
#   Establish with CPA; estimated structural value ~$140,000 / 27.5 yrs = ~$5,091/yr
#   Business share: $5,091 * 35.8% ≈ $1,823/yr to acct 5215

# --- CORE SYSTEM IDENTITY ---
COMPANY_NAME = "Pi ASSISTANT"
SYSTEM_ID = "PI_ASSISTANT_v2.0"
OWNER_USER_ID = "GJJ2026"
OWNER_PASSWORD = "012640"

# App uses SQLite only (see get_sqlite_db_path()).

WEB_RESOURCES_FILE = "zero_pi_web_resources.json"
TICKER_FEED_SETTINGS_FILE = "zero_pi_ticker_feed_settings.json"
APP_SETTINGS_FILE = "zero_pi_settings.json"
OWNER_REGISTRATION_FILE = "zero_owner_registration.json"
SUPPORT_CONTACT_EMAIL = "support@aiss-ai.com"
REREG_VALIDATE_URL_ENV = "AISS_REREG_VALIDATE_URL"
REGISTRATION_POST_URL_ENV = "AISS_REGISTRATION_POST_URL"
AISS_RESELLER_ID_ENV = "AISS_RESELLER_ID"
AISS_SHIPMENT_SERIAL_ENV = "AISS_SHIPMENT_SERIAL"
PERSONAL_ASSISTANT_MINIMAL_MODE = False
DEFAULT_OPENING_SCREEN_ID = "THREE_ZONE_COMMAND_SCREEN"
BACKUP_DRIVE_LABEL = "Backups"
BACKUP_ROOT_DIR = "Backups"
BACKUP_ARCHIVE_DIR = "archives"
BACKUP_MANIFEST_DIR = "manifests"
BACKUP_DRIVE_MARKER = ".alamode_backup_drive.json"
LOGO_FILENAME = "Janus-Logo.png"
SQLITE_TIMEOUT_SECONDS = 30.0
SQLITE_BUSY_TIMEOUT_MS = 30000
ZERO_NAV_CLOCK_TICK_MS = 2000
ZERO_TWINKLE_TICK_MS = 260
ZERO_RADAR_TICK_MS = 140
ZERO_HEADER_TICK_MS = 1200
ZERO_PLANNER_ALERT_TICK_MS = 180000
RECENT_CONTACT_LOOKBACK_DAYS = 120


class SingleInstanceLock:
    """Process lock to ensure only one app instance runs at a time."""
    def __init__(self, lock_name="pi_assistant.lock"):
        self.lock_path = os.path.join(tempfile.gettempdir(), lock_name)
        self.lock_file = None

    def acquire(self):
        # Try to open the lock file for reading and writing, create if not exists
        self.lock_file = open(self.lock_path, "a+")
        try:
            fcntl.flock(self.lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.lock_file.seek(0)
            content = self.lock_file.read().strip()
            if content:
                try:
                    old_pid = int(content)
                    # Check if the process is still running
                    if old_pid != os.getpid():
                        try:
                            os.kill(old_pid, 0)
                            # Process exists, so lock is valid
                            return False
                        except OSError:
                            # Process does not exist, stale lock
                            pass
                except Exception:
                    pass
            # Write our PID to the lock file
            self.lock_file.seek(0)
            self.lock_file.truncate()
            self.lock_file.write(str(os.getpid()))
            self.lock_file.flush()
            return True
        except OSError:
            return False

    def release(self):
        if self.lock_file:
            try:
                fcntl.flock(self.lock_file.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            self.lock_file.close()
            self.lock_file = None

def get_ws_id():
    """Literal Pi 5 Serial Retrieval for Forensic Audit."""
    try:
        with open('/proc/cpuinfo', 'r') as f:
            for line in f:
                if line.startswith('Serial'):
                    return line.split(':')[1].strip()
    except: return "PI5_NODE_LOCKED"

class JAIE_Master_System:


    def debug_list_tables(self):
        import sqlite3
        db_path = self.get_sqlite_db_path()
        print(f"[DEBUG] Using database file: {db_path}")
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [row[0] for row in cursor.fetchall()]
        print(f"[DEBUG] Tables in database:")
        for t in tables:
            print(f"  - {t}")
        conn.close()
        return tables

    def debug_map_table_search_link(self):
        tables = self.debug_list_tables()
        print("[DEBUG] Mapping tables to search/link paths:")
        for t in tables:
            print(f"  [MAP] Table: {t} | Search Path: {t} | Link Path: {t}")

    def __init__(self, root):
        print('[DEBUG] JAIE_Master_System.__init__ starting')
        # Cache for resolved FK mappings: (table, field) -> (q_table, display_field)
        self._fk_map_cache = {}
        self.root = root
        self.root.title(f"{COMPANY_NAME} - {SYSTEM_ID}")
        print('[DEBUG] Window title set')
        # --- PHYSICAL DISPLAY RECOVERY ---
        # Fit the window to the active display while avoiding fragile fullscreen behavior.
        screen_w = max(800, int(self.root.winfo_screenwidth() or 1200))
        screen_h = max(480, int(self.root.winfo_screenheight() or 800))
        window_w = min(1200, max(800, screen_w - 40))
        window_h = min(800, max(520, screen_h - 60))
        window_x = max(0, (screen_w - window_w) // 2)
        window_y = max(0, (screen_h - window_h) // 2)
        self.root.geometry(f"{window_w}x{window_h}+{window_x}+{window_y}")
        print('[DEBUG] Window geometry set')
        # --- DARK BLUE THEME AND STARS ---
        self.theme_dark_blue = "#070b17"
        self.theme_green_dark = self.theme_dark_blue
        self.theme_green_mid = self.theme_dark_blue
        self.theme_green_light = self.theme_dark_blue
        self.theme_green_line = "#1f5f8b"
        self.root.configure(bg=self.theme_dark_blue)
        self.init_twinkle_stars()
        self.root.option_add("*Font", "Helvetica 12")
        self.root.option_add("*Foreground", "#e0eaff")
        self.root.option_add("*highlightBackground", self.theme_green_line)
        self.root.option_add("*highlightColor", self.theme_green_line)
        # Combobox dropdown list inherits *Foreground — override explicitly.
        self.root.option_add("*TCombobox*Listbox.foreground", "black")
        self.root.option_add("*TCombobox*Listbox.background", "white")
        self.root.option_add("*TCombobox*Listbox.selectForeground", "white")
        self.root.option_add("*TCombobox*Listbox.selectBackground", "#1f5f8b")
        # All data-entry widgets (Combobox, Entry) display black text on white.
        _input_style = ttk.Style()
        _input_style.configure("TCombobox",
                               foreground="black",
                               fieldbackground="white",
                               selectforeground="black",
                               selectbackground="#cce0ff",
                               background="white")
        _input_style.map("TCombobox",
                         foreground=[("disabled", "#555555"), ("!disabled", "black")],
                         fieldbackground=[("disabled", "#e0e0e0"), ("!disabled", "white")],
                         background=[("disabled", "#e0e0e0"), ("!disabled", "white")])
        print('[DEBUG] Theme and options set')

    def init_twinkle_stars(self):
        # Add a twinkling star canvas to the root background
        if hasattr(self, 'star_canvas'):
            self.star_canvas.destroy()
        self.star_canvas = tk.Canvas(self.root, bg=self.theme_dark_blue, highlightthickness=0, bd=0)
        self.star_canvas.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._star_items = []
        self._star_twinkle_phase = 0
        self._draw_stars()
        self._twinkle_stars()

    def _draw_stars(self):
        import random
        self.star_canvas.delete("all")
        w = self.root.winfo_screenwidth()
        h = self.root.winfo_screenheight()
        num_stars = 80
        self._star_items = []
        for _ in range(num_stars):
            x = random.randint(0, w-2)
            y = random.randint(0, h-2)
            size = random.randint(1, 3)
            warm = random.choice([True, False])
            color = "#fef3c7" if warm else "#dbeafe"
            star_id = self.star_canvas.create_oval(x, y, x + size, y + size, fill=color, outline="")
            self._star_items.append((star_id, warm))

    def _twinkle_stars(self):
        if not getattr(self, "star_canvas", None) or not self.star_canvas.winfo_exists():
            return
        for star_id, warm in self._star_items:
            if (self._star_twinkle_phase % 20) < 10:
                color = "#fffbe7" if warm else "#e0eaff"
            else:
                color = "#fef3c7" if warm else "#dbeafe"
            self.star_canvas.itemconfig(star_id, fill=color)
        self._star_twinkle_phase = (self._star_twinkle_phase + 1) % 1000
        self.root.after(260, self._twinkle_stars)
        self.ws_id = get_ws_id()
        self.session_user = None
        self.login_time = None
        self.office_session_started_at = None
        self.in_building = False
        self.default_opening_screen_id = DEFAULT_OPENING_SCREEN_ID
        self.current_screen_id = "FRONT_DOOR_LOGIN"
        self.current_door = ""
        self.debug_mode = os.getenv("AISS_DEBUG", "0") == "1"
        self.logger = logging.getLogger("AISSMaster")
        if not self.logger.handlers:
            logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        self.logger.setLevel(logging.DEBUG if self.debug_mode else logging.INFO)
        print('[DEBUG] Logger set')
        # Foreign key lookup mapping by (table, field) -> (q_table, display_field)
        self.fk_field_map = {
            ('p_coa', 'class_id'): ('q_coa_classes', 'q_coa_class_name'),
            ('p_coa', 'status_id'): ('q_status', 'q_status_name'),
            ('p_coa', 'type_id'): ('q_coa', 'Account Type'),
            ('p_loc', 'region_id'): ('q_regions', 'q_region_name'),
            ('p_loc', 'status_id'): ('q_status', 'q_status_name'),
            ('p_loc', 'type_id'): ('q_loc_types', 'q_loc_type_name'),
            ('p_things', 'status_id'): ('q_status', 'q_status_name'),
            ('p_things', 'type_id'): ('q_asset_types', 'q_asset_type_name'),
            # SQLite standalone record-maintenance mappings
            ('peo', 'peo_type_id'): ('qualifiers:peo:Type', 'qualifier_text'),
            ('peo', 'peo_cat_id'): ('qualifiers:peo:Category', 'qualifier_text'),
            ('peo', 'state'): ('qualifiers:peo:State', 'qualifier_text'),
            ('pla', 'pla_type_id'): ('qualifiers:pla:Type', 'qualifier_text'),
            ('pla', 'pla_cat_id'): ('qualifiers:pla:Category', 'qualifier_text'),
            ('pla', 'state'): ('qualifiers:pla:State', 'qualifier_text'),
            ('ite', 'ite_type_id'): ('qualifiers:ite:Type', 'qualifier_text'),
            ('ite', 'ite_cat_id'): ('qualifiers:ite:Category', 'qualifier_text'),
            ('notes_ledger', 'note_type_id'): ('qualifiers:notes_ledger:Type', 'qualifier_text'),
            ('job', 'job_type_id'): ('qualifiers:job:Type', 'qualifier_text'),
            ('job', 'job_cat_id'): ('qualifiers:job:Category', 'qualifier_text'),
            ('job', 'peo_id'): ('peo', 'name'),
            # General fallback mappings if table-specific mapping is absent
            (None, 'status_id'): ('q_status', 'q_status_name'),
            (None, 'region_id'): ('q_regions', 'q_region_name'),
            (None, 'type_id'): ('q_coa', 'Account Type'),
        }
        print('[DEBUG] Foreign key map set')
        self.fk_reference_data = {}
        self.column_type_cache = {}
        self.coa_reference_data = {}
        self.missing_fk_tables = set()

        # Tab navigation tracking
        self.form_fields = []  # List of Entry widgets in order for Tab navigation
        self._tree_render_after_id = None
        self._tree_render_index = 0
        # (was: self._zone3_refresh_after_id = None)
        self.right_panel_font = ("Helvetica", 12)
        self.right_panel_bold_font = ("Helvetica", 12, "bold")
        self.right_panel_mono_font = ("Courier", 10)
        self.zone2_font = ("Helvetica", 12)
        self.zone2_bold_font = ("Helvetica", 12, "bold")
        self.selected_record_snapshot = {}
        self.office_status_var = tk.StringVar(value="User: (not logged in) | In Office: 0h 00m 00s")
        self.menu_bar: tk.Menu | None = None
        self.menu_timer_after_id = None
        self.billable_timer_started_at = None
        self.billable_timer_after_id = None
        self.billable_running = False
        self.billable_target_map = {}
        self.billable_elapsed_var = tk.StringVar(value="0h 00m 00s")
        self.billable_amount_var = tk.StringVar(value="0.00")
        self.billable_status_var = tk.StringVar(value="Ready")
        self.billable_target_type_var = tk.StringVar(value="Case")
        self.billable_target_var = tk.StringVar(value="")
        self.billable_target_name_var = tk.StringVar(value="")
        self.billable_client_name_var = tk.StringVar(value="")
        self.billable_case_name_var = tk.StringVar(value="")
        self.billable_project_name_var = tk.StringVar(value="")
        self.billable_hourly_rate_var = tk.StringVar(value="0")
        self.billable_notes_var = tk.StringVar(value="")
        self.radar_after_id = None
        self.radar_canvas = None
        self.radar_sweep_id = None
        self.radar_targets = []
        self.radar_sweep_angle = 0
        self.front_door_twinkle_after_id = None
        self.front_door_canvas = None
        self.front_door_star_items = []
        self.front_door_twinkle_phase = 0
        self.supplier_item_vars = []
        self.screen_help_overrides = None
        self.daily_item_due_var = tk.StringVar(value="")
        self._nav_clock_after_id = None
        self._nav_clock_var = None
        self._nav_date_var = None
        self._nav_upcoming_var = None
        # Zone 3 variables removed
        self._sqlite_schema_ready = False
        self._daily_planning_schema_ready = False
        self._rm_cached_table_names = []
        self._rm_cached_schema_version = None
        self._rm_cached_db_path = None
        self.record_show_advanced = False
        self.record_advanced_toggle_var = None
        self.call_popup_window = None
        self.call_popup_search_results = []
        self.call_popup_selected_person = None
        self.call_popup_selected_people = []
        self.call_popup_mode = "select"
        self.call_popup_search_trace_id = None
        self.planner_alert_after_id = None
        self.planner_alert_var = None
        self._logo_photo = None
        self._header_ticker_after_id = None
        self._header_ticker_refresh_after_id = None
        self._header_ticker_var = None
        self._header_ticker_scroll_text = ""
        self._header_temp_var = None
        self._header_external_refresh_after_id = None
        self._header_external_segments = ["LOCAL FEEDS STANDBY"]
        self._header_external_index = 0
        self._header_external_last_refresh_at = 0.0
        self.app_settings = self.load_app_settings()
        self.auto_open_email_on_login = bool(self.app_settings.get("auto_open_email_on_login", True))
        self.performance_mode_enabled = bool(self.app_settings.get("performance_mode", True))
        self.ticker_feed_settings = self.load_ticker_feed_settings()
        # Force window to top and update pixels
        self.root.lift()
        self.root.attributes('-topmost', True)
        self.root.after(1000, lambda: self.root.attributes('-topmost', False))
        # Incoming-call popup workflow is disabled in favor of record-centric ledger notes.
        self._first_boot_registration_prompted = False
        
        self.show_front_door()
        self.setup_top_menu_bar()
        # Zone 3 UI and logic removed (first round)
        print('[DEBUG] Theme and options set')

    def is_minimal_mode(self):
        return bool(PERSONAL_ASSISTANT_MINIMAL_MODE)

    def get_minimal_table_whitelist(self):
        # Release table scope for Personal Assistant.
        return ["peo", "pla", "ite", "state", "p_coa"]

    def get_legacy_qualifier_tables(self):
        """Legacy qualifier table names kept only for backward-compatibility filtering."""
        # [DEBUG] Logger set (removed stray print statement from set literal)
        return {
            "peo_type", "peo_cat", "peo_state",
            "pla_type", "pla_cat", "pla_state",
            "ite_type", "ite_cat",
            "mat", "mat_type", "mat_cat",
        }

    def _connect_sqlite(self, timeout=None, busy_timeout_ms=None, retries=2, retry_delay=0.2):
        """Create an SQLite connection with consistent lock-handling settings."""
        timeout_value = float(SQLITE_TIMEOUT_SECONDS if timeout is None else timeout)
        busy_timeout_value = int(
            SQLITE_BUSY_TIMEOUT_MS
            if busy_timeout_ms is None
            else busy_timeout_ms
        )

        last_error = None
        for attempt in range(int(retries) + 1):
            conn = None
            try:
                conn = sqlite3.connect(self.get_sqlite_db_path(), timeout=timeout_value)
                try:
                    conn.execute(f"PRAGMA busy_timeout = {busy_timeout_value}")
                    conn.execute("PRAGMA journal_mode = WAL")
                    conn.execute("PRAGMA foreign_keys = ON")
                except Exception:
                    pass
                return conn
            except sqlite3.OperationalError as exc:
                last_error = exc
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
                msg = str(exc).lower()
                is_transient_lock = ("locked" in msg) or ("busy" in msg)
                if not is_transient_lock or attempt >= int(retries):
                    raise
                try:
                    self.log_debug(
                        f"SQLite locked on connect (attempt {attempt + 1}/{int(retries) + 1}); retrying"
                    )
                except Exception:
                    pass
                time.sleep(max(0.0, float(retry_delay)))

        if last_error is not None:
            raise last_error
        raise sqlite3.OperationalError("Unable to establish SQLite connection")

    def table_exists(self, table_name):
        try:
            conn = self._connect_sqlite()
            cursor = conn.cursor()
            cursor.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND lower(name)=lower(?) LIMIT 1",
                (str(table_name or "").strip(),)
            )
            row = cursor.fetchone()
            cursor.close()
            conn.close()
            return bool(row)
        except Exception:
            return False

    def show_record_maintenance_coa(self):
        """Open the standard Record Maintenance screen pre-loaded with the Chart of Accounts table."""
        # Ensure p_coa and its lookup tables exist before building the screen.
        print('[DEBUG] UI variables initialized')
        self.ensure_sqlite_record_maintenance_schema()
        self.ensure_chart_of_accounts_schema()
        # Bust the table-name cache so p_coa is discovered in the list.
        self._rm_cached_table_names = []
        self._rm_cached_schema_version = None
        self.show_record_maintenance()
        self.open_record_maintenance_table("p_coa")

    def validate_money_screen_contract(self):
        """Return True when required Money handlers exist; otherwise report a clear error."""
        required = (
            "money_pick_financial_account",
            "money_pick_counterparty",
            "money_select_tx_kind",
            "money_record_transaction",
            "money_clear_entry",
            "load_recent_money_transactions",
            "show_transaction_crud_screen",
        )
        missing = [name for name in required if not callable(getattr(self, name, None))]
        if not missing:
            return True
        msg = "Money screen is missing required handlers:\n\n" + "\n".join(f"- {name}" for name in missing)
        self.log_error(msg)
        messagebox.showerror("Money Screen Error", msg)
        return False

    def show_money_workspace_screen(self):
        """Money intake workflow: Bank/Credit Card -> Account -> Date -> Type -> Amount -> To/From."""
        if not self.prepare_screen():
            return
        if not self.validate_money_screen_contract():
            return
        self.ensure_sqlite_record_maintenance_schema()
        self.ensure_money_intake_schema()

        self.money_account_id = None
        self.money_counterparty_id = None
        self.money_account_scope_var = tk.StringVar(value="Not selected")
        self.money_account_var = tk.StringVar(value="No account selected")
        self.money_date_var = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d"))
        self.money_tx_kind_var = tk.StringVar(value="Check")
        self.money_effect_var = tk.StringVar(value="Debit")
        self.money_amount_var = tk.StringVar(value="")
        self.money_balance_var = tk.StringVar(value="—")
        self.money_description_var = tk.StringVar(value="")
        self.money_counterparty_var = tk.StringVar(value="No entity selected")
        self.money_status_var = tk.StringVar(value="Select Bank or Credit Card to begin.")
        # (was: self.money_zone3_title_var = ...)
        # (was: self.money_zone3_balance_var = ...)
        self.money_edit_tx_id = None
        self.money_tree_tx_map = {}

        shell = tk.Frame(self.root, bg=self.theme_dark_blue)
        shell.pack(expand=True, fill="both")

        self.build_standard_action_header(
            shell,
            title_text="CASH MANAGEMENT",
            show_return=True,
            show_logout=True,
        )

        panel = tk.LabelFrame(
            shell,
            text="Zone 1 | Record Money In / Out",
            bg=self.theme_dark_blue,
            fg=self.theme_dark_blue,
            font=("Helvetica", 12, "bold"),
            highlightthickness=1,
            highlightbackground=self.theme_green_line,
        )
        panel.pack(fill="x", padx=16, pady=(0, 8))

        # ── single-row field strip ───────────────────────────────────────────
        _lbl_font = ("Helvetica", 8, "bold")
        _val_font = ("Helvetica", 9)
        _btn_cfg = dict(bg="#1f5f8b", fg="white", relief="flat",
                        font=("Helvetica", 9, "bold"), padx=8, pady=4, cursor="hand2")

        fields_row = tk.Frame(panel, bg=self.theme_dark_blue)
        fields_row.pack(fill="x", padx=10, pady=(10, 4))

        def _col(label_text, padx=(0, 6)):
            c = tk.Frame(fields_row, bg=self.theme_dark_blue)
            c.pack(side="left", padx=padx, anchor="n")
            tk.Label(c, text=label_text, bg=self.theme_dark_blue,
                     fg=self.theme_dark_blue, font=_lbl_font).pack(anchor="w")
            return c

        # Account
        acct_col = _col("Bank or\nCredit Card")
        tk.Button(acct_col, text="Choose", command=self.money_select_account_scope,
              **_btn_cfg).pack(anchor="w")
        tk.Label(acct_col, textvariable=self.money_account_scope_var, bg=self.theme_green_light,
             fg="#1a3a1a", font=_val_font, wraplength=150, justify="left").pack(anchor="w")
        tk.Button(acct_col, text="Select Account", command=self.money_pick_financial_account,
                  **_btn_cfg).pack(anchor="w")
        tk.Label(acct_col, textvariable=self.money_account_var, bg=self.theme_green_light,
                 fg="#1a3a1a", font=_val_font, wraplength=150, justify="left").pack(anchor="w")

        # Separator spacer
        tk.Frame(fields_row, bg=self.theme_green_line, width=1).pack(side="left", fill="y", padx=(2, 6))

        # Date
        date_col = _col("Date")
        tk.Button(date_col, text="Pick Date",
                  command=lambda: self.open_calendar_popup(
                      self.money_date_var, include_time=False, title="Select Transaction Date"),
                  **_btn_cfg).pack(anchor="w")
        money_date_entry = tk.Entry(date_col, textvariable=self.money_date_var, width=12,
                        bg="white", fg="#1a3a1a", font=_val_font,
                        relief="solid", highlightthickness=1,
                        highlightbackground=self.theme_green_line)
        money_date_entry.pack(anchor="w")

        # Separator spacer
        tk.Frame(fields_row, bg=self.theme_green_line, width=1).pack(side="left", fill="y", padx=(2, 6))

        # Type
        type_col = _col("Type")
        tk.Button(type_col, text="Select", command=self.money_select_tx_kind,
                  **_btn_cfg).pack(anchor="w")
        tk.Label(type_col, textvariable=self.money_tx_kind_var, bg=self.theme_green_light,
                 fg="#1a3a1a", font=_val_font).pack(anchor="w")

        # Separator spacer
        tk.Frame(fields_row, bg=self.theme_green_line, width=1).pack(side="left", fill="y", padx=(2, 6))

        # Account effect
        bank_col = _col("Account\nEffect")
        tk.Label(bank_col, textvariable=self.money_effect_var, bg=self.theme_green_light,
             fg="#1a3a1a", font=("Helvetica", 10, "bold")).pack(anchor="w", pady=(8, 0))

        # Separator spacer
        tk.Frame(fields_row, bg=self.theme_green_line, width=1).pack(side="left", fill="y", padx=(2, 6))

        # Amount  (entry box — label is above, per request)
        amt_col = _col("Amount")
        money_amount_entry = tk.Entry(amt_col, textvariable=self.money_amount_var, width=14,
                          font=("Helvetica", 11), bg="white", fg="#1a3a1a")
        money_amount_entry.pack(anchor="w")

        # Separator spacer
        tk.Frame(fields_row, bg=self.theme_green_line, width=1).pack(side="left", fill="y", padx=(2, 6))

        # Description (max 20 chars)
        desc_col = _col("What For?")
        _vcmd = (panel.register(lambda s: len(s) <= 20), "%P")
        money_desc_entry = tk.Entry(desc_col, textvariable=self.money_description_var, width=16,
                                    font=("Helvetica", 11), bg="white", fg="#1a3a1a",
                                    validate="key", validatecommand=_vcmd)
        money_desc_entry.pack(anchor="w")

        # Operator flow: Enter advances through primary input fields, then records.
        self.bind_enter_navigation(
            [money_date_entry, money_amount_entry, money_desc_entry],
            on_submit=self.money_record_transaction,
        )

        # Separator spacer
        tk.Frame(fields_row, bg=self.theme_green_line, width=1).pack(side="left", fill="y", padx=(2, 6))

        # Who?
        tofrom_col = _col("Who?\n(Customer, Vendor, etc.)", padx=(0, 0))
        tk.Button(tofrom_col, text="Choose Person", command=self.money_pick_counterparty,
                  **_btn_cfg).pack(anchor="w")
        tk.Label(tofrom_col, textvariable=self.money_counterparty_var, bg=self.theme_green_light,
                 fg="#1a3a1a", font=_val_font, wraplength=150, justify="left").pack(anchor="w")

        # ── action / CRUD row directly under Zone 2 entry fields ─────────────
        helper_row = tk.Frame(panel, bg=self.theme_green_light)
        helper_row.pack(fill="x", padx=10, pady=(4, 0))
        tk.Label(
            helper_row,
            text="→ Bank types: CHECK / DEPOSIT. Credit Card types: CHARGE / PAYMENT.",
            bg=self.theme_green_light, fg="#5d4e37", font=("Helvetica", 8, "italic")
        ).pack(anchor="w")
        
        self.build_maintenance_crud_bar(
            panel,
            bg=self.theme_green_light,
            left_buttons=[
                {
                    "text": "RECORD TRANSACTION",
                    "command": self.money_record_transaction,
                    "bg": "#1e8449",
                    "width": 20,
                },
                {
                    "text": "CLEAR",
                    "command": self.money_clear_entry,
                    "bg": "#7f8c8d",
                    "width": 10,
                },
                {
                    "text": "MANAGE TRANSACTIONS",
                    "command": self.show_transaction_crud_screen,
                    "bg": "#16a085",
                    "width": 20,
                },
                {
                    "text": "BACK TO MAIN MENU",
                    "command": self.show_main_menu,
                    "bg": "#f39c12",
                    "width": 18,
                },
                {
                    "text": "PROFORMA TAX RETURN",
                    "command": self.show_proforma_income_tax_screen,
                    "bg": "#7d6608",
                    "width": 20,
                },
            ],
            right_buttons=[
                {
                    "text": "REFRESH",
                    "command": self.load_recent_money_transactions,
                    "bg": "#0ea5e9",
                    "width": 10,
                },
                {
                    "text": "RETURN TO TASK",
                    "command": self.return_to_task_selection_screen,
                    "bg": "#64748b",
                    "width": 14,
                },
            ],
            padx=6,
            pady=(6, 2),
        )

        status_row = tk.Frame(panel, bg=self.theme_green_light)
        status_row.pack(fill="x", padx=10, pady=(0, 8))
        tk.Label(status_row, textvariable=self.money_status_var, bg=self.theme_green_light,
                 fg="#1a3a1a", font=("Helvetica", 10, "bold"), anchor="w").pack(side="left")

        # ── Zone 2 financial account registry ────────────────────────────────
        recent_frame = tk.LabelFrame(
            shell,
            text="Zone 2 | Financial Account Registry",
            bg=self.theme_green_light,
            fg=self.theme_green_dark,
            font=("Helvetica", 12, "bold"),
            highlightthickness=1,
            highlightbackground=self.theme_green_line,
        )
        recent_frame.pack(fill="both", expand=True, padx=16, pady=(0, 10))

        # Zone 3: removed zone3_header and related labels

        cols = ("date", "kind", "amount", "balance", "description", "counterparty")
        money_style = ttk.Style()
        money_style.configure("Money.Treeview", font=("Helvetica", 10), rowheight=24)
        money_style.configure("Money.Treeview.Heading", font=("Helvetica", 10, "bold"))
        self.money_recent_tree = ttk.Treeview(recent_frame, columns=cols, show="tree headings", selectmode="browse", style="Money.Treeview")
        self.money_recent_tree.heading("#0", text="Bank / Credit Card / Transaction")
        self.money_recent_tree.heading("date", text="Date")
        self.money_recent_tree.heading("kind", text="Type")
        self.money_recent_tree.heading("amount", text="Amount")
        self.money_recent_tree.heading("balance", text="Balance")
        self.money_recent_tree.heading("description", text="Description")
        self.money_recent_tree.heading("counterparty", text="To / From")
        self.money_recent_tree.column("#0", width=260, minwidth=220, anchor="w", stretch=True)
        self.money_recent_tree.column("date", width=110, minwidth=90, anchor="center", stretch=False)
        self.money_recent_tree.column("kind", width=95, minwidth=80, anchor="center", stretch=False)
        self.money_recent_tree.column("amount", width=110, minwidth=90, anchor="e", stretch=False)
        self.money_recent_tree.column("balance", width=110, minwidth=90, anchor="e", stretch=False)
        self.money_recent_tree.column("description", width=220, minwidth=180, anchor="w", stretch=True)
        self.money_recent_tree.column("counterparty", width=220, minwidth=180, anchor="w", stretch=True)
        self.money_recent_tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        self.money_recent_tree.bind("<Double-Button-1>", self.money_load_transaction_from_registry)
        self.money_recent_tree.bind("<Return>", self.money_load_transaction_from_registry)

        tree_scroll = ttk.Scrollbar(recent_frame, orient="vertical", command=self.money_recent_tree.yview)
        tree_scroll.pack(side="right", fill="y", padx=(0, 8), pady=8)
        tree_hscroll = ttk.Scrollbar(recent_frame, orient="horizontal", command=self.money_recent_tree.xview)
        tree_hscroll.pack(side="bottom", fill="x", padx=(8, 8), pady=(0, 8))
        self.money_recent_tree.configure(yscrollcommand=tree_scroll.set, xscrollcommand=tree_hscroll.set)

        self.load_recent_money_transactions()

    def ensure_money_intake_schema(self):
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS money_transactions (
                    tx_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_user_id TEXT NOT NULL,
                    tx_date TEXT NOT NULL,
                    tx_kind TEXT NOT NULL,
                    account_effect TEXT,
                    amount TEXT NOT NULL,
                    description TEXT,
                    account_peo_id INTEGER,
                    counterparty_peo_id INTEGER,
                    source_peo_id INTEGER,
                    destination_peo_id INTEGER,
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
                )
                """
            )
            # Migration: add description column if not present (existing databases)
            try:
                cursor.execute("ALTER TABLE money_transactions ADD COLUMN description TEXT")
            except Exception:
                pass  # column already exists
            # Migration: add running_balance column if not present
            try:
                cursor.execute("ALTER TABLE money_transactions ADD COLUMN running_balance TEXT")
            except Exception:
                pass  # column already exists
            # Migration: add account_effect column if not present
            try:
                cursor.execute("ALTER TABLE money_transactions ADD COLUMN account_effect TEXT")
            except Exception:
                pass  # column already exists
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS money_account_balances (
                    balance_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_user_id TEXT NOT NULL,
                    account_peo_id INTEGER NOT NULL,
                    balance TEXT NOT NULL DEFAULT '0.00',
                    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                    UNIQUE(owner_user_id, account_peo_id)
                )
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_money_transactions_owner_date
                ON money_transactions(owner_user_id, tx_date, tx_id)
                """
            )
            conn.commit()
            cursor.close()
            conn.close()
        except Exception as e:
            self.log_error(f"ensure_money_intake_schema: {e}")

    def money_get_account_balance(self, conn, account_peo_id):
        """Return current balance Decimal for account_peo_id (0.00 if none)."""
        owner = self.get_active_owner_user()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT balance FROM money_account_balances WHERE owner_user_id=? AND account_peo_id=?",
            (owner, int(account_peo_id)),
        )
        row = cursor.fetchone()
        cursor.close()
        return Decimal(row[0]) if row else Decimal("0.00")

    def money_update_account_balance(self, conn, account_peo_id, new_balance):
        """Upsert account balance."""
        owner = self.get_active_owner_user()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO money_account_balances (owner_user_id, account_peo_id, balance, updated_at)
            VALUES (?, ?, ?, datetime('now', 'localtime'))
            ON CONFLICT(owner_user_id, account_peo_id) DO UPDATE SET
                balance = excluded.balance,
                updated_at = excluded.updated_at
            """,
            (owner, int(account_peo_id), f"{new_balance:.2f}"),
        )
        cursor.close()

    def money_recalculate_account_balances(self, conn, account_peo_id):
        """Rebuild running balances in transaction-date order for one account."""
        owner = self.get_active_owner_user()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT tx_id, tx_kind, amount
            FROM money_transactions
            WHERE owner_user_id = ?
              AND account_peo_id = ?
            ORDER BY tx_date ASC, tx_id ASC
            """,
            (owner, int(account_peo_id)),
        )
        running_balance = Decimal("0.00")
        for tx_id, tx_kind, amount_text in cursor.fetchall():
            try:
                amount_value = Decimal(str(amount_text or "0.00"))
            except Exception:
                amount_value = Decimal("0.00")
            if self.money_kind_increases_account(tx_kind):
                running_balance += amount_value
            else:
                running_balance -= amount_value
            cursor.execute(
                "UPDATE money_transactions SET running_balance = ? WHERE tx_id = ?",
                (f"{running_balance:.2f}", int(tx_id)),
            )
        cursor.close()
        self.money_update_account_balance(conn, account_peo_id, running_balance)
        return running_balance

    def money_get_tx_options(self, account_scope=None):
        scope = str(account_scope or "").strip().lower()
        if scope == "credit card":
            return ["Charge", "Payment"]
        return ["Check", "Deposit"]

    def money_scope_to_type_label(self, account_scope):
        scope = str(account_scope or "").strip().lower()
        if scope == "credit card":
            return "ccard"
        if scope == "bank":
            return "bank"
        return ""

    def money_kind_increases_account(self, tx_kind):
        return self.money_kind_sign(tx_kind) > 0

    def money_kind_sign(self, tx_kind):
        """Return +1 for account-increasing kinds, -1 for decreasing kinds, 0 when unknown."""
        kind = str(tx_kind or "").strip()
        if kind in ("Deposit", "Charge"):
            return 1
        if kind in ("Check", "Payment"):
            return -1
        return 0

    def money_validate_kind_for_scope(self, tx_kind, account_scope):
        """Ensure transaction kind is valid for selected account scope."""
        kind = str(tx_kind or "").strip()
        scope = str(account_scope or "").strip()
        if scope == "Credit Card":
            return kind in ("Charge", "Payment")
        if scope == "Bank":
            return kind in ("Check", "Deposit")
        return kind in ("Check", "Deposit", "Charge", "Payment")

    def money_account_effect_for_kind(self, tx_kind):
        sign = self.money_kind_sign(tx_kind)
        return "Credit" if sign > 0 else "Debit"

    def money_select_account_scope(self):
        selected = self.choose_from_list_dialog("Bank or Credit Card", ["Bank", "Credit Card"])
        if not selected:
            return
        scope = str(selected)
        self.money_account_scope_var.set(scope)
        options = self.money_get_tx_options(scope)
        if self.money_tx_kind_var.get() not in options:
            self.money_tx_kind_var.set(options[0])
        self.money_effect_var.set(self.money_account_effect_for_kind(self.money_tx_kind_var.get()))
        self.money_status_var.set(f"{scope} selected. Next choose an account.")

    def get_money_financial_accounts(self, account_scope=None):
        conn = None
        cursor = None
        try:
            conn = self._db()
            cursor = conn.cursor()
            owner = self.get_active_owner_user()
            cursor.execute(
                """
                SELECT p.peo_id,
                       TRIM(COALESCE(p.name, '')) AS name,
                      TRIM(COALESCE(qt.qualifier_text, '')) AS type_name,
                      TRIM(COALESCE(p.credit_limit, '')) AS credit_limit
                FROM peo p
                LEFT JOIN qualifiers qt
                       ON qt.qualifier_id = p.peo_type_id
                      AND qt.parent_table = 'peo'
                      AND qt.qualifier_kind = 'Type'
                WHERE COALESCE(p.owner_user_id, '') = ?
                  AND TRIM(COALESCE(p.name, '')) <> ''
                ORDER BY name COLLATE NOCASE ASC, p.peo_id ASC
                """,
                (owner,),
            )
            expected_type = self.money_scope_to_type_label(account_scope)
            def _norm_type(value):
                return re.sub(r"[^a-z0-9]", "", str(value or "").strip().lower())
            rows = []
            for row in cursor.fetchall():
                peo_id = int(row[0])
                name = str(row[1]).strip() or f"PEO {peo_id}"
                type_name = str(row[2]).strip()
                credit_limit_text = str(row[3]).strip()

                if expected_type:
                    normalized = _norm_type(type_name)
                    if expected_type == "ccard":
                        if normalized not in ("ccard", "creditcard"):
                            continue
                    elif expected_type == "bank":
                        if normalized not in ("bank", "bankaccount"):
                            continue
                    elif normalized != _norm_type(expected_type):
                        continue

                rows.append((peo_id, name, type_name, credit_limit_text))
            return rows
        except Exception as e:
            self.log_error(f"get_money_financial_accounts: {e}")
            return []
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def get_money_peo_entities(self):
        conn = None
        cursor = None
        try:
            conn = self._db()
            cursor = conn.cursor()
            owner = self.get_active_owner_user()
            cursor.execute(
                """
                SELECT p.peo_id,
                       TRIM(COALESCE(p.name, '')) AS name,
                       TRIM(COALESCE(q.qualifier_text, '')) AS type_name
                FROM peo p
                LEFT JOIN qualifiers q
                       ON q.qualifier_id = p.peo_type_id
                      AND q.parent_table = 'peo'
                      AND q.qualifier_kind = 'Type'
                WHERE COALESCE(p.owner_user_id, '') = ?
                  AND TRIM(COALESCE(p.name, '')) <> ''
                ORDER BY name COLLATE NOCASE ASC, p.peo_id ASC
                """,
                (owner,),
            )
            rows = []
            for row in cursor.fetchall():
                peo_id = int(row[0])
                name = str(row[1]).strip() or f"PEO {peo_id}"
                type_name = str(row[2]).strip()
                rows.append((peo_id, name, type_name))
            return rows
        except Exception as e:
            self.log_error(f"get_money_peo_entities: {e}")
            return []
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def choose_from_list_dialog(self, title, items, display_builder=None):
        if not items:
            return None
        selected = {"value": None}
        popup = tk.Toplevel(self.root)
        popup.title(title)
        popup.transient(self.root)
        popup.grab_set()
        popup.configure(bg=self.theme_green_light)
        popup.resizable(False, False)

        frame = tk.Frame(popup, bg=self.theme_green_light, padx=10, pady=10)
        frame.pack(fill="both", expand=True)

        labels = []
        for item in items:
            text = display_builder(item) if display_builder else str(item)
            labels.append(text)

        # Size listbox to content: width = longest label, height = item count (max 20)
        max_chars = max((len(t) for t in labels), default=20)
        lb_width = min(max(max_chars + 2, 20), 80)
        lb_height = min(len(labels), 20)

        listbox = tk.Listbox(frame, font=("Helvetica", 11), activestyle="dotbox",
                             width=lb_width, height=lb_height)
        listbox.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=listbox.yview)
        scroll.pack(side="right", fill="y")
        listbox.configure(yscrollcommand=scroll.set)

        for text in labels:
            listbox.insert(tk.END, text)

        buttons = tk.Frame(popup, bg=self.theme_green_light)
        buttons.pack(fill="x", padx=10, pady=(0, 10))

        def commit():
            sel = listbox.curselection()
            if not sel:
                return
            idx = int(sel[0])
            if 0 <= idx < len(items):
                selected["value"] = items[idx]
            popup.destroy()

        def cancel():
            popup.destroy()

        tk.Button(buttons, text="Select", command=commit, bg="#1e8449", fg="white", relief="flat", padx=12, pady=5).pack(side="left")
        tk.Button(buttons, text="Cancel", command=cancel, bg="#7f8c8d", fg="white", relief="flat", padx=12, pady=5).pack(side="right")

        listbox.bind("<Double-Button-1>", lambda _event: commit())
        listbox.focus_set()

        # Center over parent after layout is computed
        popup.update_idletasks()
        pw = popup.winfo_width()
        ph = popup.winfo_height()
        rx = self.root.winfo_rootx() + (self.root.winfo_width() - pw) // 2
        ry = self.root.winfo_rooty() + (self.root.winfo_height() - ph) // 2
        popup.geometry(f"+{max(0, rx)}+{max(0, ry)}")

        popup.wait_window()
        return selected["value"]

    def money_pick_financial_account(self):
        selected_scope = str(self.money_account_scope_var.get() or "").strip()
        if selected_scope not in ("Bank", "Credit Card"):
            self.money_select_account_scope()
            selected_scope = str(self.money_account_scope_var.get() or "").strip()
        if selected_scope not in ("Bank", "Credit Card"):
            self.money_status_var.set("Select Bank or Credit Card first.")
            return

        items = self.get_money_financial_accounts(selected_scope)
        if not items:
            messagebox.showwarning(
                "Money",
                f"No peo records with Type = {self.money_scope_to_type_label(selected_scope).upper()} were found.",
            )
            return
        selected = self.choose_from_list_dialog(
            f"Select {selected_scope} Account",
            items,
            display_builder=lambda row: f"{row[1]} (ID {row[0]}) [Type: {row[2] or 'None'}]",
        )
        if not selected:
            return
        self.money_account_id = int(selected[0])
        self.money_account_var.set(f"{selected[1]} (ID {selected[0]})")
        tx_options = self.money_get_tx_options(selected_scope)
        if self.money_tx_kind_var.get() not in tx_options:
            self.money_tx_kind_var.set(tx_options[0])
        self.money_effect_var.set(self.money_account_effect_for_kind(self.money_tx_kind_var.get()))
        conn = None
        try:
            conn = self._db()
            bal = self.money_get_account_balance(conn, self.money_account_id)
            self.money_balance_var.set(f"${bal:.2f}")
            # Zone 3: removed money_zone3_balance_var.set
        except Exception:
            self.money_balance_var.set("—")
            # Zone 3: removed money_zone3_balance_var.set
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
        self.load_recent_money_transactions()
        self.money_status_var.set(f"{selected_scope} account selected. Continue with Date and Type.")

    def money_pick_counterparty(self):
        items = self.get_money_peo_entities()
        items = [row for row in items if str(row[2] or "").strip().lower() != "financial"]
        if not items:
            messagebox.showwarning("Money", "No contact records were found in peo.")
            return
        selected = self.choose_from_list_dialog(
            "Select To / From Entity",
            items,
            display_builder=lambda row: f"{row[1]} (ID {row[0]})",
        )
        if not selected:
            return
        self.money_counterparty_id = int(selected[0])
        self.money_counterparty_var.set(f"{selected[1]} (ID {selected[0]})")
        self.money_status_var.set("To / From contact selected.")

    def show_coa_mapping_dialog_for_entity(self, peo_id):
        """Show the COA mapping dialog with a specific person/entity pre-selected."""
        self.ensure_chart_of_accounts_schema()
        self.ensure_sqlite_record_maintenance_schema()
        dlg = tk.Toplevel(self.root)
        dlg.title("Link People to Spending Categories")
        dlg.geometry("700x600")
        dlg.configure(bg=self.theme_green_light)
        dlg.transient(self.root)

        # Header
        hdr = tk.Frame(dlg, bg=self.theme_green_dark)
        hdr.pack(fill="x", padx=10, pady=(10, 6))
        tk.Label(
            hdr, text="Link People and Businesses to Spending Categories",
            fg="white", bg=self.theme_green_dark, font=("Helvetica", 12, "bold"), pady=6
        ).pack()

        # Main area
        main = tk.Frame(dlg, bg=self.theme_green_light)
        main.pack(fill="both", expand=True, padx=10, pady=10)

        # Section 1: Select Person
        peo_frame = tk.LabelFrame(
            main, text="Step 1: Choose a Person or Business",
            bg=self.theme_green_light, fg=self.theme_green_dark,
            font=("Helvetica", 11, "bold"), padx=10, pady=10
        )
        peo_frame.pack(fill="x", pady=(0, 10))

        peo_var = tk.StringVar(value="Choose from list...")
        peo_items = self.get_money_peo_entities()
        peo_list = [f"{row[1]} (ID {row[0]})" for row in peo_items]

        def update_peo(selection_str):
            for row in peo_items:
                if f"{row[1]} (ID {row[0]})" == selection_str:
                    dlg.selected_peo_id = int(row[0])
                    update_current_mappings()
                    break

        peo_dropdown = ttk.Combobox(
            peo_frame, textvariable=peo_var, values=peo_list, state="readonly", width=50
        )
        peo_dropdown.pack(anchor="w")
        peo_dropdown.bind("<<ComboboxSelected>>", lambda e: update_peo(peo_var.get()))

        # Pre-select the entity
        for row in peo_items:
            if int(row[0]) == peo_id:
                peo_var.set(f"{row[1]} (ID {row[0]})")
                dlg.selected_peo_id = int(row[0])
                break

        # Section 2: Current Links
        map_frame = tk.LabelFrame(
            main, text="Step 2: Categories Linked to This Person",
            bg=self.theme_green_light, fg=self.theme_green_dark,
            font=("Helvetica", 11, "bold"), padx=10, pady=10
        )
        map_frame.pack(fill="both", expand=True, pady=(0, 10))

        map_tree = ttk.Treeview(map_frame, columns=("coa_num", "coa_name", "map_type"), height=8)
        map_tree.heading("#0", text="Mapping ID")
        map_tree.heading("coa_num", text="Category Number")
        map_tree.heading("coa_name", text="Category Name")
        map_tree.heading("map_type", text="Type (Income/Expense)")
        map_tree.column("#0", width=80, anchor="center")
        map_tree.column("coa_num", width=120, anchor="center")
        map_tree.column("coa_name", width=250, anchor="w")
        map_tree.column("map_type", width=100, anchor="center")
        map_tree.pack(fill="both", expand=True)

        map_scroll = ttk.Scrollbar(map_frame, orient="vertical", command=map_tree.yview)
        map_scroll.pack(side="right", fill="y")
        map_tree.configure(yscrollcommand=map_scroll.set)

        def update_current_mappings():
            map_tree.delete(*map_tree.get_children())
            peo_id_val = getattr(dlg, "selected_peo_id", None)
            if peo_id_val:
                mappings = self.get_coa_mapping_for_peo(peo_id_val)
                display_type_map = {"Revenue": "Income", "Expense": "Spending"}
                for i, (_coa_id, coa_num, coa_name, map_type) in enumerate(mappings):
                    display_type = display_type_map.get(map_type, map_type)
                    map_tree.insert("", "end", text=str(i + 1), values=(coa_num, coa_name, display_type))

        # Section 3: Add New Link
        add_frame = tk.LabelFrame(
            main, text="Step 3: Add a New Category Link",
            bg=self.theme_green_light, fg=self.theme_green_dark,
            font=("Helvetica", 11, "bold"), padx=10, pady=10
        )
        add_frame.pack(fill="x", pady=(0, 10))

        coa_frame = tk.Frame(add_frame, bg=self.theme_green_light)
        coa_frame.pack(fill="x", pady=(0, 6))
        tk.Label(coa_frame, text="Which category?", bg=self.theme_green_light, fg=self.theme_green_dark, font=("Helvetica", 10, "bold")).pack(side="left")
        coa_var = tk.StringVar(value="Choose a category...")
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, acct_number, acct_name FROM p_coa ORDER BY acct_number",
            )
            coa_items = [(row[0], f"{row[1]}: {row[2]}") for row in cursor.fetchall()]
            cursor.close()
            conn.close()
            coa_list = [item[1] for item in coa_items]
        except Exception:
            coa_items = []
            coa_list = []

        coa_dropdown = ttk.Combobox(coa_frame, textvariable=coa_var, values=coa_list, state="readonly", width=60)
        coa_dropdown.pack(side="left", padx=(10, 0), fill="x", expand=True)

        type_frame = tk.Frame(add_frame, bg=self.theme_green_light)
        type_frame.pack(fill="x", pady=6)
        tk.Label(type_frame, text="Is this Income or Spending?", bg=self.theme_green_light, fg=self.theme_green_dark, font=("Helvetica", 10, "bold")).pack(side="left")
        type_var = tk.StringVar(value="Spending")
        type_dropdown = ttk.Combobox(
            type_frame, textvariable=type_var,
            values=["Income", "Spending"], state="readonly", width=20
        )
        type_dropdown.pack(side="left", padx=(10, 0))

        def add_mapping():
            peo_id_val = getattr(dlg, "selected_peo_id", None)
            if not peo_id_val:
                messagebox.showwarning("Link Category", "Please choose a person or business first.")
                return
            coa_selection = coa_var.get()
            if not coa_selection or coa_selection == "Choose a category...":
                messagebox.showwarning("Link Category", "Please choose a category.")
                return
            coa_id = next((item[0] for item in coa_items if item[1] == coa_selection), None)
            if not coa_id:
                messagebox.showwarning("Link Category", "Invalid category selection.")
                return
            user_type = type_var.get()
            db_type_map = {"Income": "Revenue", "Spending": "Expense"}
            mapping_type = db_type_map.get(user_type, user_type)
            if self.set_peo_coa_mapping(peo_id_val, coa_id, mapping_type):
                messagebox.showinfo("Link Category", "Category linked successfully!")
                update_current_mappings()
            else:
                messagebox.showerror("Link Category", "Failed to link category.")

        tk.Button(
            add_frame, text="ADD LINK", command=add_mapping,
            bg="#1e8449", fg="white", relief="flat", font=("Helvetica", 10, "bold"), padx=12, pady=4
        ).pack(anchor="w", pady=(6, 0))

        update_current_mappings()

    def money_registry_select_account(self, _event=None):
        tree = getattr(self, "money_recent_tree", None)
        if tree is None:
            return
        selection = tree.selection()
        if not selection:
            return
        item = tree.item(selection[0])
        values = item.get("values", [])
        if len(values) < 4:
            return
        try:
            peo_id = int(values[3])
        except Exception:
            return
        account_name = str(values[0] or "").strip()
        account_type = str(values[1] or "").strip()
        balance_text = str(values[2] or "").strip()
        self.money_account_id = peo_id
        self.money_account_var.set(f"{account_name} (ID {peo_id})")
        self.money_balance_var.set(balance_text or "—")
        self.money_status_var.set(f"Registry selected: {account_name} [{account_type}].")

    def money_select_tx_kind(self):
        account_scope = str(self.money_account_scope_var.get() or "").strip()
        if account_scope in ("Bank", "Credit Card"):
            options = self.money_get_tx_options(account_scope)
            selected = self.choose_from_list_dialog("Select Transaction Type", options)
        else:
            # Allow Type-first operation and infer account scope from the selected kind.
            options = ["Check", "Deposit", "Charge", "Payment"]
            selected = self.choose_from_list_dialog("Select Transaction Type", options)
            if not selected:
                return
            selected_scope = "Credit Card" if str(selected) in ("Charge", "Payment") else "Bank"
            self.money_account_scope_var.set(selected_scope)

        if not selected:
            return
        self.money_tx_kind_var.set(str(selected))
        self.money_effect_var.set(self.money_account_effect_for_kind(selected))
        current_scope = str(self.money_account_scope_var.get() or "").strip()
        self.money_status_var.set(f"Transaction type selected. Scope: {current_scope}. Now choose account.")

    def money_select_bank_kind(self):
        # Retained for backward compatibility with older button bindings.
        self.money_status_var.set("Account effect is derived from the selected transaction type.")

    def money_clear_entry(self):
        self.money_account_id = None
        self.money_counterparty_id = None
        self.money_edit_tx_id = None
        self.money_account_scope_var.set("Not selected")
        self.money_account_var.set("No account selected")
        self.money_date_var.set(datetime.now().strftime("%Y-%m-%d"))
        self.money_tx_kind_var.set("Check")
        self.money_effect_var.set("Debit")
        self.money_amount_var.set("")
        self.money_balance_var.set("—")
        self.money_description_var.set("")
        self.money_counterparty_var.set("No entity selected")
        # Zone 3: removed money_zone3_title_var and money_zone3_balance_var set
        self.load_recent_money_transactions()
        self.money_status_var.set("Cleared. Start with Bank or Credit Card.")

    def money_load_transaction_from_registry(self, _event=None):
        tree = getattr(self, "money_recent_tree", None)
        if tree is None:
            return
        selection = tree.selection()
        if not selection:
            return
        item_id = selection[0]
        tx_info = getattr(self, "money_tree_tx_map", {}).get(item_id)
        if not tx_info:
            return

        tx_id = int(tx_info.get("tx_id") or 0)
        if tx_id <= 0:
            return

        account_id = int(tx_info.get("account_id") or 0)
        account_name = str(tx_info.get("account_name") or "").strip() or f"PEO {account_id}"
        tx_kind = str(tx_info.get("tx_kind") or "").strip()
        tx_date = str(tx_info.get("tx_date") or "").strip()
        tx_amount = str(tx_info.get("amount") or "").strip()
        tx_desc = str(tx_info.get("description") or "").strip()
        counterparty_id = int(tx_info.get("counterparty_id") or 0)
        counterparty_name = str(tx_info.get("counterparty_name") or "").strip()

        self.money_edit_tx_id = tx_id
        self.money_account_id = account_id if account_id > 0 else None
        self.money_account_var.set(f"{account_name} (ID {account_id})" if account_id > 0 else "No account selected")
        inferred_scope = "Credit Card" if tx_kind in ("Charge", "Payment") else "Bank"
        self.money_account_scope_var.set(inferred_scope)
        self.money_tx_kind_var.set(tx_kind or self.money_tx_kind_var.get())
        self.money_effect_var.set(self.money_account_effect_for_kind(self.money_tx_kind_var.get()))
        if tx_date:
            self.money_date_var.set(tx_date)
        if tx_amount:
            self.money_amount_var.set(tx_amount)
        self.money_description_var.set(tx_desc)

        if counterparty_id > 0:
            display_name = counterparty_name or f"PEO {counterparty_id}"
            self.money_counterparty_id = counterparty_id
            self.money_counterparty_var.set(f"{display_name} (ID {counterparty_id})")
        else:
            self.money_counterparty_id = None
            self.money_counterparty_var.set("No entity selected")

        self.money_status_var.set(
            f"Editing TX #{tx_id}. Adjust fields, then press RECORD TRANSACTION to save changes."
        )

    def money_record_transaction(self):
        def _resolve_peo_id_from_label(raw_label):
            label = str(raw_label or "").strip()
            if not label:
                return None

            m = re.search(r"\(ID\s*(\d+)\)", label, flags=re.IGNORECASE)
            if m:
                try:
                    return int(m.group(1))
                except Exception:
                    pass

            # Fallback: derive candidate name and resolve in peo for active owner.
            name_candidate = re.sub(r"\s*\(ID\s*\d+\)\s*", "", label, flags=re.IGNORECASE).strip()
            if not name_candidate:
                return None
            conn = None
            cursor = None
            try:
                conn = self._db()
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT peo_id
                    FROM peo
                    WHERE COALESCE(owner_user_id, '') = ?
                      AND TRIM(COALESCE(name, '')) = ?
                    ORDER BY peo_id ASC
                    LIMIT 1
                    """,
                    (self.get_active_owner_user(), name_candidate),
                )
                row = cursor.fetchone()
                return int(row[0]) if row else None
            except Exception:
                return None
            finally:
                if cursor is not None:
                    try:
                        cursor.close()
                    except Exception:
                        pass
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass

        # Defensive recovery: if an ID was visually selected but in-memory state was lost,
        # recover from the displayed "(ID n)" label so RECORD can proceed.
        if self.money_account_id is None:
            account_label = str(self.money_account_var.get() if hasattr(self, "money_account_var") else "").strip()
            self.money_account_id = _resolve_peo_id_from_label(account_label)

        # If scope was not explicitly chosen, infer it from transaction type.
        account_scope = str(self.money_account_scope_var.get() or "").strip()
        tx_kind_hint = str(self.money_tx_kind_var.get() or "").strip()
        if account_scope not in ("Bank", "Credit Card"):
            if tx_kind_hint in ("Charge", "Payment"):
                account_scope = "Credit Card"
                self.money_account_scope_var.set(account_scope)
            elif tx_kind_hint in ("Check", "Deposit"):
                account_scope = "Bank"
                self.money_account_scope_var.set(account_scope)

        # Operator convenience: if only one account matches current scope, auto-select it.
        if self.money_account_id is None and account_scope in ("Bank", "Credit Card"):
            try:
                candidates = self.get_money_financial_accounts(account_scope)
            except Exception:
                candidates = []
            if len(candidates) == 1:
                only = candidates[0]
                self.money_account_id = int(only[0])
                self.money_account_var.set(f"{only[1]} (ID {only[0]})")

        # Final fallback: if exactly one financial account exists overall, use it.
        if self.money_account_id is None:
            try:
                all_candidates = self.get_money_financial_accounts("")
            except Exception:
                all_candidates = []
            if len(all_candidates) == 1:
                only = all_candidates[0]
                self.money_account_id = int(only[0])
                self.money_account_var.set(f"{only[1]} (ID {only[0]})")

        if self.money_account_id is None:
            messagebox.showwarning("Money", "Select Bank/Credit Card account first.")
            return

        if self.money_counterparty_id is None:
            counterparty_label = str(self.money_counterparty_var.get() if hasattr(self, "money_counterparty_var") else "").strip()
            self.money_counterparty_id = _resolve_peo_id_from_label(counterparty_label)
        if self.money_counterparty_id is None:
            self.money_status_var.set("Unable to resolve selected To/From contact. Please choose again.")
            messagebox.showwarning("Money", "Please choose who this money is from or to.")
            return

        tx_date = str(self.money_date_var.get() or "").strip()
        try:
            datetime.strptime(tx_date, "%Y-%m-%d")
        except Exception:
            messagebox.showwarning("Money", "Date must be YYYY-MM-DD.")
            return

        account_scope = str(self.money_account_scope_var.get() or "").strip()
        tx_default = self.money_get_tx_options(account_scope)[0]
        tx_kind = str(self.money_tx_kind_var.get() or "").strip() or tx_default
        if not self.money_validate_kind_for_scope(tx_kind, account_scope):
            messagebox.showwarning(
                "Money",
                f"Transaction type '{tx_kind}' is not valid for scope '{account_scope}'.\n"
                f"Bank: Check/Deposit | Credit Card: Charge/Payment."
            )
            return
        account_effect = self.money_account_effect_for_kind(tx_kind)

        amount_text = str(self.money_amount_var.get() or "").strip()
        try:
            amount_value = Decimal(amount_text)
        except Exception:
            messagebox.showwarning("Money", "Amount must be a valid number.")
            return
        if amount_value <= 0:
            messagebox.showwarning("Money", "Amount must be greater than zero.")
            return

        sign = self.money_kind_sign(tx_kind)
        if sign == 0:
            messagebox.showwarning("Money", f"Unknown transaction type '{tx_kind}'.")
            return

        if sign > 0:
            source_id = int(self.money_counterparty_id)
            destination_id = int(self.money_account_id)
        else:
            source_id = int(self.money_account_id)
            destination_id = int(self.money_counterparty_id)

        description = str(self.money_description_var.get() or "").strip()[:20]

        try:
            # Edit existing transaction from Zone 2 selection.
            if int(getattr(self, "money_edit_tx_id", 0) or 0) > 0:
                tx_id = int(self.money_edit_tx_id)
                conn = self._db()
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT account_peo_id FROM money_transactions WHERE tx_id = ? AND owner_user_id = ?",
                    (tx_id, self.get_active_owner_user()),
                )
                existing = cursor.fetchone()
                if not existing:
                    cursor.close()
                    conn.close()
                    messagebox.showerror("Money", f"Transaction #{tx_id} was not found for update.")
                    return
                old_account_id = int(existing[0] or 0)

                cursor.execute(
                    """
                    UPDATE money_transactions
                    SET tx_date = ?,
                        tx_kind = ?,
                        account_effect = ?,
                        amount = ?,
                        description = ?,
                        account_peo_id = ?,
                        counterparty_peo_id = ?,
                        source_peo_id = ?,
                        destination_peo_id = ?
                    WHERE tx_id = ? AND owner_user_id = ?
                    """,
                    (
                        tx_date,
                        tx_kind,
                        account_effect,
                        f"{amount_value:.2f}",
                        description,
                        int(self.money_account_id),
                        int(self.money_counterparty_id),
                        source_id,
                        destination_id,
                        tx_id,
                        self.get_active_owner_user(),
                    ),
                )

                new_bal = self.money_recalculate_account_balances(conn, int(self.money_account_id))
                if old_account_id > 0 and old_account_id != int(self.money_account_id):
                    self.money_recalculate_account_balances(conn, old_account_id)
                conn.commit()
                cursor.close()
                conn.close()

                self.money_edit_tx_id = None
                self.money_balance_var.set(f"${new_bal:.2f}")
            # Zone 3: removed money_zone3_balance_var.set
                self.money_status_var.set(
                    f"Updated TX #{tx_id}: {tx_kind} ${amount_value:.2f}. Balance: ${new_bal:.2f}"
                )
                self.money_amount_var.set("")
                self.money_description_var.set("")
                self.load_recent_money_transactions()
                return

            new_bal = None
            for attempt in range(4):
                conn = None
                cursor = None
                try:
                    conn = self._db()
                    conn.isolation_level = None  # manual transaction control
                    conn.execute("BEGIN IMMEDIATE")
                    cursor = conn.cursor()

                    cursor.execute(
                        """
                        INSERT INTO money_transactions (
                            owner_user_id, tx_date, tx_kind, account_effect, amount,
                            description,
                            account_peo_id, counterparty_peo_id, source_peo_id, destination_peo_id,
                            running_balance
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            self.get_active_owner_user(),
                            tx_date,
                            tx_kind,
                            account_effect,
                            f"{amount_value:.2f}",
                            description,
                            int(self.money_account_id),
                            int(self.money_counterparty_id),
                            source_id,
                            destination_id,
                            "",
                        ),
                    )

                    new_bal = self.money_recalculate_account_balances(conn, self.money_account_id)
                    conn.execute("COMMIT")
                    break
                except sqlite3.OperationalError as lock_exc:
                    if conn is not None:
                        try:
                            conn.execute("ROLLBACK")
                        except Exception:
                            pass
                    msg = str(lock_exc).lower()
                    is_transient_lock = ("locked" in msg) or ("busy" in msg)
                    if is_transient_lock and attempt < 3:
                        self.log_debug(
                            f"money_record_transaction: transient lock (attempt {attempt + 1}/4); retrying"
                        )
                        time.sleep(0.15 * (attempt + 1))
                        continue
                    raise
                except Exception:
                    if conn is not None:
                        try:
                            conn.execute("ROLLBACK")
                        except Exception:
                            pass
                    raise
                finally:
                    if cursor is not None:
                        try:
                            cursor.close()
                        except Exception:
                            pass
                    if conn is not None:
                        try:
                            conn.close()
                        except Exception:
                            pass

            if new_bal is None:
                raise sqlite3.OperationalError("Unable to record transaction due to persistent SQLite lock.")

            self.money_balance_var.set(f"${new_bal:.2f}")
        # Zone 3: removed money_zone3_balance_var.set
            self.money_status_var.set(
                f"Recorded: {tx_kind} ${amount_value:.2f} — account {account_effect.lower()}ed. Balance: ${new_bal:.2f}"
            )
            self.money_amount_var.set("")
            self.money_description_var.set("")
            self.load_recent_money_transactions()
        except Exception as e:
            messagebox.showerror("Money", f"Unable to record transaction: {e}")

    def load_recent_money_transactions(self):
        tree = getattr(self, "money_recent_tree", None)
        if tree is None:
            return
        conn = None
        cursor = None
        try:
            tree.delete(*tree.get_children())
            self.money_tree_tx_map = {}
            accounts = self.get_money_financial_accounts()
            if not accounts:
                tree.insert("", "end", text="", values=("", "", "", "", "No bank or credit card accounts found.", ""))
                return

            owner = self.get_active_owner_user()
            conn = self._db()
            cursor = conn.cursor()
            for peo_id, name, type_name, credit_limit_text in accounts:
                cursor.execute(
                    """
                    SELECT m.tx_date,
                           m.tx_kind,
                           m.amount,
                           TRIM(COALESCE(m.running_balance, '')) AS running_balance,
                           TRIM(COALESCE(m.description, '')) AS description,
                              TRIM(COALESCE(cp.name, '')) AS counterparty,
                              COALESCE(m.counterparty_peo_id, 0) AS counterparty_id,
                              m.tx_id
                    FROM money_transactions m
                    LEFT JOIN peo cp ON cp.peo_id = m.counterparty_peo_id
                    WHERE COALESCE(m.owner_user_id, '') = ?
                      AND m.account_peo_id = ?
                    ORDER BY m.tx_date ASC, m.tx_id ASC
                    """,
                    (owner, peo_id),
                )
                txs = cursor.fetchall()
                bal = self.money_get_account_balance(conn, peo_id)

                group_label = f"  {name}"
                if str(type_name or "").strip().lower() == "ccard" and str(credit_limit_text or "").strip():
                    try:
                        limit_dec = Decimal(str(credit_limit_text).strip())
                        remaining_dec = limit_dec - Decimal(str(bal))
                        group_label = f"  {name} | Remaining Credit: ${remaining_dec:.2f}"
                    except Exception:
                        pass

                group_node = tree.insert(
                    "", "end",
                    text=group_label,
                    values=("", "", "", f"${bal:.2f}", "", ""),
                    tags=("group",),
                    open=True,
                )
                if not txs:
                    tree.insert(
                        group_node,
                        "end",
                        text="",
                        values=("", "", "", "", "No transactions recorded.", ""),
                    )
                    continue

                for tx_idx, (tx_date, tx_kind, amount, running_bal, description, counterparty, counterparty_id, tx_id) in enumerate(txs):
                    row_tag = f"money_{tx_idx % 2}"
                    row_item_id = tree.insert(
                        group_node,
                        "end",
                        text="",
                        values=(
                            str(tx_date or ""),
                            str(tx_kind or ""),
                            f"${str(amount or '0.00')}",
                            f"${running_bal}" if running_bal else "",
                            str(description or ""),
                            str(counterparty or "(unknown)"),
                        ),
                        tags=(row_tag,),
                    )
                    self.money_tree_tx_map[row_item_id] = {
                        "tx_id": int(tx_id or 0),
                        "account_id": int(peo_id),
                        "account_name": str(name or "").strip(),
                        "tx_date": str(tx_date or "").strip(),
                        "tx_kind": str(tx_kind or "").strip(),
                        "amount": str(amount or "").strip(),
                        "description": str(description or "").strip(),
                        "counterparty_id": int(counterparty_id or 0),
                        "counterparty_name": str(counterparty or "").strip(),
                    }
            tree.tag_configure("group", background="#b2dfdb", font=("Helvetica", 11, "bold"))
            tree.tag_configure("money_0", background="#eef7ee")
            tree.tag_configure("money_1", background="#ffffff")
        except Exception as e:
            self.log_error(f"load_recent_money_transactions: {e}")
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def show_coa_mapping_dialog(self):
        """Dialog to assign peo entities to spending categories."""
        self.ensure_chart_of_accounts_schema()
        self.ensure_sqlite_record_maintenance_schema()
        dlg = tk.Toplevel(self.root)
        dlg.title("Link People to Spending Categories")
        dlg.geometry("700x600")
        dlg.configure(bg=self.theme_green_light)
        dlg.transient(self.root)

        # Header
        hdr = tk.Frame(dlg, bg=self.theme_green_dark)
        hdr.pack(fill="x", padx=10, pady=(10, 6))
        tk.Label(
            hdr, text="Link People and Businesses to Spending Categories",
            fg="white", bg=self.theme_green_dark, font=("Helvetica", 12, "bold"), pady=6
        ).pack()

        # Main area
        main = tk.Frame(dlg, bg=self.theme_green_light)
        main.pack(fill="both", expand=True, padx=10, pady=10)

        # Section 1: Select Person
        peo_frame = tk.LabelFrame(
            main, text="Step 1: Choose a Person or Business",
            bg=self.theme_green_light, fg=self.theme_green_dark,
            font=("Helvetica", 11, "bold"), padx=10, pady=10
        )
        peo_frame.pack(fill="x", pady=(0, 10))

        peo_var = tk.StringVar(value="Choose from list...")
        peo_items = self.get_money_peo_entities()
        peo_list = [f"{row[1]} (ID {row[0]})" for row in peo_items]

        def update_peo(selection_str):
            for row in peo_items:
                if f"{row[1]} (ID {row[0]})" == selection_str:
                    dlg.selected_peo_id = int(row[0])
                    update_current_mappings()
                    break

        peo_dropdown = ttk.Combobox(
            peo_frame, textvariable=peo_var, values=peo_list, state="readonly", width=50
        )
        peo_dropdown.pack(anchor="w")
        peo_dropdown.bind("<<ComboboxSelected>>", lambda e: update_peo(peo_var.get()))

        # Section 2: Current Links
        map_frame = tk.LabelFrame(
            main, text="Step 2: Categories Linked to This Person",
            bg=self.theme_green_light, fg=self.theme_green_dark,
            font=("Helvetica", 11, "bold"), padx=10, pady=10
        )
        map_frame.pack(fill="both", expand=True, pady=(0, 10))

        map_tree = ttk.Treeview(map_frame, columns=("coa_num", "coa_name", "map_type"), height=8)
        map_tree.heading("#0", text="Mapping ID")
        map_tree.heading("coa_num", text="Category Number")
        map_tree.heading("coa_name", text="Category Name")
        map_tree.heading("map_type", text="Type (Income/Expense)")
        map_tree.column("#0", width=80, anchor="center")
        map_tree.column("coa_num", width=120, anchor="center")
        map_tree.column("coa_name", width=250, anchor="w")
        map_tree.column("map_type", width=100, anchor="center")
        map_tree.pack(fill="both", expand=True)

        map_scroll = ttk.Scrollbar(map_frame, orient="vertical", command=map_tree.yview)
        map_scroll.pack(side="right", fill="y")
        map_tree.configure(yscrollcommand=map_scroll.set)

        def update_current_mappings():
            map_tree.delete(*map_tree.get_children())
            peo_id = getattr(dlg, "selected_peo_id", None)
            if peo_id:
                mappings = self.get_coa_mapping_for_peo(peo_id)
                # Map database terms back to user-friendly terms for display
                display_type_map = {"Revenue": "Income", "Expense": "Spending"}
                for i, (_coa_id, coa_num, coa_name, map_type) in enumerate(mappings):
                    display_type = display_type_map.get(map_type, map_type)
                    map_tree.insert("", "end", text=str(i + 1), values=(coa_num, coa_name, display_type))

        # Section 3: Add New Link
        add_frame = tk.LabelFrame(
            main, text="Step 3: Add a New Category Link",
            bg=self.theme_green_light, fg=self.theme_green_dark,
            font=("Helvetica", 11, "bold"), padx=10, pady=10
        )
        add_frame.pack(fill="x", pady=(0, 10))

        # Spending category selector
        coa_frame = tk.Frame(add_frame, bg=self.theme_green_light)
        coa_frame.pack(fill="x", pady=(0, 6))
        tk.Label(coa_frame, text="Which category?", bg=self.theme_green_light, fg=self.theme_green_dark, font=("Helvetica", 10, "bold")).pack(side="left")
        coa_var = tk.StringVar(value="Choose a category...")
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, acct_number, acct_name FROM p_coa ORDER BY acct_number",
            )
            coa_items = [(row[0], f"{row[1]}: {row[2]}") for row in cursor.fetchall()]
            cursor.close()
            conn.close()
            coa_list = [item[1] for item in coa_items]
        except Exception:
            coa_items = []
            coa_list = []

        coa_dropdown = ttk.Combobox(coa_frame, textvariable=coa_var, values=coa_list, state="readonly", width=60)
        coa_dropdown.pack(side="left", padx=(10, 0), fill="x", expand=True)

        # Category type selector
        type_frame = tk.Frame(add_frame, bg=self.theme_green_light)
        type_frame.pack(fill="x", pady=6)
        tk.Label(type_frame, text="Is this Income or Spending?", bg=self.theme_green_light, fg=self.theme_green_dark, font=("Helvetica", 10, "bold")).pack(side="left")
        type_var = tk.StringVar(value="Spending")
        type_dropdown = ttk.Combobox(
            type_frame, textvariable=type_var,
            values=["Income", "Spending"], state="readonly", width=20
        )
        type_dropdown.pack(side="left", padx=(10, 0))

        def add_mapping():
            peo_id = getattr(dlg, "selected_peo_id", None)
            if not peo_id:
                messagebox.showwarning("Link Category", "Please choose a person or business first.")
                return
            coa_selection = coa_var.get()
            if not coa_selection or coa_selection == "Choose a category...":
                messagebox.showwarning("Link Category", "Please choose a category.")
                return
            coa_id = next((item[0] for item in coa_items if item[1] == coa_selection), None)
            if not coa_id:
                messagebox.showwarning("Link Category", "Invalid category selection.")
                return
            user_type = type_var.get()
            # Map simple terms to database values
            db_type_map = {"Income": "Revenue", "Spending": "Expense"}
            mapping_type = db_type_map.get(user_type, user_type)
            if self.set_peo_coa_mapping(peo_id, coa_id, mapping_type):
                messagebox.showinfo("Link Category", "Category linked successfully!")
                update_current_mappings()
            else:
                messagebox.showerror("Link Category", "Failed to link category.")

        tk.Button(
            add_frame, text="ADD LINK", command=add_mapping,
            bg="#1e8449", fg="white", relief="flat", font=("Helvetica", 10, "bold"), padx=12, pady=4
        ).pack(anchor="w", pady=(6, 0))

        def remove_mapping():
            selected = map_tree.selection()
            if not selected:
                messagebox.showwarning("Remove Link", "Select a link to remove.")
                return
            # Get mapping index and remove from database
            peo_id = getattr(dlg, "selected_peo_id", None)
            if not peo_id:
                return
            mappings = self.get_coa_mapping_for_peo(peo_id)
            index = int(map_tree.item(selected[0], "#0")) - 1
            if 0 <= index < len(mappings):
                coa_id = mappings[index][0]
                try:
                    conn = self._db()
                    cursor = conn.cursor()
                    cursor.execute(
                        "DELETE FROM peo_to_coa_mapping WHERE owner_user_id = ? AND peo_id = ? AND coa_id = ?",
                        (self.get_active_owner_user(), peo_id, coa_id)
                    )
                    conn.commit()
                    cursor.close()
                    conn.close()
                    messagebox.showinfo("Remove Link", "Link removed successfully.")
                    update_current_mappings()
                except Exception as e:
                    messagebox.showerror("Remove Link", f"Failed to remove link: {e}")

        tk.Button(
            add_frame, text="REMOVE SELECTED LINK", command=remove_mapping,
            bg="#e74c3c", fg="white", relief="flat", font=("Helvetica", 10, "bold"), padx=12, pady=4
        ).pack(anchor="w", pady=6)

        # Close button
        tk.Button(
            dlg, text="CLOSE", command=dlg.destroy,
            bg="#95a5a6", fg="white", relief="flat", font=("Helvetica", 10, "bold"), padx=12, pady=6
        ).pack(side="bottom", padx=10, pady=10)

    def delete_transaction(self, tx_id):
        """Delete a transaction and recalculate all running balances for affected account."""
        try:
            conn = self._db()
            cursor = conn.cursor()
            
            # Get transaction details
            cursor.execute(
                "SELECT account_peo_id, tx_date FROM money_transactions WHERE tx_id = ? AND owner_user_id = ?",
                (int(tx_id), self.get_active_owner_user())
            )
            result = cursor.fetchone()
            if not result:
                messagebox.showerror("Transaction", "Transaction not found.")
                return False
            
            account_id = result[0]
            
            # Delete transaction
            cursor.execute(
                "DELETE FROM money_transactions WHERE tx_id = ? AND owner_user_id = ?",
                (int(tx_id), self.get_active_owner_user())
            )
            
            conn.commit()
            
            # Recalculate balances for the affected account
            self.money_recalculate_account_balances(conn, account_id)
            
            cursor.close()
            conn.close()
            messagebox.showinfo("Transaction", "Transaction deleted and balances recalculated.")
            return True
        except Exception as e:
            messagebox.showerror("Transaction", f"Failed to delete transaction: {e}")
            return False

    def update_transaction(self, tx_id, new_date, new_kind, new_amount, new_description):
        """Update a transaction and recalculate running balances."""
        try:
            conn = self._db()
            cursor = conn.cursor()
            
            # Get transaction details
            cursor.execute(
                "SELECT account_peo_id FROM money_transactions WHERE tx_id = ? AND owner_user_id = ?",
                (int(tx_id), self.get_active_owner_user())
            )
            result = cursor.fetchone()
            if not result:
                messagebox.showerror("Transaction", "Transaction not found.")
                return False
            
            account_id = result[0]
            account_effect = self.money_account_effect_for_kind(new_kind)
            
            # Update transaction
            cursor.execute(
                """
                UPDATE money_transactions
                SET tx_date = ?, tx_kind = ?, account_effect = ?, amount = ?, description = ?
                WHERE tx_id = ? AND owner_user_id = ?
                """,
                (new_date, new_kind, account_effect, f"{Decimal(new_amount):.2f}", new_description, int(tx_id), self.get_active_owner_user())
            )
            
            conn.commit()
            
            # Recalculate balances for the affected account
            self.money_recalculate_account_balances(conn, account_id)
            
            cursor.close()
            conn.close()
            messagebox.showinfo("Transaction", "Transaction updated and balances recalculated.")
            return True
        except Exception as e:
            messagebox.showerror("Transaction", f"Failed to update transaction: {e}")
            return False

    def show_transaction_crud_screen(self):
        """Open a window to view, edit, and delete all transactions."""
        win = tk.Toplevel(self.root)
        win.title("Transaction Management")
        win.geometry("1200x700")
        win.configure(bg=self.theme_green_light)
        win.transient(self.root)

        # Header
        hdr = tk.Frame(win, bg=self.theme_green_dark)
        hdr.pack(fill="x", padx=10, pady=(10, 6))
        tk.Label(
            hdr, text="TRANSACTION MANAGEMENT – View, Edit, Delete",
            fg="white", bg=self.theme_green_dark, font=("Helvetica", 12, "bold"), pady=6
        ).pack()

        # Toolbar
        btn_frame = tk.Frame(win, bg=self.theme_green_light)
        btn_frame.pack(fill="x", padx=10, pady=(0, 6))
        
        def edit_selected():
            selected = tx_tree.selection()
            if not selected:
                messagebox.showwarning("Transaction", "Select a transaction to edit.")
                return
            # Get tx_id from tree
            item = tx_tree.item(selected[0])
            tx_id = int(item["values"][8]) if len(item["values"]) > 8 else None
            if not tx_id:
                messagebox.showerror("Transaction", "Could not identify transaction.")
                return
            
            # Open edit dialog
            edit_dlg = tk.Toplevel(win)
            edit_dlg.title("Edit Transaction")
            edit_dlg.geometry("500x450")
            edit_dlg.configure(bg=self.theme_green_light)
            edit_dlg.transient(win)
            
            # Fetch current values
            try:
                conn = self._db()
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT tx_date, tx_kind, account_effect, amount, description FROM money_transactions WHERE tx_id = ? AND owner_user_id = ?",
                    (tx_id, self.get_active_owner_user())
                )
                row = cursor.fetchone()
                cursor.close()
                conn.close()
                if not row:
                    messagebox.showerror("Transaction", "Transaction not found.")
                    edit_dlg.destroy()
                    return
                
                tx_date, tx_kind, account_effect, amount, description = row
                
                # Form fields
                fields = tk.Frame(edit_dlg, bg=self.theme_green_light)
                fields.pack(fill="both", expand=True, padx=15, pady=15)
                
                date_var = tk.StringVar(value=str(tx_date))
                kind_var = tk.StringVar(value=str(tx_kind))
                amount_var = tk.StringVar(value=str(amount))
                desc_var = tk.StringVar(value=str(description or ""))
                
                tk.Label(fields, text="Date (YYYY-MM-DD):", bg=self.theme_green_light, fg=self.theme_green_dark, font=("Helvetica", 10, "bold")).pack(anchor="w")
                tk.Entry(fields, textvariable=date_var, font=("Helvetica", 10), bg="white", width=30).pack(anchor="w", fill="x", pady=(0, 10))
                
                tk.Label(fields, text="Type (Check/Deposit/Charge/Payment):", bg=self.theme_green_light, fg=self.theme_green_dark, font=("Helvetica", 10, "bold")).pack(anchor="w")
                kind_choices = ["Check", "Deposit", "Charge", "Payment"]
                if str(tx_kind) not in kind_choices:
                    kind_choices.append(str(tx_kind))
                ttk.Combobox(fields, textvariable=kind_var, values=kind_choices, state="readonly", width=28).pack(anchor="w", fill="x", pady=(0, 10))
                
                tk.Label(fields, text="Account Effect:", bg=self.theme_green_light, fg=self.theme_green_dark, font=("Helvetica", 10, "bold")).pack(anchor="w")
                tk.Label(fields, textvariable=tk.StringVar(value=str(account_effect or self.money_account_effect_for_kind(tx_kind))), bg=self.theme_green_light, fg="#1a3a1a", font=("Helvetica", 10, "bold")).pack(anchor="w", fill="x", pady=(0, 10))
                
                tk.Label(fields, text="Amount:", bg=self.theme_green_light, fg=self.theme_green_dark, font=("Helvetica", 10, "bold")).pack(anchor="w")
                tk.Entry(fields, textvariable=amount_var, font=("Helvetica", 10), bg="white", width=30).pack(anchor="w", fill="x", pady=(0, 10))
                
                tk.Label(fields, text="Description:", bg=self.theme_green_light, fg=self.theme_green_dark, font=("Helvetica", 10, "bold")).pack(anchor="w")
                tk.Entry(fields, textvariable=desc_var, font=("Helvetica", 10), bg="white", width=30).pack(anchor="w", fill="x", pady=(0, 10))
                
                # Buttons
                btn_row = tk.Frame(edit_dlg, bg=self.theme_green_light)
                btn_row.pack(fill="x", padx=15, pady=(0, 15))
                
                def save_changes():
                    if self.update_transaction(
                        tx_id,
                        date_var.get(),
                        kind_var.get(),
                        amount_var.get(),
                        desc_var.get()
                    ):
                        edit_dlg.destroy()
                        reload_transactions()
                        self.load_recent_money_transactions()  # Refresh main screen ledger
                
                tk.Button(btn_row, text="SAVE", command=save_changes, bg="#1e8449", fg="white", relief="flat", font=("Helvetica", 10, "bold"), padx=12, pady=6).pack(side="left", padx=(0, 6))
                tk.Button(btn_row, text="CANCEL", command=edit_dlg.destroy, bg="#95a5a6", fg="white", relief="flat", font=("Helvetica", 10, "bold"), padx=12, pady=6).pack(side="left")
                
            except Exception as e:
                messagebox.showerror("Transaction", f"Error loading transaction: {e}")
                edit_dlg.destroy()
        
        def delete_selected():
            selected = tx_tree.selection()
            if not selected:
                messagebox.showwarning("Transaction", "Select a transaction to delete.")
                return
            item = tx_tree.item(selected[0])
            tx_id = int(item["values"][8]) if len(item["values"]) > 8 else None
            if not tx_id:
                messagebox.showerror("Transaction", "Could not identify transaction.")
                return
            
            if messagebox.askyesno("Confirm Delete", "Are you sure you want to delete this transaction? This will recalculate all affected balances."):
                if self.delete_transaction(tx_id):
                    reload_transactions()
                    self.load_recent_money_transactions()  # Refresh main screen ledger
        
        def return_to_task_from_transactions():
            win.destroy()
            self.return_to_task_selection_screen()

        self.build_maintenance_crud_bar(
            btn_frame,
            bg=self.theme_green_light,
            left_buttons=[
                {
                    "text": "EDIT SELECTED",
                    "command": edit_selected,
                    "bg": "#1f5f8b",
                    "width": 14,
                },
                {
                    "text": "DELETE SELECTED",
                    "command": delete_selected,
                    "bg": "#c0392b",
                    "width": 16,
                },
                {
                    "text": "CLOSE",
                    "command": win.destroy,
                    "bg": "#7f8c8d",
                    "width": 10,
                },
            ],
            right_buttons=[
                {
                    "text": "REFRESH",
                    "command": lambda: reload_transactions(),
                    "bg": "#0ea5e9",
                    "width": 10,
                },
                {
                    "text": "RETURN TO TASK",
                    "command": return_to_task_from_transactions,
                    "bg": "#64748b",
                    "width": 14,
                },
            ],
            padx=0,
            pady=(0, 0),
        )

        # Transactions tree
        tx_frame = tk.Frame(win, bg=self.theme_green_light)
        tx_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        cols = ("date", "kind", "effect", "amount", "balance", "description", "account", "counterparty", "tx_id")
        tx_tree = ttk.Treeview(tx_frame, columns=cols, show="headings", height=20)
        tx_tree.heading("date", text="Date")
        tx_tree.heading("kind", text="Type")
        tx_tree.heading("effect", text="Account")
        tx_tree.heading("amount", text="Amount")
        tx_tree.heading("balance", text="Balance")
        tx_tree.heading("description", text="Description")
        tx_tree.heading("account", text="Financial Institution")
        tx_tree.heading("counterparty", text="To / From")
        tx_tree.heading("tx_id", text="TX ID")
        
        tx_tree.column("date", width=100, anchor="center")
        tx_tree.column("kind", width=70, anchor="center")
        tx_tree.column("effect", width=80, anchor="center")
        tx_tree.column("amount", width=90, anchor="e")
        tx_tree.column("balance", width=100, anchor="e")
        tx_tree.column("description", width=120, anchor="w")
        tx_tree.column("account", width=180, anchor="w")
        tx_tree.column("counterparty", width=180, anchor="w")
        tx_tree.column("tx_id", width=60, anchor="center")
        
        tx_tree.pack(side="left", fill="both", expand=True)

        tx_scroll = ttk.Scrollbar(tx_frame, orient="vertical", command=tx_tree.yview)
        tx_scroll.pack(side="right", fill="y")
        tx_tree.configure(yscrollcommand=tx_scroll.set)

        def reload_transactions():
            tx_tree.delete(*tx_tree.get_children())
            try:
                conn = self._db()
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT m.tx_date, m.tx_kind,
                           TRIM(COALESCE(m.account_effect, '')) AS account_effect,
                           m.amount, m.running_balance, m.description,
                           COALESCE(acct.name, '(unknown)'), COALESCE(cp.name, '(unknown)'), m.tx_id
                    FROM money_transactions m
                    LEFT JOIN peo acct ON acct.peo_id = m.account_peo_id
                    LEFT JOIN peo cp ON cp.peo_id = m.counterparty_peo_id
                    WHERE m.owner_user_id = ?
                    ORDER BY m.tx_date ASC, m.tx_id ASC
                    """,
                    (self.get_active_owner_user(),)
                )
                for row in cursor.fetchall():
                    tx_date, tx_kind, account_effect, amount, balance, desc, account_name, counterparty, tx_id = row
                    bal_display = f"${balance}" if balance else ""
                    tx_tree.insert(
                        "",
                        "end",
                        values=(
                            str(tx_date or ""),
                            str(tx_kind or ""),
                            str(account_effect or self.money_account_effect_for_kind(tx_kind)),
                            f"${amount or '0.00'}",
                            bal_display,
                            str(desc or ""),
                            str(account_name or ""),
                            str(counterparty or ""),
                            int(tx_id),
                        ),
                    )
                cursor.close()
                conn.close()
            except Exception as e:
                messagebox.showerror("Transaction", f"Error loading transactions: {e}")

        reload_transactions()

    def show_money_ledger_screen(self):
        """Open a ledger window: all Financial accounts grouped, running balance per group, net on top."""
        win = tk.Toplevel(self.root)
        win.title("Account Ledger")
        win.geometry("1100x700")
        win.configure(bg=self.theme_green_light)
        win.transient(self.root)

        # header
        hdr = tk.Frame(win, bg=self.theme_green_dark,
                       highlightthickness=1, highlightbackground=self.theme_green_line)
        hdr.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(hdr, text="ACCOUNT LEDGER", fg="white", bg=self.theme_green_dark,
                 font=("Helvetica", 14, "bold"), padx=10, pady=6).pack(side="left")

        # net position bar
        self._ledger_net_var = tk.StringVar(value="Net Position: calculating...")
        net_bar = tk.Frame(win, bg="#dff0d8",
                           highlightthickness=1, highlightbackground=self.theme_green_line)
        net_bar.pack(fill="x", padx=12, pady=(0, 4))
        tk.Label(net_bar, textvariable=self._ledger_net_var, bg="#dff0d8", fg="#1a3a1a",
                 font=("Helvetica", 13, "bold"), padx=12, pady=6, anchor="w").pack(fill="x")

        # refresh button
        btn_bar = tk.Frame(win, bg=self.theme_green_light)
        btn_bar.pack(fill="x", padx=12, pady=(0, 4))
        tk.Button(btn_bar, text="REFRESH",
                  command=lambda: self._load_ledger_tree(tree, self._ledger_net_var),
                  bg="#1e8449", fg="white", relief="flat",
                  font=("Helvetica", 9, "bold"), padx=10, pady=4,
                  cursor="hand2").pack(side="left")

        # treeview
        tree_frame = tk.Frame(win, bg=self.theme_green_light)
        tree_frame.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        cols = ("date", "type", "amount", "balance", "description", "counterparty")
        tree = ttk.Treeview(tree_frame, columns=cols, show="tree headings",
                            selectmode="browse")
        tree.heading("#0",           text="Account / Transaction")
        tree.heading("date",         text="Date")
        tree.heading("type",         text="Type")
        tree.heading("amount",       text="Amount")
        tree.heading("balance",      text="Running Balance")
        tree.heading("description",  text="Description")
        tree.heading("counterparty", text="To / From")
        tree.column("#0",            width=220, anchor="w",      stretch=False)
        tree.column("date",          width=100, anchor="center", stretch=False)
        tree.column("type",          width=80,  anchor="center", stretch=False)
        tree.column("amount",        width=100, anchor="e",      stretch=False)
        tree.column("balance",       width=120, anchor="e",      stretch=False)
        tree.column("description",   width=140, anchor="w")
        tree.column("counterparty",  width=200, anchor="w")

        tree.tag_configure("group",   background="#b2dfdb", font=("Helvetica", 11, "bold"))
        tree.tag_configure("tx_even", background="white")
        tree.tag_configure("tx_odd",  background="#f0f8f0")

        vsb = ttk.Scrollbar(tree_frame, orient="vertical",   command=tree.yview)
        hsb = ttk.Scrollbar(tree_frame, orient="horizontal", command=tree.xview)
        vsb.pack(side="right",  fill="y")
        hsb.pack(side="bottom", fill="x")
        tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        tree.pack(side="left", fill="both", expand=True)

        self._load_ledger_tree(tree, self._ledger_net_var)

    def _load_ledger_tree(self, tree, net_var):
        """Populate the ledger treeview: one group per Financial account, Net shown in net_var."""
        tree.delete(*tree.get_children())
        accounts = self.get_money_financial_accounts()
        if not accounts:
            net_var.set("Net Position: No financial accounts found.")
            return

        owner = self.get_active_owner_user()
        net_total = Decimal("0.00")
        conn = None
        cursor = None

        try:
            conn = self._db()
            cursor = conn.cursor()
            for peo_id, name, _type in accounts:
                bal = self.money_get_account_balance(conn, peo_id)
                net_total += bal

                cursor.execute(
                    """
                    SELECT m.tx_date,
                           m.tx_kind,
                           m.amount,
                           TRIM(COALESCE(m.running_balance, '')) AS running_balance,
                           TRIM(COALESCE(m.description, ''))     AS description,
                           TRIM(COALESCE(cp.name, ''))           AS counterparty
                    FROM money_transactions m
                    LEFT JOIN peo cp ON cp.peo_id = m.counterparty_peo_id
                    WHERE m.owner_user_id = ?
                      AND m.account_peo_id = ?
                                        ORDER BY m.tx_date ASC, m.tx_id ASC
                    """,
                    (owner, peo_id),
                )
                txs = cursor.fetchall()

                # group header row — shows account name and current balance
                group_node = tree.insert(
                    "", "end",
                    text=f"  {name}",
                    values=("", "", "", f"${bal:.2f}", "", ""),
                    tags=("group",),
                    open=True,
                )

                # transaction child rows
                for i, (tx_date, tx_kind, amount, running_bal, description, counterparty) in enumerate(txs):
                    bal_display = f"${running_bal}" if running_bal else ""
                    tag = "tx_even" if i % 2 == 0 else "tx_odd"
                    tree.insert(
                        group_node, "end",
                        text="",
                        values=(
                            str(tx_date or ""),
                            str(tx_kind or ""),
                            f"${str(amount or '0.00')}",
                            bal_display,
                            str(description or ""),
                            str(counterparty or ""),
                        ),
                        tags=(tag,),
                    )
        except Exception as e:
            self.log_error(f"_load_ledger_tree: {e}")
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

        net_var.set(f"NET POSITION (all accounts):   ${net_total:,.2f}")

    def tax_deduction_rate_for_account(self, acct_number, acct_name, class_name, type_name):
        """Return estimated deductible share for an expense account (0.0 - 1.0)."""
        if str(class_name or "").strip().lower() != "expense":
            return Decimal("0.00")

        number = str(acct_number or "").strip()
        name = str(acct_name or "").strip().lower()
        acct_type = str(type_name or "").strip().lower()

        # Home-based business facility accounts: always 100% deductible.
        home_business_accounts = ("5205", "5210", "5215", "5220")
        home_business_tokens = (
            "home office",
            "warehouse / production",
            "warehouse/production",
            "home depreciation",
            "property taxes - business",
        )
        if number in home_business_accounts or any(token in name for token in home_business_tokens):
            return Decimal("1.00")

        # Common US tax treatment heuristic for meals: partial deduction.
        if "meal" in name or "entertain" in name or number == "5800":
            return Decimal("0.50")

        # Examples of often non-deductible categories.
        non_deductible_tokens = ("penalt", "fine", "owner draw", "personal")
        if any(token in name for token in non_deductible_tokens):
            return Decimal("0.00")

        if "tax payable" in name or "sales tax" in name:
            return Decimal("0.00")

        if "expense" in acct_type or str(class_name or "").strip().lower() == "expense":
            return Decimal("1.00")

        return Decimal("0.00")

    def analyze_tax_return_categories(self, tax_year=None):
        """Analyze CoA categories for tax-return inclusion with real-time balances."""
        owner = self.get_active_owner_user()
        year = int(tax_year or datetime.now().year)
        results = []

        try:
            self.ensure_chart_of_accounts_schema()
            self.ensure_sqlite_record_maintenance_schema()
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT
                    c.id,
                    c.acct_number,
                    c.acct_name,
                    COALESCE(cls.q_coa_class_name, ''),
                    COALESCE(t."Account Type", ''),
                    COALESCE(c.normal_balance, ''),
                    COALESCE(SUM(CASE WHEN p.debit_amount IS NULL OR TRIM(p.debit_amount) = '' THEN 0.0 ELSE CAST(p.debit_amount AS REAL) END), 0.0) AS debits,
                    COALESCE(SUM(CASE WHEN p.credit_amount IS NULL OR TRIM(p.credit_amount) = '' THEN 0.0 ELSE CAST(p.credit_amount AS REAL) END), 0.0) AS credits
                FROM p_coa c
                LEFT JOIN q_coa_classes cls ON cls.q_coa_class_id = c.class_id
                LEFT JOIN q_coa t ON t.q_coa_id = c.type_id
                LEFT JOIN money_to_coa_postings p
                    ON p.coa_id = c.id
                   AND p.owner_user_id = ?
                   AND SUBSTR(COALESCE(p.posting_date, ''), 1, 4) = ?
                GROUP BY c.id, c.acct_number, c.acct_name, cls.q_coa_class_name, t."Account Type", c.normal_balance
                ORDER BY CAST(c.acct_number AS INTEGER), c.acct_number
                """,
                (owner, str(year)),
            )
            rows = cursor.fetchall()
            cursor.close()
            conn.close()

            income_total = Decimal("0.00")
            expense_total = Decimal("0.00")
            deductible_total = Decimal("0.00")

            for row in rows:
                _coa_id, acct_number, acct_name, class_name, type_name, normal_balance, debits, credits = row
                debit_dec = Decimal(str(debits or 0.0))
                credit_dec = Decimal(str(credits or 0.0))
                normal = str(normal_balance or "").strip().lower()

                if normal == "debit":
                    balance = debit_dec - credit_dec
                else:
                    balance = credit_dec - debit_dec

                class_lower = str(class_name or "").strip().lower()
                include_on_return = class_lower in ("income", "expense")
                if not include_on_return:
                    continue

                deduction_rate = self.tax_deduction_rate_for_account(acct_number, acct_name, class_name, type_name)
                deductible_amount = Decimal("0.00")
                tax_classification = "Expense"

                if class_lower == "income":
                    tax_classification = "Income"
                    income_total += balance
                else:
                    expense_total += balance
                    deductible_amount = (balance * deduction_rate).quantize(Decimal("0.01"))
                    if deduction_rate > Decimal("0.00"):
                        tax_classification = "Deduction"
                    deductible_total += deductible_amount

                results.append(
                    {
                        "acct_number": str(acct_number or ""),
                        "acct_name": str(acct_name or ""),
                        "class_name": str(class_name or ""),
                        "type_name": str(type_name or ""),
                        "balance": balance.quantize(Decimal("0.01")),
                        "tax_classification": tax_classification,
                        "deduction_rate": deduction_rate,
                        "deductible_amount": deductible_amount,
                    }
                )

            return {
                "tax_year": year,
                "rows": results,
                "income_total": income_total.quantize(Decimal("0.01")),
                "expense_total": expense_total.quantize(Decimal("0.01")),
                "deductible_total": deductible_total.quantize(Decimal("0.01")),
            }
        except Exception as e:
            self.log_error(f"analyze_tax_return_categories: {e}")
            return {
                "tax_year": year,
                "rows": [],
                "income_total": Decimal("0.00"),
                "expense_total": Decimal("0.00"),
                "deductible_total": Decimal("0.00"),
                "error": str(e),
            }

    def show_proforma_income_tax_screen(self):
        """Show a live proforma income-tax estimate using CoA balances."""
        win = tk.Toplevel(self.root)
        win.title("Proforma Income Tax Return")
        win.geometry("1180x740")
        win.configure(bg=self.theme_green_light)
        win.transient(self.root)

        header = tk.Frame(win, bg=self.theme_green_dark, highlightthickness=1, highlightbackground=self.theme_green_line)
        header.pack(fill="x", padx=12, pady=(10, 6))
        tk.Label(
            header,
            text="PROFORMA INCOME TAX RETURN (REAL TIME)",
            fg="white",
            bg=self.theme_green_dark,
            font=("Helvetica", 14, "bold"),
            padx=10,
            pady=6,
        ).pack(side="left")

        controls = tk.Frame(win, bg=self.theme_green_light)
        controls.pack(fill="x", padx=12, pady=(0, 6))

        year_var = tk.StringVar(value=str(datetime.now().year))
        rate_var = tk.StringVar(value="22.0")

        tk.Label(controls, text="Tax Year:", bg=self.theme_green_light, fg=self.theme_green_dark, font=("Helvetica", 10, "bold")).pack(side="left")
        tk.Entry(controls, textvariable=year_var, width=8, font=("Helvetica", 10), bg="white").pack(side="left", padx=(6, 14))
        tk.Label(controls, text="Est. Tax Rate (%):", bg=self.theme_green_light, fg=self.theme_green_dark, font=("Helvetica", 10, "bold")).pack(side="left")
        tk.Entry(controls, textvariable=rate_var, width=8, font=("Helvetica", 10), bg="white").pack(side="left", padx=(6, 14))

        summary_bar = tk.Frame(win, bg="#dff0d8", highlightthickness=1, highlightbackground=self.theme_green_line)
        summary_bar.pack(fill="x", padx=12, pady=(0, 6))

        income_var = tk.StringVar(value="Income: $0.00")
        deductions_var = tk.StringVar(value="Deductions: $0.00")
        taxable_var = tk.StringVar(value="Taxable Income: $0.00")
        tax_var = tk.StringVar(value="Estimated Tax: $0.00")

        tk.Label(summary_bar, textvariable=income_var, bg="#dff0d8", fg="#1a3a1a", font=("Helvetica", 11, "bold"), padx=10, pady=6).pack(side="left")
        tk.Label(summary_bar, textvariable=deductions_var, bg="#dff0d8", fg="#1a3a1a", font=("Helvetica", 11, "bold"), padx=10, pady=6).pack(side="left")
        tk.Label(summary_bar, textvariable=taxable_var, bg="#dff0d8", fg="#1a3a1a", font=("Helvetica", 11, "bold"), padx=10, pady=6).pack(side="left")
        tk.Label(summary_bar, textvariable=tax_var, bg="#dff0d8", fg="#1a3a1a", font=("Helvetica", 11, "bold"), padx=10, pady=6).pack(side="left")

        grid_wrap = tk.Frame(win, bg=self.theme_green_light)
        grid_wrap.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        cols = ("acct", "name", "coa_class", "tax_class", "balance", "deduct_rate", "deduct_amt")
        tree = ttk.Treeview(grid_wrap, columns=cols, show="headings", selectmode="browse")
        tree.heading("acct", text="Acct #")
        tree.heading("name", text="Category")
        tree.heading("coa_class", text="CoA Class")
        tree.heading("tax_class", text="Tax Class")
        tree.heading("balance", text="Real-time Balance")
        tree.heading("deduct_rate", text="Deduct %")
        tree.heading("deduct_amt", text="Deductible Amount")

        tree.column("acct", width=90, anchor="center", stretch=False)
        tree.column("name", width=280, anchor="w")
        tree.column("coa_class", width=120, anchor="center", stretch=False)
        tree.column("tax_class", width=120, anchor="center", stretch=False)
        tree.column("balance", width=150, anchor="e", stretch=False)
        tree.column("deduct_rate", width=110, anchor="center", stretch=False)
        tree.column("deduct_amt", width=160, anchor="e", stretch=False)

        vbar = ttk.Scrollbar(grid_wrap, orient="vertical", command=tree.yview)
        hbar = ttk.Scrollbar(grid_wrap, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)

        tree.pack(side="left", fill="both", expand=True)
        vbar.pack(side="right", fill="y")
        hbar.pack(side="bottom", fill="x")

        foot = tk.Frame(win, bg=self.theme_green_light)
        foot.pack(fill="x", padx=12, pady=(0, 10))

        disclaimer = tk.Label(
            foot,
            text="Estimate only. Confirm with a tax professional before filing.",
            bg=self.theme_green_light,
            fg="#6c4f1f",
            font=("Helvetica", 9, "italic"),
            anchor="w",
        )
        disclaimer.pack(side="left")

        def refresh_report():
            tree.delete(*tree.get_children())

            try:
                target_year = int(str(year_var.get() or "").strip())
            except Exception:
                messagebox.showwarning("Tax Return", "Tax Year must be a 4-digit number.")
                return

            try:
                rate_pct = Decimal(str(rate_var.get() or "0").strip())
            except Exception:
                messagebox.showwarning("Tax Return", "Tax Rate must be a valid number.")
                return

            analysis = self.analyze_tax_return_categories(target_year)
            if analysis.get("error"):
                messagebox.showerror("Tax Return", f"Unable to build report: {analysis['error']}")
                return

            rows = analysis.get("rows", [])
            for item in rows:
                balance = Decimal(str(item.get("balance", "0.00")))
                deduct_rate = Decimal(str(item.get("deduction_rate", "0.00"))) * Decimal("100")
                deduct_amt = Decimal(str(item.get("deductible_amount", "0.00")))
                tree.insert(
                    "",
                    "end",
                    values=(
                        item.get("acct_number", ""),
                        item.get("acct_name", ""),
                        item.get("class_name", ""),
                        item.get("tax_classification", ""),
                        f"${balance:,.2f}",
                        f"{deduct_rate:.0f}%",
                        f"${deduct_amt:,.2f}",
                    ),
                )

            income_total = Decimal(str(analysis.get("income_total", "0.00")))
            deductible_total = Decimal(str(analysis.get("deductible_total", "0.00")))
            taxable_income = (income_total - deductible_total).quantize(Decimal("0.01"))
            estimated_tax = Decimal("0.00")
            if taxable_income > Decimal("0.00"):
                estimated_tax = (taxable_income * (rate_pct / Decimal("100"))).quantize(Decimal("0.01"))

            income_var.set(f"Income: ${income_total:,.2f}")
            deductions_var.set(f"Deductions: ${deductible_total:,.2f}")
            taxable_var.set(f"Taxable Income: ${taxable_income:,.2f}")
            tax_var.set(f"Estimated Tax: ${estimated_tax:,.2f}")

        tk.Button(
            controls,
            text="REFRESH",
            command=refresh_report,
            bg="#1e8449",
            fg="white",
            relief="flat",
            font=("Helvetica", 9, "bold"),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            controls,
            text="CLOSE",
            command=win.destroy,
            bg="#7f8c8d",
            fg="white",
            relief="flat",
            font=("Helvetica", 9, "bold"),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="left")

        refresh_report()

    def focus_record_maintenance_table(self, preferred_tables):
        """Open the first matching record-maintenance table from preferred names."""
        mapped_tables = list(getattr(self, "record_maintenance_listbox_tables", []))
        if not mapped_tables:
            mapped_rows = list(getattr(self, "record_maintenance_table_rows", []))
            mapped_tables = [actual for _display, actual in mapped_rows if actual]
        if not mapped_tables:
            mapped_tables = list(self.get_record_maintenance_table_names())

        target_index = None
        normalized_preferences = [str(name or "").strip().lower() for name in (preferred_tables or []) if str(name or "").strip()]
        for preferred_name in normalized_preferences:
            for idx, table_name in enumerate(mapped_tables):
                if str(table_name or "").strip().lower() == preferred_name:
                    target_index = idx
                    break
            if target_index is not None:
                break

        if target_index is None:
            return False

        target_table = mapped_tables[target_index]

        # If sidebar listbox exists, keep selection synchronized. Otherwise, open directly.
        if hasattr(self, "table_listbox"):
            self.table_listbox.selection_clear(0, tk.END)
            self.table_listbox.selection_set(target_index)
            self.table_listbox.see(target_index)
            self.table_listbox.event_generate('<<ListboxSelect>>')
            return True

        self.open_record_maintenance_table(target_table)
        return True

    def show_tasks_record_maintenance(self):
        """Open record maintenance directly without forcing a popup chooser."""
        self.show_record_maintenance()

    def open_record_maintenance_shortcut(self, table_name, label):
        self.show_record_maintenance()
        opened = self.focus_record_maintenance_table([table_name])
        if not opened:
            messagebox.showwarning("Not Available", f"{label} table is not available in this build.")

    def show_record_maintenance_people(self):
        self.open_record_maintenance_shortcut("peo", "People")

    def show_record_maintenance_places(self):
        self.open_record_maintenance_shortcut("pla", "Places")

    def show_record_maintenance_things(self):
        self.open_record_maintenance_shortcut("ite", "Things")

    def show_tasks_record_maintenance_chooser(self):
        """Small internal chooser for task maintenance workflows."""
        chooser = tk.Toplevel(self.root)
        chooser.title("Tasks: Select Maintenance Area")
        chooser.configure(bg="#0e1726")
        chooser.resizable(False, False)
        chooser.transient(self.root)
        chooser.grab_set()

        shell = tk.Frame(chooser, bg="#0e1726", padx=14, pady=12)
        shell.pack(fill="both", expand=True)

        tk.Label(
            shell,
            text="Select what you want to maintain:",
            bg="#0e1726",
            fg="black",
            font=("Helvetica", 11, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 8))

        options = [
            ("People", ["peo"]),
            ("Places", ["pla"]),
            ("Things", ["ite"]),
            ("Import Product Catalog (CSV)", ["__import_catalog_csv__"]),
            ("Combo Boxes (qualifiers)", ["qualifiers"]),
            ("Install FeatherPad + Browser (Optional)", ["__install_optional_apps__"]),
            ("Format Backup drive", ["__format_backup_drive__"]),
            ("Recover Data From Backup", ["__recover_data_backup__"]),
            ("Prepare Backup Drive.", ["__prepare_backup_drive__"]),
            ("MOVE DB", ["__move_db__"]),
        ]

        def open_choice(preferred_tables):
            if preferred_tables == ["__format_backup_drive__"]:
                chooser.destroy()
                self.create_format_backup_drive_task("Format Backup drive")
                return
            if preferred_tables == ["__install_optional_apps__"]:
                if not self.confirm_owner_operator_for_optional_installer():
                    return
                chooser.destroy()
                self.create_install_optional_apps_task("Install FeatherPad + Browser (Optional)")
                return
            if preferred_tables == ["__install_email_client__"]:
                if not self.confirm_owner_operator_for_optional_installer():
                    return
                chooser.destroy()
                self.create_install_email_client_task("Install Email Client")
                return
            if preferred_tables == ["__recover_data_backup__"]:
                chooser.destroy()
                self.create_recover_data_backup_task("Recover Data From Backup")
                return
            if preferred_tables == ["__prepare_backup_drive__"]:
                chooser.destroy()
                self.prepare_backup_drive_task()
                return
            if preferred_tables == ["__move_db__"]:
                chooser.destroy()
                self.create_move_db_task("MOVE DB")
                return
            if preferred_tables == ["__import_catalog_csv__"]:
                chooser.destroy()
                self.show_ite_csv_import_screen()
                return
            chooser.destroy()
            # Build/refresh the RM UI first so table mappings are available.
            self.show_record_maintenance()
            opened = self.focus_record_maintenance_table(preferred_tables)
            if not opened:
                messagebox.showwarning("Not Available", "That table is not available in this build.")

        for label, preferred in options:
            tk.Button(
                shell,
                text=label,
                command=lambda p=preferred: open_choice(p),
                bg="#1f5f8b",
                fg="white",
                relief="flat",
                font=("Helvetica", 10, "bold"),
                padx=12,
                pady=5,
                cursor="hand2",
                activebackground="#2980b9",
                activeforeground="white",
            ).pack(fill="x", pady=3)

        self.auto_email_on_login_var = tk.BooleanVar(value=bool(self.auto_open_email_on_login))
        tk.Checkbutton(
            shell,
            text="Auto-open EMAIL on login (OFF recommended for shipped systems)",
            variable=self.auto_email_on_login_var,
            command=self.toggle_auto_email_on_login,
            bg="#0e1726",
            fg="black",
            activebackground="#0e1726",
            activeforeground="#d7ecff",
            selectcolor="#1f5f8b",
            font=("Helvetica", 10, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(8, 4))

        tk.Label(
            shell,
            text="When OFF, PA will not auto-launch any external email/file handlers at login.",
            bg="#0e1726",
            fg="#9bd1ff",
            font=("Helvetica", 9),
            anchor="w",
            justify="left",
            wraplength=460,
        ).pack(fill="x", pady=(0, 6))

        self.performance_mode_var = tk.BooleanVar(value=bool(self.performance_mode_enabled))
        tk.Checkbutton(
            shell,
            text="Performance Mode (recommended ON for Pi Zero II)",
            variable=self.performance_mode_var,
            command=self.toggle_performance_mode,
            bg="#0e1726",
            fg="black",
            activebackground="#0e1726",
            activeforeground="#d7ecff",
            selectcolor="#1f5f8b",
            font=("Helvetica", 10, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(2, 4))

        tk.Label(
            shell,
            text="When ON, UI refresh and animation timers are throttled to reduce CPU load.",
            bg="#0e1726",
            fg="#9bd1ff",
            font=("Helvetica", 9),
            anchor="w",
            justify="left",
            wraplength=460,
        ).pack(fill="x", pady=(0, 6))

        tk.Button(
            shell,
            text="Cancel",
            command=chooser.destroy,
            bg="#7f8c8d",
            fg="white",
            relief="flat",
            font=("Helvetica", 10, "bold"),
            padx=12,
            pady=5,
            cursor="hand2",
        ).pack(fill="x", pady=(8, 0))

        chooser.update_idletasks()
        parent_x = self.root.winfo_rootx()
        parent_y = self.root.winfo_rooty()
        parent_w = self.root.winfo_width()
        parent_h = self.root.winfo_height()
        popup_w = chooser.winfo_width()
        popup_h = chooser.winfo_height()
        x = parent_x + max(0, (parent_w - popup_w) // 2)
        y = parent_y + max(0, (parent_h - popup_h) // 3)
        chooser.geometry(f"+{x}+{y}")

    def return_to_task_selection_screen(self):
        """Return operators to the maintenance task selection chooser."""
        try:
            self.show_tasks_record_maintenance_chooser()
        except Exception:
            self.show_main_menu()

    def refresh_record_maintenance_current_table(self):
        """Refresh record-maintenance zone data without changing selected table context."""
        table_name = str(getattr(self, "current_table", "") or "").strip()
        if not table_name:
            self.show_record_maintenance_table_chooser()
            return
        self.load_table_data(table_name)

    def show_password_vault(self):
        """Open the Password Vault entry point from the task chooser."""
        vault = tk.Toplevel(self.root)
        vault.title("Password Vault")
        vault.configure(bg="#0e1726")
        vault.transient(self.root)
        vault.grab_set()
        vault.resizable(False, False)

        shell = tk.Frame(vault, bg="#0e1726", padx=16, pady=14)
        shell.pack(fill="both", expand=True)

        tk.Label(
            shell,
            text="Password Vault",
            bg="#0e1726",
            fg="black",
            font=("Helvetica", 13, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 8))

        tk.Label(
            shell,
            text=(
                "This entry point is reserved for the encrypted password ledger.\n"
                "Use it to manage account passwords and heir-access printing."
            ),
            bg="#0e1726",
            fg="#f4f8fb",
            justify="left",
            anchor="w",
            font=("Helvetica", 10),
        ).pack(fill="x", pady=(0, 12))

        tk.Button(
            shell,
            text="Close",
            command=vault.destroy,
            bg="#7f8c8d",
            fg="white",
            relief="flat",
            font=("Helvetica", 10, "bold"),
            padx=12,
            pady=5,
            cursor="hand2",
        ).pack(fill="x")

        vault.update_idletasks()
        parent_x = self.root.winfo_rootx()
        parent_y = self.root.winfo_rooty()
        parent_w = self.root.winfo_width()
        parent_h = self.root.winfo_height()
        popup_w = vault.winfo_width()
        popup_h = vault.winfo_height()
        x = parent_x + max(0, (parent_w - popup_w) // 2)
        y = parent_y + max(0, (parent_h - popup_h) // 2)
        vault.geometry(f"{popup_w}x{popup_h}+{x}+{y}")
        vault.lift()
        vault.focus_force()

    def launch_ship_sd_script_in_terminal(self, expected_gb, log_path=None, migrate_host="", target_user="", build_profile="standard", market_edition=""):
        def write_log(msg):
            if not log_path:
                return
            try:
                os.makedirs(os.path.dirname(log_path), exist_ok=True)
                with open(log_path, "a", encoding="utf-8") as lf:
                    lf.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
            except Exception:
                pass

        app_root = os.path.dirname(os.path.abspath(__file__))
        script_dir = app_root
        script_path = os.path.join(script_dir, "create_shippable_pa_sd.sh")
        write_log(f"CREATE SD launch requested (expected_gb={expected_gb})")
        write_log(f"script_dir={script_dir}")
        write_log(f"script_path={script_path}")
        if not os.path.exists(script_path):
            write_log("ERROR: script missing")
            messagebox.showerror(
                "Script Missing",
                "Internal SD creator script is missing.\n\n"
                f"Expected:\n{script_path}\n\n"
                "This build is configured for internal-only shipping assets.",
            )
            return False

        gb = str(expected_gb or "120").strip()
        if not gb.isdigit() or int(gb) <= 0:
            write_log(f"ERROR: invalid size value: {gb}")
            messagebox.showwarning("Invalid Size", "Expected GB must be a positive whole number.")
            return False

        target_user = str(target_user or "").strip()
        if not target_user:
            write_log("ERROR: target_user is empty")
            messagebox.showwarning("Target User", "Target user name is required.")
            return False

        quoted_dir = shlex.quote(script_dir)
        run_cmd = (
            f"cd {quoted_dir} && sudo APP_USER={shlex.quote(target_user)} "
            f"ZERO_APP_SRC_ROOT={shlex.quote(app_root)} "
            f"EXPECTED_CARD_GB={gb} ./create_shippable_pa_sd.sh"
        )
        write_log(f"target_app_user={target_user}")
        requested_profile = str(build_profile or "").strip().lower()
        profile_value = "zero2"
        if requested_profile and requested_profile != "zero2":
            write_log(f"profile override: requested={requested_profile}, forced=zero2")
        run_cmd += f" --profile {shlex.quote(profile_value)}"
        write_log(f"build_profile={profile_value}")
        market_edition_value = str(market_edition or "").strip()
        if market_edition_value:
            run_cmd += f" --edition {shlex.quote(market_edition_value)}"
            write_log(f"vertical_market_edition={market_edition_value}")
        migrate_host = str(migrate_host or "").strip()
        if migrate_host:
            migrate_user = str(os.getenv("USER") or "janusgj").strip() or "janusgj"
            run_cmd += f" --migrate-from {shlex.quote(migrate_host)} --migrate-user {shlex.quote(migrate_user)}"
            write_log(f"migration_source_host={migrate_host}")
            write_log(f"migration_source_user={migrate_user}")
        if log_path:
            quoted_log = shlex.quote(log_path)
            run_cmd = run_cmd + f" 2>&1 | tee -a {quoted_log}"
        wrapped_cmd = run_cmd
        write_log(f"run_cmd={run_cmd}")

        bash_cmd = ["bash", "-lc", wrapped_cmd]
        terminal_attempts = [
            ["x-terminal-emulator", "-e", *bash_cmd],
            ["gnome-terminal", "--", *bash_cmd],
            ["xfce4-terminal", "--command", f"bash -lc {shlex.quote(wrapped_cmd)}"],
            ["lxterminal", "--command", f"bash -lc {shlex.quote(wrapped_cmd)}"],
            ["konsole", "-e", *bash_cmd],
            ["mate-terminal", "--", *bash_cmd],
            ["xterm", "-e", *bash_cmd],
        ]

        # Ensure desktop/terminal can receive focus and input while PA stays open.
        self.prepare_external_app_handoff()
        write_log("external app handoff prepared")

        for cmd in terminal_attempts:
            exe = cmd[0]
            if not shutil.which(exe):
                write_log(f"terminal missing: {exe}")
                continue
            try:
                write_log(f"trying terminal: {' '.join(cmd[:3])} ...")
                proc = subprocess.Popen(cmd, cwd=script_dir, start_new_session=True)
                # If a launcher fails immediately, try the next candidate.
                if proc.poll() is None:
                    self._sd_terminal_process = proc
                    write_log(f"terminal started: {exe} (pid={proc.pid})")
                    return True
                write_log(f"terminal exited immediately: {exe} (code={proc.poll()})")
            except Exception:
                write_log(f"terminal launch exception: {exe}\n{traceback.format_exc()}")
                continue

        write_log("ERROR: no supported terminal launcher started")
        messagebox.showinfo(
            "Run Manually",
            "No supported terminal launcher was found.\n\n"
            "Run this command in a terminal:\n\n"
            f"{run_cmd}"
        )
        return False

    def _append_sd_progress_line(self, text_widget, line):
        try:
            text_widget.configure(state="normal")
            text_widget.insert(tk.END, line)
            text_widget.see(tk.END)
            text_widget.configure(state="disabled")
        except Exception:
            pass

    def show_sd_progress_popup(self, action_title, log_path, running_hint=None):
        popup = tk.Toplevel(self.root)
        popup.title(f"{action_title} Progress")
        popup.configure(bg="#0e1726")
        popup.transient(self.root)
        popup.geometry("900x460")

        shell = tk.Frame(popup, bg="#0e1726", padx=12, pady=10)
        shell.pack(fill="both", expand=True)

        tk.Label(
            shell,
            text=f"{action_title} - Live Script Output",
            bg="#0e1726",
            fg="black",
            font=("Helvetica", 12, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        status_var = tk.StringVar(value="Preparing script launch...")
        tk.Label(
            shell,
            textvariable=status_var,
            bg="#0e1726",
            fg="#9bd1ff",
            font=("Helvetica", 10),
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        text_wrap = tk.Frame(shell, bg="#0e1726")
        text_wrap.pack(fill="both", expand=True)

        yscroll = tk.Scrollbar(text_wrap, orient="vertical")
        yscroll.pack(side="right", fill="y")

        output = tk.Text(
            text_wrap,
            wrap="word",
            bg="white",
            fg="black",
            insertbackground="black",
            font=("Courier", 10),
            yscrollcommand=yscroll.set,
            state="disabled",
        )
        output.pack(side="left", fill="both", expand=True)
        yscroll.config(command=output.yview)

        btn_row = tk.Frame(shell, bg="#0e1726")
        btn_row.pack(fill="x", pady=(8, 0))

        tk.Button(
            btn_row,
            text="Open Log Folder",
            command=lambda: subprocess.Popen(["xdg-open", os.path.dirname(log_path)], start_new_session=True),
            bg="#2980b9",
            fg="white",
            relief="flat",
            font=("Helvetica", 10, "bold"),
            padx=10,
            pady=4,
        ).pack(side="left")

        tk.Button(
            btn_row,
            text="Close",
            command=popup.destroy,
            bg="#7f8c8d",
            fg="white",
            relief="flat",
            font=("Helvetica", 10, "bold"),
            padx=10,
            pady=4,
        ).pack(side="right")

        state = {"offset": 0, "ticks": 0}
        if not running_hint:
            running_hint = "Script running in terminal. Follow prompts there."
        self._append_sd_progress_line(output, f"Log file: {log_path}\n")

        def poll_output():
            if not popup.winfo_exists():
                return

            try:
                if os.path.exists(log_path):
                    with open(log_path, "r", encoding="utf-8", errors="replace") as f:
                        f.seek(state["offset"])
                        chunk = f.read()
                        state["offset"] = f.tell()
                    if chunk:
                        self._append_sd_progress_line(output, chunk)
            except Exception:
                self._append_sd_progress_line(output, traceback.format_exc() + "\n")

            proc = getattr(self, "_sd_terminal_process", None)
            if proc is None:
                state["ticks"] += 1
                status_var.set("Launching terminal...")
                if state["ticks"] > 30:
                    status_var.set("Still waiting for terminal launch. Check desktop for a terminal prompt.")
                popup.after(500, poll_output)
                return

            code = proc.poll()
            if code is None:
                status_var.set(running_hint)
                popup.after(500, poll_output)
                return

            if code == 0:
                status_var.set("Terminal process exited successfully.")
            else:
                status_var.set(f"Terminal process exited with code {code}.")

        popup.after(200, poll_output)
        return popup

    def launch_move_db_script_in_terminal(self, mode, log_path=None, source_db="", target_db="", sd_mount=""):
        def write_log(msg):
            if not log_path:
                return
            try:
                os.makedirs(os.path.dirname(log_path), exist_ok=True)
                with open(log_path, "a", encoding="utf-8") as lf:
                    lf.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
            except Exception:
                pass

        app_root = os.path.dirname(os.path.abspath(__file__))
        script_dir = app_root
        script_path = os.path.join(script_dir, "migrate_aiss_db_via_sd.sh")
        mode = str(mode or "").strip().lower()
        if mode not in ("export", "import"):
            write_log(f"ERROR: invalid move mode: {mode}")
            messagebox.showwarning("MOVE DB", "Mode must be export or import.")
            return False

        write_log(f"MOVE DB launch requested (mode={mode})")
        write_log(f"script_path={script_path}")
        if not os.path.exists(script_path):
            write_log("ERROR: migration script missing")
            messagebox.showerror(
                "Script Missing",
                "Internal DB migration script is missing.\n\n"
                f"Expected:\n{script_path}\n\n"
                "This build is configured for internal-only shipping assets.",
            )
            return False

        run_cmd = f"cd {shlex.quote(script_dir)} && ./migrate_aiss_db_via_sd.sh {shlex.quote(mode)}"
        if source_db and mode == "export":
            run_cmd += f" --source-db {shlex.quote(source_db)}"
        if target_db and mode == "import":
            run_cmd += f" --target-db {shlex.quote(target_db)}"
        if sd_mount:
            run_cmd += f" --sd-mount {shlex.quote(sd_mount)}"

        if log_path:
            run_cmd += f" 2>&1 | tee -a {shlex.quote(log_path)}"

        write_log(f"run_cmd={run_cmd}")
        bash_cmd = ["bash", "-lc", run_cmd]
        terminal_attempts = [
            ["x-terminal-emulator", "-e", *bash_cmd],
            ["gnome-terminal", "--", *bash_cmd],
            ["xfce4-terminal", "--command", f"bash -lc {shlex.quote(run_cmd)}"],
            ["lxterminal", "--command", f"bash -lc {shlex.quote(run_cmd)}"],
            ["konsole", "-e", *bash_cmd],
            ["mate-terminal", "--", *bash_cmd],
            ["xterm", "-e", *bash_cmd],
        ]

        # Ensure desktop/terminal can receive focus and input while PA stays open.
        self.prepare_external_app_handoff()
        write_log("external app handoff prepared")

        for cmd in terminal_attempts:
            exe = cmd[0]
            if not shutil.which(exe):
                write_log(f"terminal missing: {exe}")
                continue
            try:
                proc = subprocess.Popen(cmd, cwd=script_dir, start_new_session=True)
                if proc.poll() is None:
                    self._sd_terminal_process = proc
                    write_log(f"terminal started: {exe} (pid={proc.pid})")
                    return True
                write_log(f"terminal exited immediately: {exe} (code={proc.poll()})")
            except Exception:
                write_log(f"terminal launch exception: {exe}\n{traceback.format_exc()}")

        write_log("ERROR: no supported terminal launcher started")
        messagebox.showinfo(
            "Run Manually",
            "No supported terminal launcher was found.\n\n"
            "Run this command in a terminal:\n\n"
            f"{run_cmd}"
        )
        return False

    def launch_format_backup_drive_script_in_terminal(self, log_path=None):
        def write_log(msg):
            if not log_path:
                return
            try:
                os.makedirs(os.path.dirname(log_path), exist_ok=True)
                with open(log_path, "a", encoding="utf-8") as lf:
                    lf.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
            except Exception:
                pass

        app_root = os.path.dirname(os.path.abspath(__file__))
        script_dir = app_root
        script_path = os.path.join(script_dir, "format_backup_drive.sh")
        write_log("FORMAT BACKUP DRIVE launch requested")
        write_log(f"script_path={script_path}")
        if not os.path.exists(script_path):
            write_log("ERROR: format script missing")
            messagebox.showerror(
                "Script Missing",
                "Format Backup drive script is missing.\n\n"
                f"Expected:\n{script_path}",
            )
            return False

        run_cmd = f"cd {shlex.quote(script_dir)} && bash ./format_backup_drive.sh"
        if log_path:
            run_cmd += f" 2>&1 | tee -a {shlex.quote(log_path)}"

        write_log(f"run_cmd={run_cmd}")
        bash_cmd = ["bash", "-lc", run_cmd]
        terminal_attempts = [
            ["x-terminal-emulator", "-e", *bash_cmd],
            ["gnome-terminal", "--", *bash_cmd],
            ["xfce4-terminal", "--command", f"bash -lc {shlex.quote(run_cmd)}"],
            ["lxterminal", "--command", f"bash -lc {shlex.quote(run_cmd)}"],
            ["konsole", "-e", *bash_cmd],
            ["mate-terminal", "--", *bash_cmd],
            ["xterm", "-e", *bash_cmd],
        ]

        # Ensure desktop/terminal can receive focus and input while PA stays open.
        self.prepare_external_app_handoff()
        write_log("external app handoff prepared")

        for cmd in terminal_attempts:
            exe = cmd[0]
            if not shutil.which(exe):
                write_log(f"terminal missing: {exe}")
                continue
            try:
                proc = subprocess.Popen(cmd, cwd=script_dir, start_new_session=True)
                if proc.poll() is None:
                    self._sd_terminal_process = proc
                    write_log(f"terminal started: {exe} (pid={proc.pid})")
                    return True
                write_log(f"terminal exited immediately: {exe} (code={proc.poll()})")
            except Exception:
                write_log(f"terminal launch exception: {exe}\n{traceback.format_exc()}")

        write_log("ERROR: no supported terminal launcher started")
        messagebox.showinfo(
            "Run Manually",
            "No supported terminal launcher was found.\n\n"
            "Run this command in a terminal:\n\n"
            f"{run_cmd}"
        )
        return False

    def launch_install_optional_apps_script_in_terminal(self, log_path=None, browser_pref=None, email_only=False):
        def write_log(msg):
            if not log_path:
                return
            try:
                os.makedirs(os.path.dirname(log_path), exist_ok=True)
                with open(log_path, "a", encoding="utf-8") as lf:
                    lf.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
            except Exception:
                pass

        app_root = os.path.dirname(os.path.abspath(__file__))
        script_dir = app_root
        script_path = os.path.join(script_dir, "install_optional_notes_browser.sh")
        write_log("OPTIONAL APPS launch requested")
        write_log(f"script_path={script_path}")
        if not os.path.exists(script_path):
            write_log("ERROR: optional apps script missing")
            messagebox.showerror(
                "Script Missing",
                "Optional app installer script is missing.\n\n"
                f"Expected:\n{script_path}",
            )
            return False

        run_cmd = f"cd {shlex.quote(script_dir)} && bash ./install_optional_notes_browser.sh"
        if email_only:
            run_cmd += " --email-only"
        if browser_pref:
            run_cmd += f" --browser {shlex.quote(str(browser_pref))}"
        if log_path:
            run_cmd += f" 2>&1 | tee -a {shlex.quote(log_path)}"

        write_log(f"run_cmd={run_cmd}")
        bash_cmd = ["bash", "-lc", run_cmd]
        terminal_attempts = [
            ["x-terminal-emulator", "-e", *bash_cmd],
            ["gnome-terminal", "--", *bash_cmd],
            ["xfce4-terminal", "--command", f"bash -lc {shlex.quote(run_cmd)}"],
            ["lxterminal", "--command", f"bash -lc {shlex.quote(run_cmd)}"],
            ["konsole", "-e", *bash_cmd],
            ["mate-terminal", "--", *bash_cmd],
            ["xterm", "-e", *bash_cmd],
        ]

        # Ensure desktop/terminal can receive focus and input while PA stays open.
        self.prepare_external_app_handoff()
        write_log("external app handoff prepared")

        for cmd in terminal_attempts:
            exe = cmd[0]
            if not shutil.which(exe):
                write_log(f"terminal missing: {exe}")
                continue
            try:
                proc = subprocess.Popen(cmd, cwd=script_dir, start_new_session=True)
                if proc.poll() is None:
                    self._sd_terminal_process = proc
                    write_log(f"terminal started: {exe} (pid={proc.pid})")
                    return True
                write_log(f"terminal exited immediately: {exe} (code={proc.poll()})")
            except Exception:
                write_log(f"terminal launch exception: {exe}\n{traceback.format_exc()}")

        write_log("ERROR: no supported terminal launcher started")
        messagebox.showinfo(
            "Run Manually",
            "No supported terminal launcher was found.\n\n"
            "Run this command in a terminal:\n\n"
            f"{run_cmd}"
        )
        return False

    def launch_recover_data_backup_script_in_terminal(self, log_path=None):
        def write_log(msg):
            if not log_path:
                return
            try:
                os.makedirs(os.path.dirname(log_path), exist_ok=True)
                with open(log_path, "a", encoding="utf-8") as lf:
                    lf.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
            except Exception:
                pass

        app_root = os.path.dirname(os.path.abspath(__file__))
        script_dir = app_root
        script_path = os.path.join(script_dir, "recover_data_from_backup.sh")
        write_log("RECOVER DATA FROM BACKUP launch requested")
        write_log(f"script_path={script_path}")
        if not os.path.exists(script_path):
            write_log("ERROR: recovery script missing")
            messagebox.showerror(
                "Script Missing",
                "Recover data script is missing.\n\n"
                f"Expected:\n{script_path}",
            )
            return False

        run_cmd = f"cd {shlex.quote(script_dir)} && bash ./recover_data_from_backup.sh"
        if log_path:
            run_cmd += f" 2>&1 | tee -a {shlex.quote(log_path)}"

        write_log(f"run_cmd={run_cmd}")
        bash_cmd = ["bash", "-lc", run_cmd]
        terminal_attempts = [
            ["x-terminal-emulator", "-e", *bash_cmd],
            ["gnome-terminal", "--", *bash_cmd],
            ["xfce4-terminal", "--command", f"bash -lc {shlex.quote(run_cmd)}"],
            ["lxterminal", "--command", f"bash -lc {shlex.quote(run_cmd)}"],
            ["konsole", "-e", *bash_cmd],
            ["mate-terminal", "--", *bash_cmd],
            ["xterm", "-e", *bash_cmd],
        ]

        # Ensure desktop/terminal can receive focus and input while PA stays open.
        self.prepare_external_app_handoff()
        write_log("external app handoff prepared")

        for cmd in terminal_attempts:
            exe = cmd[0]
            if not shutil.which(exe):
                write_log(f"terminal missing: {exe}")
                continue
            try:
                proc = subprocess.Popen(cmd, cwd=script_dir, start_new_session=True)
                if proc.poll() is None:
                    self._sd_terminal_process = proc
                    write_log(f"terminal started: {exe} (pid={proc.pid})")
                    return True
                write_log(f"terminal exited immediately: {exe} (code={proc.poll()})")
            except Exception:
                write_log(f"terminal launch exception: {exe}\n{traceback.format_exc()}")

        write_log("ERROR: no supported terminal launcher started")
        messagebox.showinfo(
            "Run Manually",
            "No supported terminal launcher was found.\n\n"
            "Run this command in a terminal:\n\n"
            f"{run_cmd}"
        )
        return False

    def toggle_auto_email_on_login(self):
        enabled = bool(getattr(self, "auto_email_on_login_var", tk.BooleanVar(value=False)).get())
        self.auto_open_email_on_login = enabled
        self.save_app_settings({"auto_open_email_on_login": enabled})

    def is_performance_mode(self):
        if not self.is_zero_hardware():
            return False
        return bool(getattr(self, "performance_mode_enabled", True))

    def toggle_performance_mode(self):
        enabled = bool(getattr(self, "performance_mode_var", tk.BooleanVar(value=True)).get())
        if not self.is_zero_hardware():
            enabled = False
        self.performance_mode_enabled = enabled
        self.save_app_settings({"performance_mode": enabled})

        # Apply cadence updates immediately where active.
        self.start_top_menu_timer()
        if getattr(self, "planner_alert_var", None) is not None:
            self.refresh_planner_alerts()
        if getattr(self, "_header_ticker_var", None) is not None:
            self.stop_header_ticker()
            self.start_header_ticker()

    def create_ship_sd_task(self, action_title="CREATE SD Disk", build_profile="zero2"):
        if not self.ensure_logged_in():
            return

        app_root = os.path.dirname(os.path.abspath(__file__))
        required_clone_files = [
            os.path.join(app_root, "pi_assistant.py"),
            os.path.join(app_root, "pi_assistant_launcher.py"),
            os.path.join(app_root, "zero_owner_registration.json"),
        ]
        missing_files = [path for path in required_clone_files if not os.path.exists(path)]
        if missing_files:
            messagebox.showerror(
                action_title,
                "Clone preflight failed. Required files are missing:\n\n" + "\n".join(missing_files),
            )
            return

        default_size = "128"
        sd_size = simpledialog.askstring(
            action_title,
            "Enter expected SD card size in GB for the PiAlamode image:\n(Example: 120)",
            initialvalue=default_size,
            parent=self.root,
        )
        if sd_size is None:
            if not messagebox.askyesno(action_title, f"No size entered. Run with default {default_size} GB?"):
                return
            sd_size = default_size

        default_target_user = str(os.getenv("USER") or "janusgj").strip() or "janusgj"
        target_user = simpledialog.askstring(
            action_title,
            "Enter target Pi username for app install path (example: janusgj or user):",
            initialvalue=default_target_user,
            parent=self.root,
        )
        if target_user is None:
            return
        target_user = str(target_user).strip()
        if not target_user:
            messagebox.showwarning(action_title, "Target username cannot be blank.")
            return

        default_edition = "General"
        market_edition = simpledialog.askstring(
            action_title,
            "Enter vertical market edition label for shipping printout:\n(Example: Dental, Legal, Manufacturing)",
            initialvalue=default_edition,
            parent=self.root,
        )
        if market_edition is None:
            return
        market_edition = str(market_edition).strip()
        if not market_edition:
            market_edition = default_edition

        forced_profile = "zero2"
        if str(build_profile or "").strip().lower() != forced_profile:
            self.log_info(f"create_ship_sd_task: forcing build_profile to {forced_profile}")
        build_profile = forced_profile

        logs_dir = os.path.join(app_root, "ship_records")
        try:
            os.makedirs(logs_dir, exist_ok=True)
            probe_path = os.path.join(logs_dir, ".write_test")
            with open(probe_path, "w", encoding="utf-8") as probe:
                probe.write("ok")
            os.remove(probe_path)
        except Exception:
            logs_dir = os.path.join(tempfile.gettempdir(), "alamode_ship_records")
            os.makedirs(logs_dir, exist_ok=True)
        log_path = os.path.join(logs_dir, f"create_sd_progress_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")

        self._sd_terminal_process = None
        migrate_host = ""
        if messagebox.askyesno(action_title, "Migrate approved data tables from this Pi into this SD build?"):
            migrate_host = "local"

        started = self.launch_ship_sd_script_in_terminal(
            sd_size,
            log_path=log_path,
            migrate_host=migrate_host,
            target_user=target_user,
            build_profile=build_profile,
            market_edition=market_edition,
        )
        if started:
            self.show_sd_progress_popup(action_title, log_path)
            messagebox.showinfo(
                action_title,
                "SD script launched in a terminal window.\n\n"
                "Insert the SD card, follow prompts, and complete imaging/staging there.\n"
                f"Target app user: {target_user}\n"
                f"Build profile: {build_profile}\n"
                f"Edition: {market_edition}\n"
                "After the final Finished? prompt, the terminal process exits automatically."
            )

    def create_move_db_task(self, action_title="MOVE DB"):
        if not self.ensure_logged_in():
            return

        mode_choice = messagebox.askyesnocancel(
            action_title,
            "Choose data move mode:\n\n"
            "Yes = EXPORT DB from this system to SD\n"
            "No  = IMPORT DB from SD to this system\n"
            "Cancel = abort"
        )
        if mode_choice is None:
            return

        mode = "export" if bool(mode_choice) else "import"
        app_root = os.path.dirname(os.path.abspath(__file__))
        db_path = self.get_sqlite_db_path()

        logs_dir = os.path.join(app_root, "ship_records")
        try:
            os.makedirs(logs_dir, exist_ok=True)
            probe_path = os.path.join(logs_dir, ".write_test")
            with open(probe_path, "w", encoding="utf-8") as probe:
                probe.write("ok")
            os.remove(probe_path)
        except Exception:
            logs_dir = os.path.join(tempfile.gettempdir(), "alamode_ship_records")
            os.makedirs(logs_dir, exist_ok=True)

        log_path = os.path.join(logs_dir, f"move_db_progress_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
        self._sd_terminal_process = None

        started = self.launch_move_db_script_in_terminal(
            mode,
            log_path=log_path,
            source_db=db_path,
            target_db=db_path,
        )
        if started:
            self.show_sd_progress_popup(
                action_title,
                log_path,
                running_hint=(
                    "Migration script running in terminal. Follow prompts there "
                    "(SD selection, checksum checks, and final FINISH confirmation)."
                ),
            )
            messagebox.showinfo(
                action_title,
                "MOVE DB script launched in a terminal window.\n\n"
                f"Mode: {mode.upper()}\n"
                "Follow prompts in terminal and reply yes to FINISH when complete."
            )

    def create_format_backup_drive_task(self, action_title="Format Backup drive"):
        if not self.ensure_logged_in():
            return

        app_root = os.path.dirname(os.path.abspath(__file__))
        logs_dir = os.path.join(app_root, "ship_records")
        try:
            os.makedirs(logs_dir, exist_ok=True)
            probe_path = os.path.join(logs_dir, ".write_test")
            with open(probe_path, "w", encoding="utf-8") as probe:
                probe.write("ok")
            os.remove(probe_path)
        except Exception:
            logs_dir = os.path.join(tempfile.gettempdir(), "alamode_ship_records")
            os.makedirs(logs_dir, exist_ok=True)

        log_path = os.path.join(logs_dir, f"format_backup_drive_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
        self._sd_terminal_process = None

        started = self.launch_format_backup_drive_script_in_terminal(log_path=log_path)
        if started:
            self.show_sd_progress_popup(
                action_title,
                log_path,
                running_hint=(
                    "Format script running in terminal. Confirm the correct flash drive there "
                    "before erase/format continues."
                ),
            )
            messagebox.showinfo(
                action_title,
                "Format Backup drive script launched in a terminal window.\n\n"
                "Follow prompts there to select the flash drive and confirm formatting."
            )

    def create_install_optional_apps_task(self, action_title="Install FeatherPad + Browser (Optional)"):
        if not self.ensure_logged_in():
            return

        app_root = os.path.dirname(os.path.abspath(__file__))
        logs_dir = os.path.join(app_root, "ship_records")
        try:
            os.makedirs(logs_dir, exist_ok=True)
            probe_path = os.path.join(logs_dir, ".write_test")
            with open(probe_path, "w", encoding="utf-8") as probe:
                probe.write("ok")
            os.remove(probe_path)
        except Exception:
            logs_dir = os.path.join(tempfile.gettempdir(), "alamode_ship_records")
            os.makedirs(logs_dir, exist_ok=True)

        log_path = os.path.join(logs_dir, f"install_optional_apps_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
        self._sd_terminal_process = None

        browser_pref = self.prompt_for_web_browser_choice()
        if not browser_pref:
            browser_pref = self.get_preferred_web_browser()
        else:
            # Persist immediately so the current app session uses the same choice
            # even before the optional installer process completes.
            browser_pref = self.save_web_browser_preference(browser_pref)

        started = self.launch_install_optional_apps_script_in_terminal(log_path=log_path, browser_pref=browser_pref)
        if started:
            self.show_sd_progress_popup(
                action_title,
                log_path,
                running_hint=(
                    "Optional app installer running in terminal. Follow sudo/apt prompts there "
                    "to install FeatherPad and choose/install the browser policy for this device."
                ),
            )
            messagebox.showinfo(
                action_title,
                "Optional app installer launched in a terminal window.\n\n"
                "Use this after Pi Assistant is running when you choose to add FeatherPad "
                "and configure browser choice (Zero: Epiphany only; others: Firefox or Chrome)."
            )


    def confirm_owner_operator_for_optional_installer(self):
        """Require owner/operator confirmation before launching optional browser installer."""
        if not self.ensure_logged_in():
            return False

        reg_user = self.get_registered_login_username()
        if not reg_user:
            messagebox.showerror("Registration Required", "Owner registration is required before running installer tasks.")
            return False

        if str(self.session_user or "").strip() != str(reg_user).strip():
            messagebox.showerror(
                "Owner Authorization Required",
                "Only the registered Owner/Operator can run the optional browser installer."
            )
            return False

        prompt = simpledialog.askstring(
            "Owner Confirmation",
            "Enter owner password to continue with optional browser installer:",
            show="*",
            parent=self.root,
        )
        if prompt is None:
            return False

        if not self.verify_owner_password(prompt):
            messagebox.showerror("Access Denied", "Owner password is incorrect.")
            return False

        return True

    def create_recover_data_backup_task(self, action_title="Recover Data From Backup"):
        if not self.ensure_logged_in():
            return

        app_root = os.path.dirname(os.path.abspath(__file__))
        logs_dir = os.path.join(app_root, "ship_records")
        try:
            os.makedirs(logs_dir, exist_ok=True)
            probe_path = os.path.join(logs_dir, ".write_test")
            with open(probe_path, "w", encoding="utf-8") as probe:
                probe.write("ok")
            os.remove(probe_path)
        except Exception:
            logs_dir = os.path.join(tempfile.gettempdir(), "alamode_ship_records")
            os.makedirs(logs_dir, exist_ok=True)

        log_path = os.path.join(logs_dir, f"recover_data_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
        self._sd_terminal_process = None

        started = self.launch_recover_data_backup_script_in_terminal(log_path=log_path)
        if started:
            self.show_sd_progress_popup(
                action_title,
                log_path,
                running_hint=(
                    "Recovery script running in terminal. Select the backup archive and confirm "
                    "data-only restore when prompted."
                ),
            )
            messagebox.showinfo(
                action_title,
                "Recover Data From Backup script launched in a terminal window.\n\n"
                "Use this on a replacement registered AISS system to restore data only."
            )

    def show_minimal_main_menu(self):
        if not self.prepare_screen():
            return

        main_frame = tk.Frame(self.root, bg=self.theme_green_light)
        main_frame.pack(expand=True, fill="both")

        header = tk.Frame(main_frame, bg=self.theme_green_dark, highlightthickness=2, highlightbackground=self.theme_green_line)
        header.pack(fill="x", padx=16, pady=(12, 6))
        header_top = tk.Frame(header, bg=self.theme_green_dark)
        header_top.pack(fill="x", padx=14, pady=(8, 2))
        tk.Label(
            header_top,
            text=COMPANY_NAME.upper(),
            fg="white",
            bg=self.theme_green_dark,
            font=("Helvetica", 16, "bold"),
        ).pack(side="left", anchor="w")
        self.add_logo_to_frame(header_top, bg=self.theme_green_dark, padx=(0, 2), pady=0)
        tk.Label(
            header,
            text="Minimal Release Mode: peo, pla, ite, state, coa",
            fg=self.theme_green_light,
            bg=self.theme_green_dark,
            font=("Helvetica", 10),
        ).pack(anchor="w", padx=14, pady=(0, 8))

        strip = tk.Frame(main_frame, bg=self.theme_green_light, highlightthickness=1, highlightbackground=self.theme_green_line)
        strip.pack(fill="x", padx=16, pady=(0, 8))
        if self.is_zero_profile():
            actions = [
                ("DATA", self.show_record_maintenance, "#1a6fa0", "#2980b9"),
                ("MONEY", self.show_money_workspace_screen, "#1a5a1a", "#1e8449"),
                ("WEB", self.show_pi_alamode_web_resources, "#1a5a3a", "#1e8449"),
            ]
        else:
            actions = [
                ("DATA", self.show_record_maintenance, "#1a6fa0", "#2980b9"),
                ("MONEY", self.show_money_workspace_screen, "#1a5a1a", "#1e8449"),
                ("TIME", self.show_office_time_ledger_screen, "#5b3f96", "#7d5ba6"),
                ("WEB", self.show_pi_alamode_web_resources, "#1a5a3a", "#1e8449"),
                ("EMAIL", self.launch_default_email_client, "#7b3f00", "#a04000"),
                ("NOTES", self.launch_featherpad_notes, "#3d1f6e", "#6c3483"),
            ]
        for label, cmd, bg, hover in actions:
            tk.Button(
                strip,
                text=label,
                command=cmd,
                bg=bg,
                fg="white",
                relief="flat",
                font=("Helvetica", 10, "bold"),
                padx=16,
                pady=5,
                cursor="hand2",
                activebackground=hover,
                activeforeground="white",
            ).pack(side="left", padx=(0, 6), pady=6)

        info = tk.LabelFrame(main_frame, text="Release Scope", bg=self.theme_green_light, fg=self.theme_green_dark,
                             font=("Helvetica", 12, "bold"), highlightthickness=1, highlightbackground=self.theme_green_line)
        info.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        tk.Label(
            info,
            text=(
                "Legacy modules are disabled in this release profile:\n"
                "- Billable timer and logs\n"
                "- Office time logs\n"
                "- Legacy ledger workflow screens"
            ),
            bg=self.theme_green_light,
            fg="#1a3a1a",
            justify="left",
            font=("Helvetica", 12),
        ).pack(anchor="w", padx=14, pady=14)

        footer = tk.Frame(main_frame, bg=self.theme_green_light, highlightthickness=1, highlightbackground=self.theme_green_line)
        footer.pack(side="bottom", fill="x", padx=16, pady=(4, 10))
        tk.Label(
            footer,
            text=self.get_registration_date_display(),
            fg=self.theme_green_dark,
            bg=self.theme_green_light,
            font=("Helvetica", 10),
            anchor="w",
        ).pack(side="left")
        tk.Button(footer, text="LOGOUT", width=14, height=1, bg="#c0392b", fg="white", command=self.logout).pack(side="right")

    def _migrate_peo_pla_state_zip_lengths(self, cursor):
        """Normalize peo/pla lengths: state=3, zip=12."""
        # and destructive rebuilds can fail under foreign key enforcement.
        # Normalize stored values to the requested effective lengths instead.
        cursor.execute(
            """
            UPDATE peo
            SET state = CASE WHEN state IS NULL THEN NULL ELSE SUBSTR(state, 1, 3) END,
                zip = CASE WHEN zip IS NULL THEN NULL ELSE SUBSTR(zip, 1, 12) END
            WHERE LENGTH(COALESCE(state, '')) > 3 OR LENGTH(COALESCE(zip, '')) > 12
            """
        )
        cursor.execute(
            """
            UPDATE pla
            SET state = CASE WHEN state IS NULL THEN NULL ELSE SUBSTR(state, 1, 3) END,
                zip = CASE WHEN zip IS NULL THEN NULL ELSE SUBSTR(zip, 1, 10) END
            WHERE LENGTH(COALESCE(state, '')) > 3 OR LENGTH(COALESCE(zip, '')) > 10
            """
        )

    def bind_tab_navigation(self, fields_list):
        """Bind Tab/Shift+Tab to move between entry fields."""
        for field in fields_list:
            def on_tab(event):
                next_w = event.widget.tk_focusNext()
                if next_w:
                    next_w.focus_set()
                return 'break'
            def on_shift_tab(event):
                prev_w = event.widget.tk_focusPrev()
                if prev_w:
                    prev_w.focus_set()
                return 'break'
            field.bind('<Tab>', on_tab)
            field.bind('<Shift-Tab>', on_shift_tab)

    def bind_enter_navigation(self, fields_list, on_submit=None, on_enter_key=None):
        """Bind Enter to advance through fields; submit when Enter is pressed on the last field."""
        for i, field in enumerate(fields_list):
            def on_enter(event, idx=i):
                if callable(on_enter_key):
                    on_enter_key()
                if idx < len(fields_list) - 1:
                    try:
                        fields_list[idx + 1].focus_set()
                    except Exception:
                        nxt = event.widget.tk_focusNext()
                        if nxt:
                            nxt.focus_set()
                else:
                    if callable(on_submit):
                        on_submit()
                return 'break'

            field.bind('<Return>', on_enter)
            field.bind('<KP_Enter>', on_enter)

    def log_debug(self, message):
        if self.debug_mode:
            self.logger.debug(message)

    def log_info(self, message):
        self.logger.info(message)

    def log_error(self, message):
        self.logger.error(message)

    def get_help_overrides_path(self):
        app_root = os.path.dirname(os.path.abspath(__file__))
        return os.path.join(app_root, "user_help_overrides.json")

    def load_help_overrides(self):
        if self.screen_help_overrides is not None:
            return self.screen_help_overrides
        path = self.get_help_overrides_path()
        if not os.path.exists(path):
            self.screen_help_overrides = {}
            return self.screen_help_overrides
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            self.screen_help_overrides = payload if isinstance(payload, dict) else {}
        except Exception as e:
            self.log_error(f"load_help_overrides: {e}")
            self.screen_help_overrides = {}
        return self.screen_help_overrides

    def save_help_overrides(self):
        path = self.get_help_overrides_path()
        payload = self.load_help_overrides()
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
                f.write("\n")
            return True
        except Exception as e:
            self.log_error(f"save_help_overrides: {e}")
            messagebox.showerror("Save Error", f"Unable to save help instructions: {e}")
            return False

    def get_user_help_text(self, screen_key, default_text):
        payload = self.load_help_overrides()
        user_key = self.session_user or "default"
        return (
            payload.get(user_key, {}).get(screen_key)
            or payload.get("default", {}).get(screen_key)
            or default_text
        )

    def show_screen_help(self, screen_key, default_text, help_title="Screen Help"):
        help_text = self.get_user_help_text(screen_key, default_text)
        messagebox.showinfo(help_title, help_text)

    def edit_screen_help(self, screen_key, default_text, help_title="Edit Screen Help"):
        user_key = self.session_user or "default"
        payload = self.load_help_overrides()
        user_map = payload.setdefault(user_key, {})

        edit_win = tk.Toplevel(self.root)
        edit_win.title(help_title)
        edit_win.geometry("760x520+120+120")
        edit_win.transient(self.root)
        edit_win.grab_set()

        tk.Label(edit_win, text=f"User: {user_key} | Screen: {screen_key}", anchor="w", font=("Helvetica", 12, "bold")).pack(fill="x", padx=10, pady=(10, 6))
        text = tk.Text(edit_win, wrap="word", font=("Helvetica", 12))
        text.pack(fill="both", expand=True, padx=10, pady=6)
        text.insert("1.0", self.get_user_help_text(screen_key, default_text))

        btn_row = tk.Frame(edit_win)
        btn_row.pack(fill="x", padx=10, pady=(4, 10))

        def save_and_close():
            user_map[screen_key] = text.get("1.0", tk.END).strip()
            if self.save_help_overrides():
                edit_win.destroy()

        def reset_to_default():
            text.delete("1.0", tk.END)
            text.insert("1.0", default_text)

        tk.Button(btn_row, text="SAVE", width=12, command=save_and_close, bg="#27ae60", fg="white").pack(side="left", padx=4)
        tk.Button(btn_row, text="RESET DEFAULT", width=14, command=reset_to_default, bg="#2980b9", fg="white").pack(side="left", padx=4)
        tk.Button(btn_row, text="CANCEL", width=12, command=edit_win.destroy, bg="#7f8c8d", fg="white").pack(side="right", padx=4)

    def add_screen_help_buttons(self, parent, screen_key, default_text, help_title="Screen Help"):
        tk.Button(
            parent,
            text="HELP",
            width=12,
            command=lambda: self.show_screen_help(screen_key, default_text, help_title=help_title),
            bg="#16a085",
            fg="white",
        ).pack(side="left", padx=4)
        tk.Button(
            parent,
            text="EDIT HELP",
            width=12,
            command=lambda: self.edit_screen_help(screen_key, default_text, help_title=f"Edit {help_title}"),
            bg="#1f618d",
            fg="white",
        ).pack(side="left", padx=4)

    def setup_top_menu_bar(self):
        """Create top menu bar shell (timer/user status shown in-window, not duplicated in menu)."""
        self.menu_bar = tk.Menu(self.root)
        self.menu_bar.add_command(label="JAIE")
        self.root.config(menu=self.menu_bar)

    def get_logo_image_path(self):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        candidates = [
            os.path.join(base_dir, "assets", LOGO_FILENAME),
            os.path.join(base_dir, LOGO_FILENAME),
            os.path.join(os.path.expanduser("~/Pictures"), "Janus-Logo", LOGO_FILENAME),
            os.path.join(os.path.expanduser("~/Pictures"), LOGO_FILENAME),
        ]
        for candidate in candidates:
            if os.path.isfile(candidate):
                return candidate
        return None

    def get_logo_photo(self):
        if self._logo_photo is not None:
            return self._logo_photo
        logo_path = self.get_logo_image_path()
        if not logo_path:
            return None
        try:
            self._logo_photo = tk.PhotoImage(file=logo_path)
        except Exception as e:
            self.log_error(f"get_logo_photo: {e}")
            self._logo_photo = None
        return self._logo_photo

    def add_logo_to_frame(self, parent, bg, padx=0, pady=0):
        logo_photo = self.get_logo_photo()
        if not logo_photo:
            return None
        logo_label = tk.Label(parent, image=logo_photo, bg=bg)
        logo_label.image = logo_photo
        logo_label.pack(side="right", padx=padx, pady=pady)
        return logo_label

    def add_logo_to_corner(self, parent, bg, x=16, y=12):
        logo_photo = self.get_logo_photo()
        if not logo_photo:
            return None
        logo_label = tk.Label(parent, image=logo_photo, bg=bg)
        logo_label.image = logo_photo
        logo_label.place(relx=1.0, x=-x, y=y, anchor="ne")
        logo_label.lift()
        return logo_label

    def update_office_status_vars(self):
        """Update shared office status text variables from current login/session state."""
        office_start = self.office_session_started_at or self.login_time
        if self.in_building and office_start and self.session_user:
            elapsed_seconds = int((datetime.now() - office_start).total_seconds())
            hours, minutes, seconds = self.format_elapsed_hms(elapsed_seconds)
            self.office_status_var.set(f"User: {self.session_user} | In Office: {hours}h {minutes:02d}m {seconds:02d}s")
            return True
        self.office_status_var.set("User: (not logged in) | In Office: 0h 00m 00s")
        return False

    def add_office_status_strip(self):
        """Render a single office-status line at the top of each logged-in screen."""
        strip = tk.Frame(self.root, bg="#1f2f1f", height=28)
        strip.pack(side="top", fill="x")
        strip.pack_propagate(False)
        tk.Label(
            strip,
            textvariable=self.office_status_var,
            bg="#1f2f1f",
            fg="#7CFC00",
            font=("Helvetica", 12, "bold"),
            anchor="w",
            justify="left",
        ).pack(side="left", padx=10)

    def update_top_menu_timer(self):
        """Refresh in-office timer/status variables and keep tick loop running."""
        tick_ms = 5000 if self.is_performance_mode() else 1000
        try:
            running = self.update_office_status_vars()
            if running:
                self.menu_timer_after_id = self.root.after(tick_ms, self.update_top_menu_timer)
            else:
                self.menu_timer_after_id = None
        except Exception as e:
            self.log_error(f"update_top_menu_timer: {e}")
            office_start = self.office_session_started_at or self.login_time
            if self.in_building and office_start and self.session_user:
                self.menu_timer_after_id = self.root.after(tick_ms, self.update_top_menu_timer)
            else:
                self.menu_timer_after_id = None

    def start_top_menu_timer(self):
        if self.menu_timer_after_id:
            try:
                self.root.after_cancel(self.menu_timer_after_id)
            except Exception:
                pass
            self.menu_timer_after_id = None
        self.update_top_menu_timer()

    def stop_top_menu_timer(self):
        if self.menu_timer_after_id:
            try:
                self.root.after_cancel(self.menu_timer_after_id)
            except Exception:
                pass
            self.menu_timer_after_id = None
        self.update_top_menu_timer()

    def stop_radar_simulator(self):
        if self.radar_after_id:
            try:
                self.root.after_cancel(self.radar_after_id)
            except Exception:
                pass
            self.radar_after_id = None
        self.radar_canvas = None
        self.radar_sweep_id = None
        self.radar_targets = []

    def stop_front_door_twinkle(self):
        if self.front_door_twinkle_after_id:
            try:
                self.root.after_cancel(self.front_door_twinkle_after_id)
            except Exception:
                pass
            self.front_door_twinkle_after_id = None
        self.front_door_canvas = None
        self.front_door_star_items = []

    def start_front_door_twinkle(self, canvas, star_items):
        self.stop_front_door_twinkle()
        self.front_door_canvas = canvas
        self.front_door_star_items = star_items
        self.front_door_twinkle_phase = 0
        self._update_front_door_twinkle()

    def _update_front_door_twinkle(self):
        canvas = self.front_door_canvas
        if not canvas or not canvas.winfo_exists() or not self.front_door_star_items:
            self.stop_front_door_twinkle()
            return

        self.front_door_twinkle_phase += 1
        for i, (item_id, warm) in enumerate(self.front_door_star_items):
            intensity = math.sin((self.front_door_twinkle_phase + (i * 7)) / 10.0)
            if warm:
                color = "#fef3c7" if intensity > 0.60 else ("#fde68a" if intensity > 0.20 else "#f8dfa0")
            else:
                color = "#eef6ff" if intensity > 0.60 else ("#dbeafe" if intensity > 0.20 else "#bfd6f6")
            try:
                canvas.itemconfig(item_id, fill=color)
            except Exception:
                pass

        tick_ms = ZERO_TWINKLE_TICK_MS if self.is_performance_mode() else 140
        self.front_door_twinkle_after_id = self.root.after(tick_ms, self._update_front_door_twinkle)

    def start_radar_simulator(self, canvas, width, height):
        self.stop_radar_simulator()
        self.radar_canvas = canvas
        center_x = width // 2
        center_y = height // 2
        max_r = max(100, min(width, height) // 2 - 20)

        canvas.delete("all")
        for ring in (max_r // 4, max_r // 2, (3 * max_r) // 4, max_r):
            canvas.create_oval(center_x - ring, center_y - ring, center_x + ring, center_y + ring, outline="#143a6b")
        for x in range(40, width, 40):
            canvas.create_line(x, 0, x, height, fill="#0b2a4a")
        for y in range(40, height, 40):
            canvas.create_line(0, y, width, y, fill="#0b2a4a")
        canvas.create_line(center_x, 0, center_x, height, fill="#38bdf8", width=2)
        canvas.create_line(0, center_y, width, center_y, fill="#38bdf8", width=2)

        self.radar_targets = [
            {"call": "AA-113", "x": center_x + 110, "y": center_y - 60, "vx": -0.6, "vy": 0.4, "color": "#86efac"},
            {"call": "DL-842", "x": center_x - 160, "y": center_y - 110, "vx": 0.5, "vy": 0.3, "color": "#fca5a5"},
            {"call": "UA-090", "x": center_x + 170, "y": center_y + 120, "vx": -0.4, "vy": -0.5, "color": "#fde047"},
            {"call": "CARGO-7", "x": center_x - 90, "y": center_y + 170, "vx": 0.3, "vy": -0.4, "color": "#c4b5fd"},
            {"call": "SHUTTLE-3", "x": center_x + 10, "y": center_y - 200, "vx": 0.2, "vy": 0.6, "color": "#67e8f9"},
        ]
        self.radar_sweep_angle = 18
        self.radar_sweep_id = canvas.create_line(center_x, center_y, center_x, center_y - max_r, fill="#22d3ee", width=3)
        self._update_radar_simulator()

    def _update_radar_simulator(self):
        canvas = self.radar_canvas
        if not canvas or not canvas.winfo_exists():
            self.stop_radar_simulator()
            return

        width = max(520, int(canvas.winfo_width()))
        height = max(340, int(canvas.winfo_height()))
        center_x = width // 2
        center_y = height // 2
        max_r = max(100, min(width, height) // 2 - 20)

        self.radar_sweep_angle = (self.radar_sweep_angle + 4) % 360
        rad = math.radians(self.radar_sweep_angle)
        sx = center_x + int(math.cos(rad) * max_r)
        sy = center_y - int(math.sin(rad) * max_r)
        if self.radar_sweep_id:
            canvas.coords(self.radar_sweep_id, center_x, center_y, sx, sy)

        canvas.delete("target")
        for target in self.radar_targets:
            target["x"] += target["vx"]
            target["y"] += target["vy"]

            if target["x"] < center_x - max_r or target["x"] > center_x + max_r:
                target["vx"] *= -1
                target["x"] = max(center_x - max_r, min(center_x + max_r, target["x"]))
            if target["y"] < center_y - max_r or target["y"] > center_y + max_r:
                target["vy"] *= -1
                target["y"] = max(center_y - max_r, min(center_y + max_r, target["y"]))

            x = int(target["x"])
            y = int(target["y"])
            bearing_deg = (math.degrees(math.atan2(center_y - y, x - center_x)) + 360) % 360
            delta = abs((bearing_deg - self.radar_sweep_angle + 180) % 360 - 180)
            ping_color = "#22d3ee" if delta <= 7 else target["color"]

            canvas.create_oval(x - 5, y - 5, x + 5, y + 5, fill=ping_color, outline="", tags="target")
            canvas.create_text(x + 10, y - 10, text=target["call"], fill=target["color"], anchor="w", font=("Helvetica", 9, "bold"), tags="target")

        tick_ms = ZERO_RADAR_TICK_MS if self.is_performance_mode() else 70
        self.radar_after_id = self.root.after(tick_ms, self._update_radar_simulator)

    def prepare_screen(self, require_login=True):
        """Standard screen entry guard and reset before rendering a new screen."""
        self._stop_nav_clock()
        self.stop_header_ticker()
        self.stop_planner_alerts()
        self.stop_radar_simulator()
        self.stop_front_door_twinkle()
        if require_login and not self.ensure_logged_in():
            return False
        self.root.unbind('<Return>')
        for widget in self.root.winfo_children():
            widget.destroy()
        if require_login:
            self.add_office_status_strip()
        return True

    def fetch_scalar(self, cursor, default=None):
        row = cursor.fetchone()
        if not row:
            return default
        typed_row = cast(tuple[Any, ...], row)
        return typed_row[0] if typed_row else default

    def fetch_rows(self, cursor):
        return cast(list[tuple[Any, ...]], cursor.fetchall())

    def _db(self):
        """Return an SQLite connection to the application database."""
        return self._connect_sqlite(timeout=SQLITE_TIMEOUT_SECONDS, busy_timeout_ms=SQLITE_BUSY_TIMEOUT_MS)

    def _parse_dt(self, val):
        """Convert a string / date / datetime to a datetime object (or None)."""
        if val is None:
            return None
        if hasattr(val, "strftime"):
            return val
        s = str(val).strip()
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return datetime.strptime(s, fmt)
            except Exception:
                pass
        return None

    def stop_planner_alerts(self):
        if self.planner_alert_after_id:
            try:
                self.root.after_cancel(self.planner_alert_after_id)
            except Exception:
                pass
            self.planner_alert_after_id = None

    def get_scheduler_recurrence_options(self):
        return ["None", "Daily", "Weekly", "Monthly"]

    def get_scheduler_reminder_options(self):
        return ["None", "5 min", "15 min", "30 min", "60 min", "1 day"]

    def format_reminder_minutes(self, minutes):
        try:
            value = int(minutes)
        except Exception:
            value = 15
        if value <= 0:
            return "None"
        if value == 1440:
            return "1 day"
        return f"{value} min"

    def parse_reminder_minutes(self, label):
        text = str(label or "").strip().lower()
        if not text or text == "none":
            return 0
        if text == "1 day":
            return 1440
        digits = "".join(ch for ch in text if ch.isdigit())
        if digits:
            return max(0, int(digits))
        return 15

    def _shift_months(self, dt_value, month_delta):
        month_index = (dt_value.month - 1) + int(month_delta)
        year = dt_value.year + (month_index // 12)
        month = (month_index % 12) + 1
        day = min(dt_value.day, calendar.monthrange(year, month)[1])
        return dt_value.replace(year=year, month=month, day=day)

    def get_next_recurrence_window(self, due_at, end_at, recurrence_type):
        due_dt = self._parse_dt(due_at)
        end_dt = self._parse_dt(end_at) or due_dt
        recurrence_name = str(recurrence_type or "None").strip()
        if due_dt is None:
            return None, None
        if end_dt is None:
            end_dt = due_dt
        duration = end_dt - due_dt
        if recurrence_name == "Daily":
            next_due = due_dt + timedelta(days=1)
        elif recurrence_name == "Weekly":
            next_due = due_dt + timedelta(days=7)
        elif recurrence_name == "Monthly":
            next_due = self._shift_months(due_dt, 1)
        else:
            return None, None
        return next_due, next_due + duration


    def ensure_projects_schema(self):
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS p_projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_name TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
                )
                """
            )
            conn.commit()
            cursor.close()
            conn.close()
            return True
        except Exception as e:
            self.log_error(f"ensure_projects_schema: {e}")
            return False

    def ensure_notes_ledger_schema(self):
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS qualifiers (
                    qualifier_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    parent_table TEXT NOT NULL,
                    qualifier_kind TEXT NOT NULL,
                    qualifier_text TEXT NOT NULL,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS notes_ledger (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    note_title TEXT NOT NULL,
                    note_type_id INTEGER,
                    note_body TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                    updated_at TEXT DEFAULT (datetime('now', 'localtime'))
                )
                """
            )
            cursor.execute("PRAGMA table_info(notes_ledger)")
            existing_cols = {str(row[1] or "").strip().lower() for row in cursor.fetchall()}
            if "note_type_id" not in existing_cols:
                cursor.execute("ALTER TABLE notes_ledger ADD COLUMN note_type_id INTEGER")
            if "updated_at" not in existing_cols:
                cursor.execute("ALTER TABLE notes_ledger ADD COLUMN updated_at TEXT")
                cursor.execute(
                    "UPDATE notes_ledger SET updated_at = COALESCE(updated_at, created_at, datetime('now', 'localtime'))"
                )
            cursor.executemany(
                """
                INSERT OR IGNORE INTO qualifiers (parent_table, qualifier_kind, qualifier_text)
                VALUES ('notes_ledger', 'Type', ?)
                """,
                [(v,) for v in ("General", "Record", "Call", "Email", "Task")]
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_notes_ledger_created_at
                ON notes_ledger(created_at)
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_notes_ledger_type
                ON notes_ledger(note_type_id)
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_notes_ledger_updated_at
                ON notes_ledger(updated_at)
                """
            )
            conn.commit()
            cursor.close()
            conn.close()
            return True
        except Exception as e:
            self.log_error(f"ensure_notes_ledger_schema: {e}")
            return False

    def ensure_office_time_log_table(self):
        """Create session log table used by login/logout time tracking."""
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS office_time_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    ws_id TEXT NULL,
                    login_at TEXT NOT NULL,
                    logout_at TEXT NOT NULL,
                    duration_seconds INT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
                )
                """
            )
            conn.commit()
            cursor.close()
            conn.close()
            return True
        except Exception as e:
            self.log_error(f"ensure_office_time_log_table: {e}")
            return False

    def format_elapsed_hms(self, total_seconds):
        total_seconds = max(0, int(total_seconds))
        hours = total_seconds // 3600
        minutes = (total_seconds % 3600) // 60
        seconds = total_seconds % 60
        return hours, minutes, seconds

    def write_office_time_log(self, logout_at):
        """Persist a completed office session from login to logout."""
        if not self.session_user or not self.login_time or not logout_at:
            return False
        if not self.ensure_office_time_log_table():
            return False

        duration_seconds = int((logout_at - self.login_time).total_seconds())
        if duration_seconds < 0:
            duration_seconds = 0

        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO office_time_log (user_id, ws_id, login_at, logout_at, duration_seconds)
                VALUES (?, ?, ?, ?, ?)
                """,
                (self.session_user, self.ws_id,
                 self.login_time.strftime('%Y-%m-%d %H:%M:%S'),
                 logout_at.strftime('%Y-%m-%d %H:%M:%S'),
                 duration_seconds)
            )
            conn.commit()
            cursor.close()
            conn.close()
            return True
        except Exception as e:
            self.log_error(f"write_office_time_log: {e}")
            return False

    def get_office_time_logs(self, limit=1000):
        """Return office timer sessions for HR review, newest first."""
        if not self.ensure_office_time_log_table():
            return []
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, user_id, ws_id, login_at, logout_at, duration_seconds
                FROM office_time_log
                ORDER BY user_id ASC, login_at DESC, id DESC
                LIMIT ?
                """,
                (limit,)
            )
            rows = cursor.fetchall()
            cursor.close()
            conn.close()
            return rows
        except Exception as e:
            self.log_error(f"get_office_time_logs: {e}")
            return []

    def get_office_daily_time_summary(self, limit=90, user_id=None):
        """Return daily office-time totals grouped by work date and user."""
        if not self.ensure_office_time_log_table():
            return []
        try:
            conn = self._db()
            cursor = conn.cursor()
            params = []
            where_clause = ""
            if user_id:
                where_clause = "WHERE COALESCE(user_id, '') = ?"
                params.append(str(user_id))
            params.append(int(limit))
            cursor.execute(
                f"""
                SELECT date(login_at) AS work_date,
                       COALESCE(user_id, '') AS user_id,
                       COUNT(*) AS sessions,
                       SUM(duration_seconds) AS total_seconds,
                       MIN(login_at) AS first_login,
                       MAX(logout_at) AS last_logout
                FROM office_time_log
                {where_clause}
                GROUP BY date(login_at), COALESCE(user_id, '')
                ORDER BY work_date DESC, user_id ASC
                LIMIT ?
                """,
                tuple(params),
            )
            rows = cursor.fetchall()
            cursor.close()
            conn.close()
            return rows
        except Exception as e:
            self.log_error(f"get_office_daily_time_summary: {e}")
            return []

    def show_office_time_ledger_screen(self):
        """Show a daily office-time ledger summary with session totals."""
        if not self.ensure_logged_in():
            return
        self.ensure_office_time_log_table()
        try:
            self.prepare_screen()
            self.current_screen_id = "OFFICE_TIME_LEDGER"
            self.root.title("Office Time Ledger")

            main_frame = tk.Frame(self.root, bg="#0e1726")
            main_frame.pack(expand=True, fill="both")

            self.build_standard_action_header(
                main_frame,
                title_text="OFFICE TIME LEDGER",
                show_return=False,
                show_logout=False,
            )

            tk.Label(
                main_frame,
                text="Daily summary of time in office, grouped by day and user.",
                fg="black",
                bg="#0e1726",
                font=("Helvetica", 10),
            ).pack(anchor="w", padx=18, pady=(0, 8))

            action_row = tk.Frame(main_frame, bg="#0e1726")
            action_row.pack(fill="x", padx=16, pady=(0, 8))
            tk.Button(action_row, text="REFRESH", command=self.show_office_time_ledger_screen, bg="#0ea5e9", fg="white", relief="flat", font=("Helvetica", 10, "bold"), padx=12, pady=4).pack(side="left", padx=(0, 6))

            summary_wrap = tk.LabelFrame(main_frame, text="Daily Summary", bg="#0a1220", fg="#88b8de", font=("Helvetica", 12, "bold"), labelanchor="n")
            summary_wrap.pack(fill="both", expand=True, padx=16, pady=(0, 10))

            summary_style = ttk.Style()
            summary_style.configure("OfficeTime.Treeview", font=("Helvetica", 10), rowheight=24)
            summary_style.configure("OfficeTime.Treeview.Heading", font=("Helvetica", 10, "bold"))

            columns = ("date", "user", "sessions", "total", "first_login", "last_logout")
            summary_tree = ttk.Treeview(summary_wrap, columns=columns, show="headings", selectmode="browse", style="OfficeTime.Treeview")
            for col, width, anchor, stretch in (
                ("date", 95, "center", False),
                ("user", 110, "center", False),
                ("sessions", 75, "center", False),
                ("total", 95, "e", False),
                ("first_login", 160, "center", False),
                ("last_logout", 160, "center", False),
            ):
                summary_tree.heading(col, text=col.replace("_", " ").title())
                summary_tree.column(col, width=width, minwidth=60, anchor=anchor, stretch=stretch)

            summary_tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
            summary_vscroll = ttk.Scrollbar(summary_wrap, orient="vertical", command=summary_tree.yview)
            summary_vscroll.pack(side="right", fill="y", padx=(0, 8), pady=8)
            summary_hscroll = ttk.Scrollbar(summary_wrap, orient="horizontal", command=summary_tree.xview)
            summary_hscroll.pack(side="bottom", fill="x", padx=8, pady=(0, 8))
            summary_tree.configure(yscrollcommand=summary_vscroll.set, xscrollcommand=summary_hscroll.set)

            total_seconds = 0
            total_sessions = 0
            rows = self.get_office_daily_time_summary(limit=365)
            for idx, row in enumerate(rows):
                work_date, user_name, sessions, duration_seconds, first_login, last_logout = row
                sessions = int(sessions or 0)
                duration_seconds = int(duration_seconds or 0)
                total_sessions += sessions
                total_seconds += duration_seconds
                hours, minutes, seconds = self.format_elapsed_hms(duration_seconds)
                row_tag = f"office_{idx % 2}"
                summary_tree.insert(
                    "",
                    "end",
                    values=(
                        str(work_date or ""),
                        str(user_name or ""),
                        str(sessions),
                        f"{hours}h {minutes:02d}m {seconds:02d}s",
                        str(first_login or ""),
                        str(last_logout or ""),
                    ),
                    tags=(row_tag,),
                )

            summary_tree.tag_configure("office_0", background="#eef7ee")
            summary_tree.tag_configure("office_1", background="#ffffff")

            total_hours, total_minutes, total_seconds_rem = self.format_elapsed_hms(total_seconds)
            tk.Label(
                main_frame,
                text=f"{total_sessions} sessions | Total office time: {total_hours}h {total_minutes:02d}m {total_seconds_rem:02d}s",
                bg="#0e1726",
                fg="black",
                font=("Helvetica", 10, "bold"),
            ).pack(anchor="w", padx=18, pady=(0, 10))

        except Exception as e:
            self.log_error(f"show_office_time_ledger_screen: {e}")
            messagebox.showerror("Office Time Ledger", f"Unable to open office time ledger: {e}")

    def ensure_billable_time_tables(self):
        """Create billable timer target and entry tables."""
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS billable_targets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    target_type TEXT NOT NULL,
                    target_code TEXT NULL,
                    target_name TEXT NOT NULL,
                    client_name TEXT NULL,
                    status TEXT NOT NULL DEFAULT 'Active',
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS billable_time_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    ws_id TEXT NULL,
                    target_id INT NULL,
                    target_type TEXT NOT NULL,
                    target_ref TEXT NULL,
                    target_name TEXT NOT NULL,
                    client_name TEXT NULL,
                    case_name TEXT NULL,
                    project_name TEXT NULL,
                    start_at TEXT NOT NULL,
                    end_at TEXT NOT NULL,
                    elapsed_seconds INT NOT NULL,
                    hourly_rate REAL NOT NULL DEFAULT 0.00,
                    billable_amount REAL NOT NULL DEFAULT 0.00,
                    notes TEXT NULL,
                    entry_status TEXT NOT NULL DEFAULT 'Saved',
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
                        REFERENCES billable_targets(id) ON DELETE SET NULL
                )
                """
            )
            conn.commit()
            cursor.close()
            conn.close()
            return True
        except Exception as e:
            self.log_error(f"ensure_billable_time_tables: {e}")
            return False

    def ensure_daily_planning_tables(self):
        conn = None
        cursor = None
        try:
            if getattr(self, "_daily_planning_schema_ready", False):
                return True
            # Daily planning depends on baseline schema tables such as peo and qualifiers.
            if not self.ensure_sqlite_record_maintenance_schema():
                return False
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS planning_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    item_type TEXT NOT NULL DEFAULT 'Action',
                    title TEXT NOT NULL,
                    due_at TEXT NOT NULL,
                    end_at TEXT NULL,
                    status TEXT NOT NULL DEFAULT 'Open',
                    priority TEXT NOT NULL DEFAULT 'Normal',
                    availability_mode TEXT NOT NULL DEFAULT 'normal',
                    override_reason TEXT NULL,
                    notes TEXT NULL,
                    recurrence_type TEXT NOT NULL DEFAULT 'None',
                    recurrence_parent_id INTEGER NULL,
                    reminder_minutes INTEGER NOT NULL DEFAULT 15,
                    created_by TEXT NULL,
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                    completed_at TEXT NULL
                )
                """
            )
            cursor.execute("PRAGMA table_info(planning_items)")
            planning_cols = {str(row[1]).lower() for row in cursor.fetchall()}
            if "recurrence_type" not in planning_cols:
                cursor.execute("ALTER TABLE planning_items ADD COLUMN recurrence_type TEXT NOT NULL DEFAULT 'None'")
            if "recurrence_parent_id" not in planning_cols:
                cursor.execute("ALTER TABLE planning_items ADD COLUMN recurrence_parent_id INTEGER NULL")
            if "reminder_minutes" not in planning_cols:
                cursor.execute("ALTER TABLE planning_items ADD COLUMN reminder_minutes INTEGER NOT NULL DEFAULT 15")
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS planning_item_people (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    planning_item_id INTEGER NOT NULL REFERENCES planning_items(id) ON DELETE CASCADE,
                    peo_id INTEGER NOT NULL REFERENCES peo(peo_id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                    UNIQUE(planning_item_id, peo_id)
                )
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_planning_item_people_item
                ON planning_item_people(planning_item_id)
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_planning_item_people_peo
                ON planning_item_people(peo_id)
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_planning_items_recurrence_parent
                ON planning_items(recurrence_parent_id)
                """
            )
            cursor.execute("UPDATE planning_items SET recurrence_type = 'None' WHERE recurrence_type IS NULL OR TRIM(recurrence_type) = ''")
            cursor.execute("UPDATE planning_items SET reminder_minutes = 15 WHERE reminder_minutes IS NULL")
            cursor.executemany(
                """
                INSERT OR IGNORE INTO qualifiers (parent_table, qualifier_kind, qualifier_text)
                VALUES ('planning_items', 'Type', ?)
                """,
                [('Appointment',), ('Meeting',), ('Task',)]
            )
            conn.commit()
            self._daily_planning_schema_ready = True
            cursor.close()
            conn.close()
            return True
        except Exception as e:
            self.log_error(f"ensure_daily_planning_tables: {e}")
            return False
        finally:
            try:
                if cursor is not None:
                    cursor.close()
            except Exception:
                pass
            try:
                if conn is not None:
                    conn.close()
            except Exception:
                pass

    def ensure_recurring_planning_rollforward(self):
        try:
            if not self.ensure_daily_planning_tables():
                return
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, item_type, title, due_at, end_at, status, priority,
                       availability_mode, override_reason, notes, created_by,
                       COALESCE(recurrence_type, 'None'), COALESCE(recurrence_parent_id, id),
                       COALESCE(reminder_minutes, 15)
                FROM planning_items
                WHERE COALESCE(recurrence_type, 'None') <> 'None'
                ORDER BY COALESCE(recurrence_parent_id, id) ASC, due_at ASC, id ASC
                """
            )
            rows = cursor.fetchall()
            if not rows:
                cursor.close()
                conn.close()
                return

            latest_by_series = {}
            for row in rows:
                latest_by_series[int(row[12])] = row

            now = datetime.now()
            created_any = False
            for row in latest_by_series.values():
                item_id = int(row[0])
                series_id = int(row[12])
                due_dt = self._parse_dt(row[3])
                end_dt = self._parse_dt(row[4]) or due_dt
                recurrence_type = str(row[11] or "None").strip()
                if due_dt is None or recurrence_type == "None":
                    continue
                next_due = due_dt
                next_end = end_dt
                while next_due is not None and next_due <= now:
                    next_due, next_end = self.get_next_recurrence_window(next_due, next_end, recurrence_type)
                if next_due is None:
                    continue
                cursor.execute(
                    "SELECT 1 FROM planning_items WHERE COALESCE(recurrence_parent_id, id) = ? AND due_at = ? LIMIT 1",
                    (series_id, next_due.strftime('%Y-%m-%d %H:%M')),
                )
                if cursor.fetchone():
                    continue
                cursor.execute(
                    """
                    INSERT INTO planning_items
                    (item_type, title, due_at, end_at, status, priority, availability_mode,
                     override_reason, notes, recurrence_type, recurrence_parent_id,
                     reminder_minutes, created_by)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        row[1],
                        row[2],
                        next_due.strftime('%Y-%m-%d %H:%M'),
                        (next_end or next_due).strftime('%Y-%m-%d %H:%M'),
                        "Open",
                        row[6],
                        row[7],
                        row[8],
                        row[9],
                        recurrence_type,
                        series_id,
                        int(row[13] or 15),
                        row[10],
                    ),
                )
                new_item_id = int(cursor.lastrowid or 0)
                if new_item_id <= 0:
                    continue
                cursor.execute(
                    "SELECT peo_id FROM planning_item_people WHERE planning_item_id = ? ORDER BY peo_id ASC",
                    (item_id,),
                )
                people_rows = [(new_item_id, int(person_row[0])) for person_row in cursor.fetchall()]
                if people_rows:
                    cursor.executemany(
                        "INSERT OR IGNORE INTO planning_item_people (planning_item_id, peo_id) VALUES (?, ?)",
                        people_rows,
                    )
                created_any = True

            if created_any:
                conn.commit()
            cursor.close()
            conn.close()
        except Exception as e:
            self.log_error(f"ensure_recurring_planning_rollforward: {e}")

    def get_planning_alert_summary(self):
        try:
            if not self.ensure_daily_planning_tables():
                return ""
            owner = self.session_user or "SYSTEM"
            now = datetime.now()
            window_end = now + timedelta(days=1)
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, title, due_at, COALESCE(reminder_minutes, 15)
                FROM planning_items
                WHERE COALESCE(created_by, 'SYSTEM') = ?
                  AND COALESCE(status, 'Open') NOT IN ('Completed', 'Done', 'Closed', 'Cancelled')
                  AND due_at <= ?
                ORDER BY due_at ASC, id ASC
                """,
                (owner, window_end.strftime('%Y-%m-%d %H:%M')),
            )
            rows = cursor.fetchall()
            cursor.close()
            conn.close()

            overdue = []
            due_soon = []
            for row in rows:
                due_dt = self._parse_dt(row[2])
                if due_dt is None:
                    continue
                reminder_minutes = max(0, int(row[3] or 0))
                title = str(row[1] or "(untitled)").strip()
                if due_dt < now:
                    overdue.append((title, due_dt))
                elif reminder_minutes > 0 and due_dt <= now + timedelta(minutes=reminder_minutes):
                    due_soon.append((title, due_dt))

            parts = []
            if overdue:
                parts.append(f"{len(overdue)} overdue")
            if due_soon:
                first_title, first_due = due_soon[0]
                parts.append(f"due soon: {first_title} at {first_due.strftime('%H:%M')}")
            if not parts:
                return "Alerts: clear"
            return f"Alerts: {' | '.join(parts)}"
        except Exception as e:
            self.log_error(f"get_planning_alert_summary: {e}")
            return "Alerts: unavailable"

    def refresh_planner_alerts(self):
        if self.planner_alert_var is None:
            return
        self.ensure_recurring_planning_rollforward()
        self.planner_alert_var.set(self.get_planning_alert_summary())
        self.stop_planner_alerts()
        try:
            tick_ms = ZERO_PLANNER_ALERT_TICK_MS if self.is_performance_mode() else 60000
            self.planner_alert_after_id = self.root.after(tick_ms, self.refresh_planner_alerts)
        except Exception:
            self.planner_alert_after_id = None

    def get_planning_items(self, filter_key="today"):
        try:
            self.ensure_daily_planning_tables()
            self.ensure_recurring_planning_rollforward()
            owner = self.session_user or "SYSTEM"
            conn = self._db()
            cursor = conn.cursor()
            if filter_key == "today":
                selected_date = datetime.now().strftime('%Y-%m-%d')
                cursor.execute(
                    """
                    SELECT id, item_type, title, due_at, COALESCE(end_at, due_at) AS end_at, status, priority
                    FROM planning_items
                    WHERE date(due_at) = ?
                      AND COALESCE(created_by, 'SYSTEM') = ?
                    ORDER BY due_at ASC, id ASC
                    """,
                    (selected_date, owner)
                )
            else:
                cursor.execute(
                    """
                    SELECT id, item_type, title, due_at, COALESCE(end_at, due_at) AS end_at, status, priority
                    FROM planning_items
                    WHERE COALESCE(created_by, 'SYSTEM') = ?
                    ORDER BY due_at ASC, id ASC
                    """,
                    (owner,)
                )
            rows = cursor.fetchall()
            cursor.close()
            conn.close()
            return rows
        except Exception as e:
            self.log_error(f"get_planning_items: {e}")
            return []

    def detect_planning_conflicts(self, start_at, end_at, exclude_id=None):
        _ = (start_at, end_at, exclude_id)
        return []

    def build_day_timeline_rows(self, selected_date, day_start="08:00", day_end="18:00"):
        _ = (selected_date, day_start, day_end)
        return []

    def open_calendar_popup(self, target_var, include_time=False, default_time="09:00", title="Select Date", on_commit=None):
        popup = tk.Toplevel(self.root)
        popup.title(title)
        popup.transient(self.root)
        popup.grab_set()
        popup.configure(bg="#0e1726")
        popup.resizable(False, False)

        current_value = str(target_var.get() or "").strip() if target_var is not None else ""
        selected_dt = None
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                selected_dt = datetime.strptime(current_value, fmt)
                break
            except Exception:
                pass
        now = selected_dt or datetime.now()

        state = {
            "year": now.year,
            "month": now.month,
            "selected_day": now.day,
        }
        hour_seed, minute_seed = default_time, "00"
        if include_time:
            if selected_dt is not None:
                hour_seed = f"{selected_dt.hour:02d}"
                minute_seed = f"{selected_dt.minute:02d}"
            else:
                parts = str(default_time or "09:00").split(":", 1)
                hour_seed = parts[0].zfill(2)
                minute_seed = (parts[1] if len(parts) > 1 else "00").zfill(2)

        shell = tk.Frame(popup, bg="#0e1726", padx=12, pady=12)
        shell.pack(fill="both", expand=True)

        header = tk.Frame(shell, bg="#0e1726")
        header.pack(fill="x")
        month_label = tk.Label(header, bg="#0e1726", fg="#d9f1ff", font=("Helvetica", 12, "bold"))

        weekdays = tk.Frame(shell, bg="#0e1726")
        weekdays.pack(fill="x", pady=(10, 4))
        for idx, name in enumerate(["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]):
            tk.Label(weekdays, text=name, bg="#0e1726", fg="#88b8de", width=4, font=("Helvetica", 9, "bold")).grid(row=0, column=idx, padx=1, pady=1)

        days_frame = tk.Frame(shell, bg="#0e1726")
        days_frame.pack(fill="both", expand=True)

        time_frame = tk.Frame(shell, bg="#0e1726")
        hour_var = tk.StringVar(value=hour_seed)
        minute_var = tk.StringVar(value=minute_seed)

        def shift_month(delta):
            month = state["month"] + delta
            year = state["year"]
            if month < 1:
                month = 12
                year -= 1
            elif month > 12:
                month = 1
                year += 1
            state["month"] = month
            state["year"] = year
            max_day = calendar.monthrange(year, month)[1]
            if state["selected_day"] > max_day:
                state["selected_day"] = max_day
            render_days()

        tk.Button(header, text="<", command=lambda: shift_month(-1), bg="#1f5f8b", fg="white", relief="flat", width=3).pack(side="left")
        month_label.pack(side="left", expand=True)
        tk.Button(header, text=">", command=lambda: shift_month(1), bg="#1f5f8b", fg="white", relief="flat", width=3).pack(side="right")

        if include_time:
            time_frame.pack(fill="x", pady=(10, 0))
            tk.Label(time_frame, text="Time (24h):", bg="#0e1726", fg="#9bd1ff", font=("Helvetica", 10)).pack(side="left")
            tk.Spinbox(time_frame, from_=0, to=23, wrap=True, textvariable=hour_var, format="%02.0f", width=4).pack(side="left", padx=(8, 4))
            tk.Label(time_frame, text=":", bg="#0e1726", fg="#9bd1ff", font=("Helvetica", 10, "bold")).pack(side="left")
            tk.Spinbox(time_frame, from_=0, to=59, wrap=True, increment=5, textvariable=minute_var, format="%02.0f", width=4).pack(side="left", padx=(4, 0))

        footer = tk.Frame(shell, bg="#0e1726")
        footer.pack(fill="x", pady=(12, 0))

        def close_popup():
            if popup.winfo_exists():
                popup.destroy()

        def select_day(day_number):
            state["selected_day"] = day_number
            render_days()

        def render_days():
            month_label.config(text=f"{calendar.month_name[state['month']]} {state['year']}")
            for child in days_frame.winfo_children():
                child.destroy()
            weeks = calendar.monthcalendar(state["year"], state["month"])
            for row_idx, week in enumerate(weeks):
                for col_idx, day_number in enumerate(week):
                    if day_number == 0:
                        tk.Label(days_frame, text="", bg="#0e1726", width=4).grid(row=row_idx, column=col_idx, padx=1, pady=1)
                        continue
                    is_selected = day_number == state["selected_day"]
                    tk.Button(
                        days_frame,
                        text=str(day_number),
                        command=lambda value=day_number: select_day(value),
                        width=4,
                        relief="flat",
                        bg="#f7a63a" if is_selected else "#13223a",
                        fg="#111827" if is_selected else "#d9f1ff",
                        activebackground="#f7a63a",
                        activeforeground="#111827",
                    ).grid(row=row_idx, column=col_idx, padx=1, pady=1)

        def commit_selection():
            selected_date = f"{state['year']:04d}-{state['month']:02d}-{state['selected_day']:02d}"
            if on_commit:
                if include_time:
                    selected_time = f"{int(hour_var.get() or 0):02d}:{int(minute_var.get() or 0):02d}"
                else:
                    selected_time = "00:00"
                on_commit(selected_date, selected_time)
            elif target_var is not None:
                if include_time:
                    selected_time = f"{int(hour_var.get() or 0):02d}:{int(minute_var.get() or 0):02d}"
                    target_var.set(f"{selected_date} {selected_time}")
                else:
                    target_var.set(selected_date)
            close_popup()

        def use_today():
            today_text = datetime.now().strftime("%Y-%m-%d")
            if on_commit:
                if include_time:
                    selected_time = f"{int(hour_var.get() or 0):02d}:{int(minute_var.get() or 0):02d}"
                else:
                    selected_time = "00:00"
                on_commit(today_text, selected_time)
            elif target_var is not None:
                target_var.set(today_text)
            close_popup()

        tk.Button(footer, text="Use Selection", command=commit_selection, bg="#1e8449", fg="white", relief="flat", padx=12, pady=4).pack(side="left")
        if not include_time:
            tk.Button(footer, text="Today", command=use_today, bg="#1f5f8b", fg="white", relief="flat", padx=12, pady=4).pack(side="left", padx=(8, 0))
        tk.Button(footer, text="Cancel", command=close_popup, bg="#7f8c8d", fg="white", relief="flat", padx=12, pady=4).pack(side="right")

        render_days()
        popup.wait_window()

    def open_time_popup(self, target_var, title="Select Time (24 Hour)"):
        """Standalone 24-hour time picker popup — sets HH:MM into target_var."""
        popup = tk.Toplevel(self.root)
        popup.title(title)
        popup.transient(self.root)
        popup.grab_set()
        popup.configure(bg="#0e1726")
        popup.resizable(False, False)

        current = str(target_var.get() or "").strip()
        parts = current.split(":", 1)
        try:
            h_seed = int(parts[0]) if parts[0].isdigit() else 9
            m_seed = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
        except Exception:
            h_seed, m_seed = 9, 0

        shell = tk.Frame(popup, bg="#0e1726", padx=20, pady=18)
        shell.pack(fill="both", expand=True)

        tk.Label(shell, text=title, bg="#0e1726", fg="#d9f1ff",
                 font=("Helvetica", 11, "bold")).pack(pady=(0, 12))

        row = tk.Frame(shell, bg="#0e1726")
        row.pack()
        hour_var = tk.StringVar(value=f"{h_seed:02d}")
        min_var = tk.StringVar(value=f"{m_seed:02d}")

        tk.Label(row, text="Hour", bg="#0e1726", fg="#9bd1ff",
                 font=("Helvetica", 9)).grid(row=0, column=0, padx=(0, 4))
        tk.Label(row, text="", bg="#0e1726").grid(row=0, column=1)
        tk.Label(row, text="Min", bg="#0e1726", fg="#9bd1ff",
                 font=("Helvetica", 9)).grid(row=0, column=2, padx=(4, 0))

        h_spin = tk.Spinbox(row, from_=0, to=23, wrap=True, textvariable=hour_var,
                            format="%02.0f", width=5,
                            bg="white", fg="black", buttonbackground="#1f5f8b")
        h_spin.grid(row=1, column=0, padx=(0, 4))
        tk.Label(row, text=":", bg="#0e1726", fg="#dbeafe",
                 font=("Helvetica", 14, "bold")).grid(row=1, column=1)
        m_spin = tk.Spinbox(row, from_=0, to=59, wrap=True, increment=5,
                            textvariable=min_var, format="%02.0f", width=5,
                            bg="white", fg="black", buttonbackground="#1f5f8b")
        m_spin.grid(row=1, column=2, padx=(4, 0))

        def commit():
            try:
                h = int(hour_var.get() or 0) % 24
                m = int(min_var.get() or 0) % 60
            except Exception:
                h, m = 0, 0
            target_var.set(f"{h:02d}:{m:02d}")
            popup.destroy()

        footer = tk.Frame(shell, bg="#0e1726")
        footer.pack(fill="x", pady=(16, 0))
        tk.Button(footer, text="Set Time", command=commit,
                  bg="#1e8449", fg="white", relief="flat",
                  padx=14, pady=5).pack(side="left")
        tk.Button(footer, text="Cancel", command=popup.destroy,
                  bg="#7f8c8d", fg="white", relief="flat",
                  padx=14, pady=5).pack(side="right")

        h_spin.focus_set()
        popup.wait_window()

    def get_day_capacity_metrics(self, selected_date, day_start="08:00", day_end="18:00"):
        _ = (selected_date, day_start, day_end)
        return {}

    def get_daily_command_metrics(self):
        return {}

    def build_daily_suggestions(self, metrics, capacity=None):
        _ = (metrics, capacity)
        return []

    def get_scheduler_people_options(self):
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT peo_id, TRIM(COALESCE(name, '')) AS display_name
                FROM peo
                WHERE TRIM(COALESCE(name, '')) <> ''
                ORDER BY display_name COLLATE NOCASE ASC, peo_id ASC
                """
            )
            rows = cursor.fetchall()
            cursor.close()
            conn.close()
            return [(int(row[0]), str(row[1])) for row in rows]
        except Exception as e:
            self.log_error(f"get_scheduler_people_options: {e}")
            return []

    def search_people_for_call(
        self,
        search_text="",
        limit=40,
        include_all_when_blank=False,
        lookback_days=RECENT_CONTACT_LOOKBACK_DAYS,
        peo_type_filter="",
        peo_category_filter="",
    ):
        """Return caller rows as (peo_id, name, phone, email, last_contact_at)."""
        conn = None
        cursor = None
        try:
            self.ensure_notes_ledger_schema()
            conn = self._db()
            cursor = conn.cursor()
            owner = self.get_active_owner_user()
            normalized = str(search_text or "").strip()
            type_filter = str(peo_type_filter or "").strip()
            category_filter = str(peo_category_filter or "").strip()

            # Compute last-contact-at from contact-linked ledger entries.
            base_select = """
                SELECT p.peo_id,
                       TRIM(COALESCE(p.name, '')) AS display_name,
                       TRIM(COALESCE(p.phone, '')) AS phone,
                       TRIM(COALESCE(p.email, '')) AS email,
                      COALESCE(cl.last_contact_at, '') AS last_contact_at
                FROM peo p
                LEFT JOIN qualifiers qt ON qt.qualifier_id = p.peo_type_id
                LEFT JOIN qualifiers qc ON qc.qualifier_id = p.peo_cat_id
                LEFT JOIN (
                    SELECT CAST(SUBSTR(note_body, INSTR(note_body, 'Contact ID: ') + 12) AS INTEGER) AS peo_id,
                           MAX(datetime(COALESCE(updated_at, created_at))) AS last_contact_at
                    FROM notes_ledger
                    WHERE note_body LIKE '%Contact ID: %'
                    GROUP BY CAST(SUBSTR(note_body, INSTR(note_body, 'Contact ID: ') + 12) AS INTEGER)
                ) cl ON cl.peo_id = p.peo_id
                WHERE COALESCE(p.owner_user_id, '') = ?
                  AND TRIM(COALESCE(p.name, '')) <> ''
            """

            where_filters = []
            params = [owner]
            if type_filter:
                where_filters.append("TRIM(COALESCE(qt.qualifier_text, '')) = ?")
                params.append(type_filter)
            if category_filter:
                where_filters.append("TRIM(COALESCE(qc.qualifier_text, '')) = ?")
                params.append(category_filter)

            if normalized:
                like_value = f"%{normalized}%"
                where_filters.append(
                    "(TRIM(COALESCE(p.name, '')) LIKE ? COLLATE NOCASE OR "
                    "TRIM(COALESCE(p.phone, '')) LIKE ? COLLATE NOCASE OR "
                    "TRIM(COALESCE(p.email, '')) LIKE ? COLLATE NOCASE)"
                )
                params.extend([like_value, like_value, like_value])
            elif not include_all_when_blank:
                days = int(lookback_days or RECENT_CONTACT_LOOKBACK_DAYS)
                where_filters.append("datetime(COALESCE(cl.last_contact_at, '')) >= datetime('now', ?)")
                params.append(f"-{days} days")

            sql = base_select
            if where_filters:
                sql += " AND " + " AND ".join(where_filters)
            sql += (
                " ORDER BY datetime(COALESCE(cl.last_contact_at, '1970-01-01 00:00:00')) DESC,"
                " display_name COLLATE NOCASE ASC, p.peo_id ASC LIMIT ?"
            )
            params.append(int(limit))
            cursor.execute("".join(sql), tuple(params))

            rows = [
                (
                    int(row[0]),
                    str(row[1]).strip(),
                    str(row[2]).strip(),
                    str(row[3]).strip(),
                    str(row[4] or "").strip(),
                )
                for row in cursor.fetchall()
            ]

            if not normalized and not include_all_when_blank and not rows:
                # If no recent-contact activity exists yet, fall back to all contacts.
                fallback_sql = base_select
                fallback_filters = []
                fallback_params = [owner]
                if type_filter:
                    fallback_filters.append("TRIM(COALESCE(qt.qualifier_text, '')) = ?")
                    fallback_params.append(type_filter)
                if category_filter:
                    fallback_filters.append("TRIM(COALESCE(qc.qualifier_text, '')) = ?")
                    fallback_params.append(category_filter)
                if fallback_filters:
                    fallback_sql += " AND " + " AND ".join(fallback_filters)
                fallback_sql += (
                    " ORDER BY datetime(COALESCE(cl.last_contact_at, '1970-01-01 00:00:00')) DESC,"
                    " display_name COLLATE NOCASE ASC, p.peo_id ASC LIMIT ?"
                )
                fallback_params.append(int(limit))
                cursor.execute("".join(fallback_sql), tuple(fallback_params))
                rows = [
                    (
                        int(row[0]),
                        str(row[1]).strip(),
                        str(row[2]).strip(),
                        str(row[3]).strip(),
                        str(row[4] or "").strip(),
                    )
                    for row in cursor.fetchall()
                ]
            return rows
        except Exception as e:
            self.log_error(f"search_people_for_call: {e}")
            return []
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def get_call_popup_lookback_days(self):
        raw = str(getattr(self, "call_popup_lookback_var", tk.StringVar(value=str(RECENT_CONTACT_LOOKBACK_DAYS))).get() or "").strip()
        if not raw or raw.lower() == "all":
            return None
        try:
            val = int(raw)
            if val <= 0:
                return None
            return val
        except Exception:
            return RECENT_CONTACT_LOOKBACK_DAYS

    def get_call_popup_type_filter(self):
        raw = str(getattr(self, "call_popup_type_var", tk.StringVar(value="All")).get() or "").strip()
        return "" if not raw or raw.lower() == "all" else raw

    def get_call_popup_category_filter(self):
        raw = str(getattr(self, "call_popup_category_var", tk.StringVar(value="All")).get() or "").strip()
        return "" if not raw or raw.lower() == "all" else raw

    def get_call_popup_peo_filter_options(self):
        """Return (type_options, category_options) for peo qualifier filters."""
        type_values = []
        category_values = []
        conn = None
        cursor = None
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT qualifier_kind, qualifier_text
                FROM qualifiers
                WHERE parent_table = 'peo' AND qualifier_kind IN ('Type', 'Category')
                ORDER BY qualifier_kind ASC, qualifier_text COLLATE NOCASE ASC
                """
            )
            for kind, text in cursor.fetchall():
                label = str(text or "").strip()
                if not label:
                    continue
                if str(kind or "").strip() == "Type":
                    type_values.append(label)
                elif str(kind or "").strip() == "Category":
                    category_values.append(label)
        except Exception as e:
            self.log_error(f"get_call_popup_peo_filter_options: {e}")
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

        return (["All"] + sorted(set(type_values), key=lambda s: s.casefold()), ["All"] + sorted(set(category_values), key=lambda s: s.casefold()))

    def _close_incoming_call_popup(self):
        popup = getattr(self, "call_popup_window", None)
        if hasattr(self, "call_popup_search_var") and self.call_popup_search_trace_id:
            try:
                self.call_popup_search_var.trace_remove("write", self.call_popup_search_trace_id)
            except Exception:
                pass
        self.call_popup_search_trace_id = None
        if hasattr(self, "call_popup_history_search_var") and getattr(self, "call_popup_history_trace_id", None):
            try:
                self.call_popup_history_search_var.trace_remove("write", self.call_popup_history_trace_id)
            except Exception:
                pass
        self.call_popup_history_trace_id = None
        self.call_popup_window = None
        self.call_popup_search_results = []
        self.call_popup_history_results = []
        self.call_popup_selected_person = None
        self.call_popup_selected_people = []
        self.call_popup_selected_history_note_id = 0
        # Zone 3: removed call_popup_zone3_draft_text
        self.call_popup_history_view_mode = False
        self.call_popup_mode = "select"
        if popup is not None:
            try:
                popup.destroy()
            except Exception:
                pass

    def return_to_task_from_call_popup(self):
        self._close_incoming_call_popup()
        self.return_to_task_selection_screen()

    def search_contact_history_notes(self, search_text="", limit=60):
        """Search shared notes_ledger by caller contact text (name/phone/email)."""
        try:
            if not self.ensure_notes_ledger_schema():
                return []
            normalized = str(search_text or "").strip()
            if not normalized:
                return []
            like_value = f"%{normalized}%"
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id,
                       note_title,
                      COALESCE(updated_at, created_at, ''),
                       SUBSTR(REPLACE(REPLACE(COALESCE(note_body, ''), CHAR(13), ' '), CHAR(10), ' '), 1, 140)
                FROM notes_ledger
                WHERE (
                        note_title LIKE ? COLLATE NOCASE
                     OR note_body LIKE ? COLLATE NOCASE
                )
                ORDER BY datetime(COALESCE(updated_at, created_at)) DESC, id DESC
                LIMIT ?
                """,
                (like_value, like_value, int(limit)),
            )
            rows = cursor.fetchall()
            cursor.close()
            conn.close()
            return [
                (int(row[0]), str(row[1] or "").strip(), str(row[2] or "").strip(), str(row[3] or "").strip())
                for row in rows
            ]
        except Exception as e:
            self.log_error(f"search_contact_history_notes: {e}")
            return []

    def get_recent_call_ledger_notes(self, limit=60):
        """Return recent call-ledger notes regardless of contact link."""
        try:
            if not self.ensure_notes_ledger_schema():
                return []
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id,
                       note_title,
                      COALESCE(updated_at, created_at, ''),
                       SUBSTR(REPLACE(REPLACE(COALESCE(note_body, ''), CHAR(13), ' '), CHAR(10), ' '), 1, 140)
                FROM notes_ledger
                  ORDER BY datetime(COALESCE(updated_at, created_at)) DESC, id DESC
                LIMIT ?
                """,
                (int(limit),),
            )
            rows = cursor.fetchall()
            cursor.close()
            conn.close()
            return [
                (int(row[0]), str(row[1] or "").strip(), str(row[2] or "").strip(), str(row[3] or "").strip())
                for row in rows
            ]
        except Exception as e:
            self.log_error(f"get_recent_call_ledger_notes: {e}")
            return []

    def search_contact_history_notes_for_peo(self, peo_id, search_text="", limit=60):
        """Search shared notes_ledger for a specific contact using embedded Contact ID marker."""
        try:
            if not self.ensure_notes_ledger_schema():
                return []
            contact_id = int(peo_id or 0)
            if contact_id <= 0:
                return []
            normalized = str(search_text or "").strip()

            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                                SELECT COALESCE(name, ''), COALESCE(phone, ''), COALESCE(email, '')
                FROM peo
                WHERE peo_id = ?
                  AND COALESCE(owner_user_id, '') = ?
                LIMIT 1
                """,
                (contact_id, self.get_active_owner_user()),
            )
            peo_row = cursor.fetchone()
            if not peo_row:
                # Fallback: try without owner filter for contacts created under a different session
                cursor.execute(
                    "SELECT COALESCE(name, ''), COALESCE(phone, ''), COALESCE(email, '') FROM peo WHERE peo_id = ? LIMIT 1",
                    (contact_id,),
                )
                peo_row = cursor.fetchone()
            if not peo_row:
                cursor.close()
                conn.close()
                return []

            peo_name = str(peo_row[0] or "").strip()
            peo_phone = str(peo_row[1] or "").strip()
            peo_email = str(peo_row[2] or "").strip()

            # Collect duplicate contact IDs (same name/phone/email) so older notes saved under
            # sibling contact rows still appear in history for the selected person.
            related_contact_ids = [contact_id]
            duplicate_where = []
            duplicate_params = []
            if peo_name:
                duplicate_where.append("LOWER(COALESCE(name, '')) = LOWER(?)")
                duplicate_params.append(peo_name)
            if peo_phone:
                duplicate_where.append("COALESCE(phone, '') = ?")
                duplicate_params.append(peo_phone)
            if peo_email:
                duplicate_where.append("LOWER(COALESCE(email, '')) = LOWER(?)")
                duplicate_params.append(peo_email)
            if duplicate_where:
                cursor.execute(
                    f"SELECT peo_id FROM peo WHERE {' OR '.join(duplicate_where)} LIMIT 120",
                    tuple(duplicate_params),
                )
                for row in cursor.fetchall():
                    try:
                        cid = int(row[0] or 0)
                    except Exception:
                        cid = 0
                    if cid > 0 and cid not in related_contact_ids:
                        related_contact_ids.append(cid)

            terms = []
            if normalized:
                terms.append(normalized)
            for term in (peo_name, peo_phone, peo_email):
                if term and term not in terms:
                    terms.append(term)

            where_parts = []
            params = []
            for cid in related_contact_ids:
                where_parts.append("note_body LIKE ? COLLATE NOCASE")
                params.append(f"%Contact ID: {cid}%")
            for term in terms:
                like_value = f"%{term}%"
                where_parts.append("(note_title LIKE ? COLLATE NOCASE OR note_body LIKE ? COLLATE NOCASE)")
                params.extend([like_value, like_value])

            if not where_parts:
                cursor.close()
                conn.close()
                return []

            cursor.execute(
                f"""
                SELECT DISTINCT id,
                       note_title,
                       COALESCE(updated_at, created_at, ''),
                       SUBSTR(REPLACE(REPLACE(COALESCE(note_body, ''), CHAR(13), ' '), CHAR(10), ' '), 1, 140)
                FROM notes_ledger
                WHERE (
                    {' OR '.join(where_parts)}
                )
                ORDER BY datetime(COALESCE(updated_at, created_at)) DESC, id DESC
                LIMIT ?
                """,
                tuple(params + [int(limit)]),
            )
            rows = cursor.fetchall()
            cursor.close()
            conn.close()
            return [
                (int(row[0]), str(row[1] or "").strip(), str(row[2] or "").strip(), str(row[3] or "").strip())
                for row in rows
            ]
        except Exception as e:
            self.log_error(f"search_contact_history_notes_for_peo: {e}")
            return []

    def _update_incoming_call_history_results(self, *_):
        popup = getattr(self, "call_popup_window", None)
        results_list = getattr(self, "call_popup_history_results_listbox", None)
        if popup is None or results_list is None or not popup.winfo_exists():
            return

        query = self.call_popup_history_search_var.get().strip() if hasattr(self, "call_popup_history_search_var") else ""
        rows = []
        selected = getattr(self, "call_popup_selected_person", None)
        if selected:
            try:
                peo_id = int(selected[0] or 0)
            except Exception:
                peo_id = 0
            if peo_id > 0:
                # 1) Narrow search for this contact id + query.
                rows = self.search_contact_history_notes_for_peo(peo_id, query)
                # 2) If query is too narrow, try all notes for this contact id.
                if not rows:
                    rows = self.search_contact_history_notes_for_peo(peo_id, "")
                # 3) Backward-compatibility fallback for older notes without Contact ID marker.
                if not rows:
                    fallback_terms = [
                        str(selected[1] or "").strip(),  # name
                        str(selected[3] or "").strip(),  # email
                        str(selected[2] or "").strip(),  # phone
                    ]
                    seen = set()
                    for term in fallback_terms:
                        term_lc = term.lower()
                        if not term or term_lc in seen:
                            continue
                        seen.add(term_lc)
                        rows = self.search_contact_history_notes(term)
                        if rows:
                            break
                # 4) Last-resort fallback: show recent call ledger entries so the operator can
                # still select/update/save while link metadata is being established.
                if not rows:
                    rows = self.get_recent_call_ledger_notes(limit=60)
        if not rows:
            rows = self.search_contact_history_notes(query)
        self.call_popup_history_results = rows
        if hasattr(self, "call_popup_selected_label_var") and selected:
            try:
                peo_id = int(selected[0] or 0)
            except Exception:
                peo_id = 0
            selected_name = str(selected[1] or "").strip() or "(unnamed)"
            self.call_popup_selected_label_var.set(
                f"Selected contact: {selected_name} (#{peo_id}) | History: {len(rows)} matches"
            )

        results_list.delete(0, tk.END)
        for _note_id, note_title, created_at, preview in rows:
            stamp = created_at or "(no date)"
            label = f"{stamp} | {note_title}"
            if preview:
                label = f"{label} | {preview}"
            results_list.insert(tk.END, label[:260])

        preview_widget = getattr(self, "call_popup_history_preview_text", None)
        if preview_widget is not None:
            try:
                draft_note_text = ""
                draft_widget = getattr(self, "call_popup_notes_text", None)
                if draft_widget is not None:
                    try:
                        draft_note_text = str(draft_widget.get("1.0", "end-1c") or "").strip()
                    except Exception:
                        draft_note_text = ""
                preview_widget.configure(state="normal")
                preview_widget.delete("1.0", tk.END)
                if not query and not selected:
                    preview_widget.insert(tk.END, "Type a contact name, phone, or email to search the shared contact ledger.")
                elif not rows:
                    if selected and draft_note_text:
                        preview_widget.insert(
                            tk.END,
                            "No saved contact-history notes found yet.\n\n"
                            "Draft notes are present in Call Notes. Press SAVE NOTE (or SAVE + FOLLOW-UP) to add them to contact history."
                        )
                    else:
                        preview_widget.insert(tk.END, "No matching contact-history notes found yet. Save the first note for this contact to build history.")
                else:
                    preview_widget.insert(tk.END, "Select a history row to preview full note text.")
                preview_widget.configure(state="disabled")
            except Exception:
                pass

    def _select_incoming_call_history_note(self, _event=None):
        results_list = getattr(self, "call_popup_history_results_listbox", None)
        preview_widget = getattr(self, "call_popup_history_preview_text", None)
        if results_list is None or preview_widget is None:
            return
        selection = results_list.curselection()
        if not selection:
            return
        idx = int(selection[0])
        if idx < 0 or idx >= len(getattr(self, "call_popup_history_results", [])):
            return

        note_id, note_title, created_at, _preview = self.call_popup_history_results[idx]
        self.call_popup_selected_history_note_id = int(note_id or 0)
        if not bool(getattr(self, "call_popup_history_view_mode", False)):
            draft_widget = getattr(self, "call_popup_notes_text", None)
            if draft_widget is not None:
                try:
                    # Zone 3: removed call_popup_zone3_draft_text assignment
                    pass
                except Exception:
                    # Zone 3: removed call_popup_zone3_draft_text assignment
                    pass
        self.call_popup_history_view_mode = True
        note_body = ""
        conn = None
        cursor = None
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute("SELECT COALESCE(note_body, '') FROM notes_ledger WHERE id = ?", (note_id,))
            note_body = str(self.fetch_scalar(cursor, "") or "")
        except Exception as e:
            self.log_error(f"_select_incoming_call_history_note: {e}")
            note_body = "Unable to load note body."
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

        try:
            preview_widget.configure(state="normal")
            preview_widget.delete("1.0", tk.END)
            preview_widget.insert(tk.END, f"{created_at} | {note_title}\n\n{note_body}")
            preview_widget.configure(state="disabled")
        except Exception:
            pass
        self._set_call_popup_status(
        # Zone 3: removed reference in help text
            color="#f7c873",
        )

    def _call_popup_parent(self):
        popup = getattr(self, "call_popup_window", None)
        try:
            if popup is not None and popup.winfo_exists():
                return popup
        except Exception:
            pass
        return self.root

    def _set_call_popup_status(self, message, color="#86efac"):
        var = getattr(self, "call_popup_status_var", None)
        if var is not None:
            try:
                var.set(str(message or ""))
            except Exception:
                pass
        label = getattr(self, "call_popup_status_label", None)
        if label is not None:
            try:
                label.configure(fg=color)
            except Exception:
                pass

    def _call_popup_warn(self, title, message):
        self._set_call_popup_status(message, color="#f7c873")
        messagebox.showwarning(title, message, parent=self._call_popup_parent())

    def _call_popup_error(self, title, message):
        self._set_call_popup_status(message, color="#f87171")
        messagebox.showerror(title, message, parent=self._call_popup_parent())

    def _call_popup_info(self, title, message):
        self._set_call_popup_status(message, color="#86efac")
        messagebox.showinfo(title, message, parent=self._call_popup_parent())

    # Zone 3: removed _ensure_call_popup_zone3_editable
        notes_widget = getattr(self, "call_popup_notes_text", None)
        if notes_widget is None:
            return
        try:
            notes_widget.configure(state="normal")
        except Exception:
            pass

    def _update_incoming_call_results(self, *_):
        popup = getattr(self, "call_popup_window", None)
        results_list = getattr(self, "call_popup_results_listbox", None)
        if popup is None or results_list is None or not popup.winfo_exists():
            return
        query = self.call_popup_search_var.get().strip() if hasattr(self, "call_popup_search_var") else ""
        show_all = bool(self.call_popup_show_all_var.get()) if hasattr(self, "call_popup_show_all_var") else False
        lookback_days = self.get_call_popup_lookback_days()
        type_filter = self.get_call_popup_type_filter()
        category_filter = self.get_call_popup_category_filter()
        rows = self.search_people_for_call(
            query,
            include_all_when_blank=show_all,
            lookback_days=lookback_days,
            peo_type_filter=type_filter,
            peo_category_filter=category_filter,
        )
        self.call_popup_search_results = rows
        self.call_popup_selected_person = None
        self.call_popup_selected_people = []
        if hasattr(self, "call_popup_selected_label_var"):
            self.call_popup_selected_label_var.set("Selected contact: New contact")
        results_list.delete(0, tk.END)
        for _peo_id, name, phone, email, last_contact_at in rows:
            display_name = name or "(unnamed)"
            display_phone = phone or "No phone"
            display_email = email or "No email"
            display_last_contact = last_contact_at or "No recent contact"
            label = f"{display_name} | {display_phone} | {display_email} | Last: {display_last_contact}"
            results_list.insert(tk.END, label)

    def _select_incoming_call_person(self, _event=None):
        # Zone 3: removed _ensure_call_popup_zone3_editable call
        results_list = getattr(self, "call_popup_results_listbox", None)
        if results_list is None:
            return
        previous_selected = getattr(self, "call_popup_selected_person", None)
        previous_peo_id = 0
        try:
            if previous_selected:
                previous_peo_id = int(previous_selected[0] or 0)
        except Exception:
            previous_peo_id = 0
        selected_indexes = list(results_list.curselection())
        if not selected_indexes:
            return
        selected_rows = []
        for idx in selected_indexes:
            if idx < 0 or idx >= len(self.call_popup_search_results):
                continue
            peo_id, name, phone, email, *_ = self.call_popup_search_results[idx]
            selected_rows.append((peo_id, name, phone, email))
        if not selected_rows:
            return

        self.call_popup_selected_people = selected_rows
        peo_id, name, phone, email = selected_rows[0]
        self.call_popup_selected_person = (peo_id, name, phone, email)
        self.call_popup_selected_history_note_id = 0
        self.call_popup_history_view_mode = False
        if hasattr(self, "call_popup_name_var"):
            if len(selected_rows) == 1:
                self.call_popup_name_var.set(name or "")
            else:
                names = [str(row[1] or "").strip() or f"Contact #{int(row[0] or 0)}" for row in selected_rows]
                joined = ", ".join(names[:3])
                if len(names) > 3:
                    joined = f"{joined} +{len(names) - 3} more"
                self.call_popup_name_var.set(joined)
        if hasattr(self, "call_popup_phone_var"):
            self.call_popup_phone_var.set(phone or "" if len(selected_rows) == 1 else "")
        if hasattr(self, "call_popup_email_var"):
            self.call_popup_email_var.set(email or "" if len(selected_rows) == 1 else "")
        if hasattr(self, "call_popup_selected_label_var"):
            if len(selected_rows) == 1:
                self.call_popup_selected_label_var.set(f"Selected contact: {name or '(unnamed)'} (#{int(peo_id or 0)})")
            else:
                self.call_popup_selected_label_var.set(f"Selected contacts: {len(selected_rows)} (primary #{int(peo_id or 0)})")
        if hasattr(self, "call_popup_history_search_var"):
            # Keep filter blank so contact-linked history can render without hidden narrowing.
            self.call_popup_history_search_var.set("")

        # Zone 3: removed explicit controller state comment
        # clear the current draft and refresh contact-linked history immediately.
        current_peo_id = 0
        try:
            current_peo_id = int(peo_id or 0)
        except Exception:
            current_peo_id = 0
        if current_peo_id != previous_peo_id:
            notes_widget = getattr(self, "call_popup_notes_text", None)
            if notes_widget is not None:
                try:
                    notes_widget.configure(state="normal")
                    notes_widget.delete("1.0", tk.END)
                    notes_widget.focus_set()
                except Exception:
                    pass
        # Zone 3: removed call_popup_zone3_draft_text assignment

        self._update_incoming_call_history_results()
        # Zone 3: removed status message

    def _on_save_note_click(self, create_follow_up=False):
        self._set_call_popup_status("SAVE click received. Processing...", color="#9bd1ff")
        try:
            with open("/tmp/save_diag.txt", "a") as _f:
                _f.write(
                    f"\n=== SAVE CLICK at {datetime.now()} === create_follow_up={bool(create_follow_up)}\n"
                )
        except Exception:
            pass
        self.save_incoming_call(create_follow_up=bool(create_follow_up), close_popup=False, save_source="wrapper")
        return "break"

    def _log_button_click(self, label, source="ui"):
        try:
            stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            line = f"[{stamp}] {source}: {label}\n"
            with open("/tmp/button_click_diag.txt", "a") as f:
                f.write(line)
            local_diag = os.path.join(os.path.dirname(os.path.abspath(__file__)), "button_click_diag.txt")
            with open(local_diag, "a") as f2:
                f2.write(line)
        except Exception:
            pass

    def _run_call_popup_action(self, label, action):
        self._log_button_click(label, source="call-popup")
        self._set_call_popup_status(f"Button pressed: {label}", color="#9bd1ff")
        try:
            return action()
        except Exception as e:
            self._call_popup_error("Action Error", f"{label} failed: {e}")
            return None

    def _ensure_call_popup_crud_enabled(self):
        for widget_name in (
            "call_popup_save_note_button",
            "call_popup_save_button",
            "call_popup_save_followup_button",
            "call_popup_return_button",
            "call_popup_cancel_button",
        ):
            widget = getattr(self, widget_name, None)
            if widget is not None:
                try:
                    widget.configure(state="normal")
                except Exception:
                    pass

    def set_incoming_call_notes_mode(self, notes_mode):
        self.call_popup_mode = "notes" if notes_mode else "select"
        left_panel = getattr(self, "call_popup_left_panel", None)
        if left_panel is not None:
            try:
                if notes_mode:
                    left_panel.pack_forget()
                else:
                    if not left_panel.winfo_manager():
                        left_panel.pack(side="left", fill="y")
            except Exception:
                pass

        if hasattr(self, "call_popup_begin_notes_button"):
            try:
                selected_count = len(getattr(self, "call_popup_selected_people", []) or [])
                state = "normal" if (not notes_mode and selected_count > 0) else "disabled"
                self.call_popup_begin_notes_button.configure(state=state)
            except Exception:
                pass

        if hasattr(self, "call_popup_finish_button"):
            try:
                self.call_popup_finish_button.configure(state="normal" if notes_mode else "disabled")
            except Exception:
                pass

        for widget_name in (
            "call_popup_paste_button",
            "call_popup_clear_button",
            "call_popup_full_notes_button",
            "call_popup_save_button",
            "call_popup_save_followup_button",
        ):
            widget = getattr(self, widget_name, None)
            if widget is not None:
                try:
                    widget.configure(state="normal" if notes_mode else "disabled")
                except Exception:
                    pass

        # Zone 3: removed always editable comment
        notes_widget = getattr(self, "call_popup_notes_text", None)
        if notes_widget is not None:
            try:
                notes_widget.configure(state="normal")
            except Exception:
                pass
            if notes_mode:
                try:
                    notes_widget.focus_set()
                    notes_widget.mark_set(tk.INSERT, tk.END)
                except Exception:
                    pass

    def begin_incoming_call_notes_mode(self):
        selected_rows = getattr(self, "call_popup_selected_people", []) or []
        if not selected_rows:
            selected = getattr(self, "call_popup_selected_person", None)
            if selected:
                selected_rows = [selected]
        if not selected_rows:
            messagebox.showwarning("Select Contact", "Choose one or more contacts before starting notes.")
            return

        self.call_popup_selected_people = selected_rows
        self.call_popup_selected_person = selected_rows[0]
        self.set_incoming_call_notes_mode(True)

    def finish_incoming_call_cycle(self):
        note_text = self.call_popup_notes_text.get("1.0", "end").strip() if hasattr(self, "call_popup_notes_text") else ""
        if note_text:
            self.save_incoming_call(create_follow_up=False, close_popup=False, save_source="finish-cycle")
            return
        self.reset_incoming_call_selection_mode()

    def reset_incoming_call_selection_mode(self):
        self.call_popup_selected_person = None
        self.call_popup_selected_people = []
        self.call_popup_selected_history_note_id = 0
        self.call_popup_zone3_draft_text = ""
        self.call_popup_history_view_mode = False
        self.set_incoming_call_notes_mode(False)
        if hasattr(self, "call_popup_selected_label_var"):
            self.call_popup_selected_label_var.set("Selected contact: New contact")
        if hasattr(self, "call_popup_name_var"):
            self.call_popup_name_var.set("")
        if hasattr(self, "call_popup_phone_var"):
            self.call_popup_phone_var.set("")
        if hasattr(self, "call_popup_email_var"):
            self.call_popup_email_var.set("")
        if hasattr(self, "call_popup_history_search_var"):
            self.call_popup_history_search_var.set("")
        if hasattr(self, "call_popup_notes_text"):
            try:
                self.call_popup_notes_text.configure(state="normal")
                self.call_popup_notes_text.delete("1.0", tk.END)
            except Exception:
                pass
        if hasattr(self, "call_popup_results_listbox"):
            try:
                self.call_popup_results_listbox.selection_clear(0, tk.END)
            except Exception:
                pass
        self._update_incoming_call_results()
        self._update_incoming_call_history_results()

    def paste_clipboard_into_widget(self, widget):
        """Paste clipboard text into a Tk text/entry-like widget, with operator-friendly fallback messages."""
        if widget is None:
            return
        text = None
        # Linux often uses PRIMARY selection for mouse-copy and CLIPBOARD for Ctrl+C.
        # Try both so operators can paste regardless of copy method.
        for fetch in (
            lambda: self.root.clipboard_get(),
            lambda: self.root.selection_get(selection="CLIPBOARD"),
            lambda: self.root.selection_get(selection="PRIMARY"),
        ):
            try:
                candidate = fetch()
                if candidate is not None and str(candidate) != "":
                    text = str(candidate)
                    break
            except Exception:
                continue

        if not text:
            messagebox.showwarning(
                "Paste",
                "No text was found in clipboard selections.\n\n"
                "Copy text first (Ctrl+C or highlight selection), then press PASTE."
            )
            return
        try:
            widget.insert(tk.INSERT, text)
            widget.focus_set()
        except Exception as e:
            messagebox.showerror("Paste Error", f"Unable to paste clipboard text: {e}")

    def open_call_notes_editor(self):
        """Open a large editor for incoming-call notes so long pasted text is easy to review."""
        notes_widget = getattr(self, "call_popup_notes_text", None)
        if notes_widget is None:
            return

        editor = tk.Toplevel(self.root)
        editor.title("Call Notes - Full Editor")
        editor.configure(bg="#0e1726")
        editor.geometry("980x680+120+90")
        editor.transient(getattr(self, "call_popup_window", self.root))
        editor.grab_set()

        shell = tk.Frame(editor, bg="#0e1726", padx=12, pady=10)
        shell.pack(fill="both", expand=True)

        tk.Label(
            shell,
            text="Full Notes Editor",
            bg="#0e1726",
            fg="black",
            font=("Helvetica", 12, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        text_wrap = tk.Frame(shell, bg="#0e1726")
        text_wrap.pack(fill="both", expand=True)

        yscroll = ttk.Scrollbar(text_wrap, orient="vertical")
        yscroll.pack(side="right", fill="y")

        editor_text = tk.Text(
            text_wrap,
            bg="white",
            fg="black",
            insertbackground="black",
            wrap="word",
            yscrollcommand=yscroll.set,
        )
        editor_text.pack(side="left", fill="both", expand=True)
        yscroll.configure(command=editor_text.yview)

        try:
            editor_text.insert("1.0", notes_widget.get("1.0", "end-1c"))
        except Exception:
            pass

        btn_row = tk.Frame(shell, bg="#0e1726")
        btn_row.pack(fill="x", pady=(8, 0))

        tk.Button(
            btn_row,
            text="PASTE",
            command=lambda: self.paste_clipboard_into_widget(editor_text),
            bg="#1f5f8b",
            fg="white",
            relief="flat",
            font=("Helvetica", 10, "bold"),
            padx=10,
            pady=4,
        ).pack(side="left")

        def apply_and_close():
            try:
                notes_widget.delete("1.0", tk.END)
                notes_widget.insert("1.0", editor_text.get("1.0", "end-1c"))
                notes_widget.focus_set()
                if callable(getattr(self, "_update_incoming_call_history_results", None)):
                    self._update_incoming_call_history_results()
            except Exception:
                pass
            editor.destroy()

        tk.Button(
            btn_row,
            text="APPLY & CLOSE",
            command=apply_and_close,
            bg="#1e8449",
            fg="white",
            relief="flat",
            font=("Helvetica", 10, "bold"),
            padx=12,
            pady=4,
        ).pack(side="right")

        tk.Button(
            btn_row,
            text="CANCEL",
            command=editor.destroy,
            bg="#7f8c8d",
            fg="white",
            relief="flat",
            font=("Helvetica", 10, "bold"),
            padx=10,
            pady=4,
        ).pack(side="right", padx=(0, 6))

        editor_text.bind("<Control-v>", lambda _e: (self.paste_clipboard_into_widget(editor_text), "break")[1], add="+")
        editor_text.bind("<Control-V>", lambda _e: (self.paste_clipboard_into_widget(editor_text), "break")[1], add="+")
        editor_text.bind("<Shift-Insert>", lambda _e: (self.paste_clipboard_into_widget(editor_text), "break")[1], add="+")
        editor_text.focus_set()

    def open_incoming_call_popup(self, event=None):
        _ = event
        if not self.ensure_logged_in():
            return "break"
        existing_popup = getattr(self, "call_popup_window", None)
        if existing_popup is not None:
            try:
                if existing_popup.winfo_exists():
                    existing_popup.deiconify()
                    existing_popup.lift()
                    existing_popup.focus_force()
                    return "break"
                self.call_popup_window = None
            except Exception:
                self.call_popup_window = None

        if not self.ensure_sqlite_record_maintenance_schema() or not self.ensure_notes_ledger_schema():
            messagebox.showerror("Incoming Call Error", "Unable to initialize caller and notes storage.")
            return "break"

        popup = tk.Toplevel(self.root)
        self.call_popup_window = popup
        popup.title("Incoming Call")
        popup.configure(bg="#0e1726")
        popup.geometry("980x720+90+70")
        popup.minsize(860, 640)
        popup.transient(self.root)
        popup.grab_set()
        popup.protocol("WM_DELETE_WINDOW", self._close_incoming_call_popup)

        shell = tk.Frame(popup, bg="#0e1726", padx=12, pady=10)
        shell.pack(fill="both", expand=True)

        tk.Label(shell, text="Incoming Call", bg="#0e1726", fg="#f4c26b", font=("Helvetica", 16, "bold")).pack(anchor="w")
        tk.Label(shell, text="Find or enter contact details, review history, then save call notes.", bg="#0e1726", fg="#9bd1ff", justify="left", wraplength=760).pack(anchor="w", pady=(4, 8))

        content = tk.Frame(shell, bg="#0e1726")
        content.pack(fill="both", expand=True)

        left_panel = tk.Frame(content, bg="#0e1726", width=330)
        left_panel.pack(side="left", fill="y")
        left_panel.pack_propagate(False)

        right_panel = tk.Frame(content, bg="#0e1726")
        right_panel.pack(side="left", fill="both", expand=True, padx=(10, 0))

        search_frame = tk.LabelFrame(left_panel, text="Contact Lookup", bg="#0a1220", fg="#88b8de", font=("Helvetica", 10, "bold"))
        search_frame.pack(fill="x", pady=(0, 6))

        search_row = tk.Frame(search_frame, bg="#0a1220")
        search_row.pack(fill="x", padx=8, pady=(7, 4))
        tk.Label(search_row, text="Search:", bg="#0a1220", fg="#d7ecff", font=("Helvetica", 10, "bold")).pack(side="left", padx=(0, 6))
        self.call_popup_search_var = tk.StringVar(value="")
        search_entry = tk.Entry(search_row, textvariable=self.call_popup_search_var, bg="white", fg="black", width=20)
        search_entry.pack(side="left", fill="x", expand=True)
        self.call_popup_search_trace_id = self.call_popup_search_var.trace_add("write", self._update_incoming_call_results)

        filter_row = tk.Frame(search_frame, bg="#0a1220")
        filter_row.pack(fill="x", padx=8, pady=(0, 4))
        self.call_popup_show_all_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            filter_row,
            text="Show All",
            variable=self.call_popup_show_all_var,
            command=self._update_incoming_call_results,
            bg="#0a1220",
            fg="black",
            activebackground="#0a1220",
            activeforeground="#d7ecff",
            selectcolor="#1f5f8b",
            font=("Helvetica", 9, "bold"),
            padx=4,
        ).pack(side="left")
        tk.Label(filter_row, text="Days:", bg="#0a1220", fg="#9bd1ff", font=("Helvetica", 9, "bold")).pack(side="left", padx=(8, 4))
        self.call_popup_lookback_var = tk.StringVar(value=str(RECENT_CONTACT_LOOKBACK_DAYS))
        lookback_combo = ttk.Combobox(
            filter_row,
            textvariable=self.call_popup_lookback_var,
            values=["14", "30", "60", "90", "120", "180", "365", "All"],
            state="readonly",
            width=5,
        )
        lookback_combo.pack(side="left")
        lookback_combo.bind("<<ComboboxSelected>>", self._update_incoming_call_results, add="+")

        type_options, category_options = self.get_call_popup_peo_filter_options()
        qualifier_row = tk.Frame(search_frame, bg="#0a1220")
        qualifier_row.pack(fill="x", padx=8, pady=(0, 6))
        tk.Label(qualifier_row, text="Type:", bg="#0a1220", fg="#9bd1ff", font=("Helvetica", 9, "bold")).pack(side="left", padx=(0, 4))
        self.call_popup_type_var = tk.StringVar(value="All")
        type_combo = ttk.Combobox(
            qualifier_row,
            textvariable=self.call_popup_type_var,
            values=type_options,
            state="readonly",
            width=9,
        )
        type_combo.pack(side="left")
        type_combo.bind("<<ComboboxSelected>>", self._update_incoming_call_results, add="+")
        tk.Label(qualifier_row, text="Category:", bg="#0a1220", fg="#9bd1ff", font=("Helvetica", 9, "bold")).pack(side="left", padx=(8, 4))
        self.call_popup_category_var = tk.StringVar(value="All")
        category_combo = ttk.Combobox(
            qualifier_row,
            textvariable=self.call_popup_category_var,
            values=category_options,
            state="readonly",
            width=9,
        )
        category_combo.pack(side="left", fill="x", expand=True)
        category_combo.bind("<<ComboboxSelected>>", self._update_incoming_call_results, add="+")

        tk.Label(
            search_frame,
            text="Results format: Name | Phone | Email | Last Contact",
            bg="#0a1220",
            fg="#9bd1ff",
            justify="left",
            wraplength=290,
            font=("Helvetica", 8),
        ).pack(anchor="w", padx=8, pady=(0, 6))

        results_frame = tk.LabelFrame(left_panel, text="Zone 1 | MATCHING CONTACTS", bg="#0a1220", fg="#88b8de", font=("Helvetica", 10, "bold"))
        results_frame.pack(fill="both", expand=True, pady=(0, 6))
        results_inner = tk.Frame(results_frame, bg="#0a1220")
        results_inner.pack(fill="both", expand=True, padx=8, pady=(7, 7))
        self.call_popup_results_listbox = tk.Listbox(results_inner, height=10, bg="white", fg="black", selectbackground="#1f5f8b", selectforeground="white", activestyle="none")
        self.call_popup_results_listbox.pack(side="left", fill="both", expand=True)
        self.call_popup_results_listbox.bind("<<ListboxSelect>>", self._select_incoming_call_person)
        self.call_popup_results_listbox.bind("<Double-Button-1>", self._select_incoming_call_person)
        results_scroll = ttk.Scrollbar(results_inner, orient="vertical", command=self.call_popup_results_listbox.yview)
        results_scroll.pack(side="right", fill="y")
        self.call_popup_results_listbox.configure(yscrollcommand=results_scroll.set)

        self.call_popup_selected_label_var = tk.StringVar(value="Selected contact: New contact")
        tk.Label(left_panel, textvariable=self.call_popup_selected_label_var, bg="#0e1726", fg="#86efac", font=("Helvetica", 10, "bold"), justify="left", wraplength=320).pack(anchor="w", pady=(0, 6))

        new_frame = tk.LabelFrame(left_panel, text="Zone 2 | SELECTED CONTACT", bg="#0a1220", fg="#88b8de", font=("Helvetica", 10, "bold"))
        new_frame.pack(fill="x")
        new_frame.grid_columnconfigure(1, weight=1)

        self.call_popup_name_var = tk.StringVar(value="")
        self.call_popup_phone_var = tk.StringVar(value="")
        self.call_popup_email_var = tk.StringVar(value="")
        tk.Label(new_frame, text="Name:", bg="#0a1220", fg="#d7ecff").grid(row=0, column=0, sticky="w", padx=(8, 6), pady=(7, 3))
        tk.Entry(new_frame, textvariable=self.call_popup_name_var, bg="white", fg="black").grid(row=0, column=1, sticky="ew", padx=(0, 8), pady=(7, 3))
        tk.Label(new_frame, text="Phone:", bg="#0a1220", fg="#d7ecff").grid(row=1, column=0, sticky="w", padx=(8, 6), pady=3)
        tk.Entry(new_frame, textvariable=self.call_popup_phone_var, bg="white", fg="black").grid(row=1, column=1, sticky="ew", padx=(0, 8), pady=3)
        tk.Label(new_frame, text="Email:", bg="#0a1220", fg="#d7ecff").grid(row=2, column=0, sticky="w", padx=(8, 6), pady=3)
        tk.Entry(new_frame, textvariable=self.call_popup_email_var, bg="white", fg="black").grid(row=2, column=1, sticky="ew", padx=(0, 8), pady=3)
        tk.Label(new_frame, text="Select a contact to edit details, or leave selection empty to create a new contact.", bg="#0a1220", fg="#9bd1ff", justify="left", wraplength=292).grid(row=3, column=0, columnspan=2, sticky="w", padx=8, pady=(3, 7))

        # ---- Zone 3 | CURRENT CONTACT NOTE ENTRY ----
        note_frame = tk.LabelFrame(right_panel, text="Zone 3 | CURRENT CONTACT NOTE ENTRY", bg="#0a1220", fg="#88b8de", font=("Helvetica", 10, "bold"))
        note_frame.pack(fill="both", expand=True, pady=(0, 6))
        tk.Label(
            note_frame,
            text="Type new notes directly here. Use OPEN TO PASTE for external documents.",
            bg="#0a1220",
            fg="#9bd1ff",
            justify="left",
            wraplength=620,
            font=("Helvetica", 9),
        ).pack(anchor="w", padx=8, pady=(6, 2))
        self.call_popup_notes_text = tk.Text(note_frame, bg="white", fg="black", wrap="word")
        self.call_popup_notes_text.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        self.call_popup_notes_text.bind("<Button-1>", lambda _e: self.call_popup_notes_text.focus_set(), add="+")

        self.call_popup_notes_text.bind("<Control-v>", lambda _e: (self.open_call_notes_editor(), "break")[1], add="+")
        self.call_popup_notes_text.bind("<Control-V>", lambda _e: (self.open_call_notes_editor(), "break")[1], add="+")
        self.call_popup_notes_text.bind("<Shift-Insert>", lambda _e: (self.open_call_notes_editor(), "break")[1], add="+")
        self.call_popup_notes_text.bind("<Control-Return>", lambda _e: (self._on_save_note_click(False), "break")[1], add="+")
        self.call_popup_notes_text.bind("<Control-KP_Enter>", lambda _e: (self._on_save_note_click(False), "break")[1], add="+")

        # ---- Zone 4 | EXISTING CONTACT RECORDS ----
        history_frame = tk.LabelFrame(right_panel, text="Zone 4 | EXISTING CONTACT RECORDS", bg="#0a1220", fg="#88b8de", font=("Helvetica", 10, "bold"))
        history_frame.pack(fill="x", pady=(0, 4))

        history_search_row = tk.Frame(history_frame, bg="#0a1220")
        history_search_row.pack(fill="x", padx=8, pady=(5, 2))
        tk.Label(history_search_row, text="Filter history:", bg="#0a1220", fg="#9bd1ff", font=("Helvetica", 9)).pack(side="left", padx=(0, 4))
        self.call_popup_history_search_var = tk.StringVar(value="")
        history_search_entry = tk.Entry(history_search_row, textvariable=self.call_popup_history_search_var, bg="white", fg="black", width=22)
        history_search_entry.pack(side="left", fill="x", expand=True)
        self.call_popup_history_trace_id = self.call_popup_history_search_var.trace_add(
            "write", lambda *_: self._update_incoming_call_history_results()
        )

        history_list_row = tk.Frame(history_frame, bg="#0a1220")
        history_list_row.pack(fill="x", padx=8, pady=(2, 2))
        self.call_popup_history_results_listbox = tk.Listbox(
            history_list_row, height=4, bg="white", fg="black",
            selectbackground="#1f5f8b", selectforeground="white", activestyle="none",
        )
        self.call_popup_history_results_listbox.pack(side="left", fill="x", expand=True)
        hist_scroll = ttk.Scrollbar(history_list_row, orient="vertical", command=self.call_popup_history_results_listbox.yview)
        hist_scroll.pack(side="right", fill="y")
        self.call_popup_history_results_listbox.configure(yscrollcommand=hist_scroll.set)
        self.call_popup_history_results_listbox.bind("<<ListboxSelect>>", self._select_incoming_call_history_note)

        preview_row = tk.Frame(history_frame, bg="#0a1220")
        preview_row.pack(fill="x", padx=8, pady=(0, 6))
        prev_yscroll = ttk.Scrollbar(preview_row, orient="vertical")
        prev_yscroll.pack(side="right", fill="y")
        self.call_popup_history_preview_text = tk.Text(
            preview_row, height=3, bg="white", fg="black", state="disabled",
            wrap="word", yscrollcommand=prev_yscroll.set,
        )
        self.call_popup_history_preview_text.pack(side="left", fill="x", expand=True)
        prev_yscroll.configure(command=self.call_popup_history_preview_text.yview)

        external_docs_row = tk.LabelFrame(right_panel, text="Zone 5 | PASTE EXTERNAL DOCUMENTS", bg="#0a1220", fg="#88b8de", font=("Helvetica", 10, "bold"))
        external_docs_row.pack(fill="x", pady=(0, 6))
        tk.Button(
            external_docs_row,
            text="OPEN TO PASTE",
            command=self.open_call_notes_editor,
            bg="#1f5f8b",
            fg="white",
            relief="flat",
            font=("Helvetica", 10, "bold"),
            padx=12,
            pady=4,
        ).pack(side="left", padx=8, pady=6)

        action_row = tk.Frame(shell, bg="#0e1726")
        action_row.pack(fill="x")
        default_follow_date = (datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d')
        self.call_popup_followup_date_var = tk.StringVar(value=default_follow_date)
        self.call_popup_followup_time_var = tk.StringVar(value="09:00")
        follow_controls = tk.Frame(action_row, bg="#0e1726")
        follow_controls.pack(side="left", fill="x", expand=True)
        tk.Label(follow_controls, text="Follow-up:", bg="#0e1726", fg="#88b8de", font=("Helvetica", 10, "bold")).pack(side="left", padx=(0, 6))
        tk.Label(follow_controls, text="Date", bg="#0e1726", fg="#d7ecff").pack(side="left", padx=(0, 4))
        tk.Entry(follow_controls, textvariable=self.call_popup_followup_date_var, bg="white", fg="black", width=10).pack(side="left", padx=(0, 2))
        tk.Label(follow_controls, text="Time", bg="#0e1726", fg="#d7ecff").pack(side="left", padx=(8, 4))
        tk.Entry(follow_controls, textvariable=self.call_popup_followup_time_var, bg="white", fg="black", width=5).pack(side="left", padx=(0, 2))
        tk.Button(follow_controls, text="CALENDAR", command=lambda: self.open_calendar_popup(self.call_popup_followup_date_var, include_time=True, default_time=self.call_popup_followup_time_var.get(), title="Select Follow-up Date", on_commit=lambda selected_date, selected_time: (self.call_popup_followup_date_var.set(selected_date), self.call_popup_followup_time_var.set(selected_time))), bg="#1f5f8b", fg="white", relief="flat", padx=7, pady=2).pack(side="left", padx=(8, 0))

        # Zone 3: removed call_popup_status_var Zone 3 reference
        self.call_popup_status_label = tk.Label(
            follow_controls,
            textvariable=self.call_popup_status_var,
            bg="#0e1726",
            fg="#86efac",
            font=("Helvetica", 9, "bold"),
            anchor="w",
            justify="left",
            wraplength=430,
        )
        self.call_popup_status_label.pack(side="left", fill="x", expand=True, padx=(12, 0))

        button_row = tk.Frame(action_row, bg="#0e1726")
        button_row.pack(side="right")

        def _hang_up():
            note_text = ""
            try:
                note_text = self.call_popup_notes_text.get("1.0", "end").strip()
            except Exception:
                pass
            if note_text:
                self._run_call_popup_action("HANG UP", lambda: self.save_incoming_call(False, True, "hang-up"))
            else:
                self._run_call_popup_action("HANG UP", self._close_incoming_call_popup)

        self.call_popup_hangup_button = tk.Button(button_row, text="HANG UP", command=_hang_up, bg="#8b0000", fg="white", relief="flat", font=("Helvetica", 10, "bold"), padx=10, pady=4)
        self.call_popup_hangup_button.pack(side="left", padx=(0, 6))
        self.call_popup_return_button = tk.Button(button_row, text="RETURN TO TASK", command=lambda: self._run_call_popup_action("RETURN TO TASK", self.return_to_task_from_call_popup), bg="#64748b", fg="white", relief="flat", font=("Helvetica", 10, "bold"), padx=10, pady=4)
        self.call_popup_return_button.pack(side="left", padx=(0, 6))
        self.call_popup_save_note_button = tk.Button(button_row, text="SAVE NOTE", command=lambda: self._run_call_popup_action("SAVE NOTE", lambda: self.save_incoming_call(False, False, "save-note-button")), bg="#1e8449", fg="white", relief="flat", font=("Helvetica", 10, "bold"), padx=10, pady=4)
        self.call_popup_save_note_button.pack(side="left")
        self.call_popup_save_button = self.call_popup_save_note_button
        self.call_popup_save_followup_button = tk.Button(button_row, text="SAVE + FOLLOW-UP", command=lambda: self._run_call_popup_action("SAVE + FOLLOW-UP", lambda: self.save_incoming_call(True, False, "save-followup-button")), bg="#f39c12", fg="white", relief="flat", font=("Helvetica", 10, "bold"), padx=10, pady=4)
        self.call_popup_save_followup_button.pack(side="left", padx=(6, 0))
        self.call_popup_cancel_button = tk.Button(button_row, text="CANCEL", command=lambda: self._run_call_popup_action("CANCEL", self._close_incoming_call_popup), bg="#7f8c8d", fg="white", relief="flat", font=("Helvetica", 10, "bold"), padx=10, pady=4)
        self.call_popup_cancel_button.pack(side="left", padx=(6, 0))
        popup.bind('<Escape>', lambda _e: self._close_incoming_call_popup())
        popup.bind('<Alt-n>', lambda _e: (self.call_popup_notes_text.focus_set(), "break")[1])
        popup.bind('<Alt-N>', lambda _e: (self.call_popup_notes_text.focus_set(), "break")[1])
        popup.bind('<F10>', lambda _e: self.save_incoming_call(False, False, "f10"), add="+")
        try:
            self.call_popup_notes_text.configure(state="normal")
        except Exception:
            pass
        search_entry.focus_set()
        self._ensure_call_popup_crud_enabled()
        popup.after(150, self._ensure_call_popup_crud_enabled)
        self._update_incoming_call_results()
        self._update_incoming_call_history_results()
        return "break"

    def save_incoming_call(self, create_follow_up=False, close_popup=False, save_source="unknown"):
        conn = None
        cursor = None
        try:
            self._set_call_popup_status(f"SAVE triggered ({save_source}). Working...", color="#9bd1ff")
            # --- SAVE DIAGNOSTIC: writes to /tmp/save_diag.txt on every SAVE NOTE press ---
            try:
                _logged_in_val = bool(self.session_user and self.in_building)
                _selected_val = getattr(self, "call_popup_selected_person", None)
                _name_val = self.call_popup_name_var.get().strip() if hasattr(self, "call_popup_name_var") else "NO_VAR"
                _note_val = self.call_popup_notes_text.get("1.0", "end").strip() if hasattr(self, "call_popup_notes_text") else "NO_WIDGET"
                _diag_local_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "save_diag.txt")
                with open("/tmp/save_diag.txt", "a") as _f:
                    _f.write(
                        f"\n=== SAVE NOTE pressed at {__import__('datetime').datetime.now()} ===\n"
                        f"  source={save_source}\n"
                        f"  logged_in={_logged_in_val}  session_user={getattr(self,'session_user',None)}  in_building={getattr(self,'in_building',None)}\n"
                        f"  selected={_selected_val}\n"
                        f"  caller_name='{_name_val}'\n"
                        f"  note_text(first 120)='{_note_val[:120]}'\n"
                        f"  db_path={self.get_sqlite_db_path()}\n"
                    )
                with open(_diag_local_path, "a") as _f2:
                    _f2.write(
                        f"\n=== SAVE NOTE pressed at {__import__('datetime').datetime.now()} ===\n"
                        f"  source={save_source}\n"
                        f"  logged_in={_logged_in_val}  session_user={getattr(self,'session_user',None)}  in_building={getattr(self,'in_building',None)}\n"
                        f"  selected={_selected_val}\n"
                        f"  caller_name='{_name_val}'\n"
                        f"  note_text(first 120)='{_note_val[:120]}'\n"
                        f"  db_path={self.get_sqlite_db_path()}\n"
                    )
            except Exception as _de:
                pass

            if not self.ensure_logged_in():
                self._set_call_popup_status("Login required before saving notes.", color="#f7c873")
                return
            if not self.ensure_notes_ledger_schema():
                self._call_popup_error("Notes Error", "Unable to initialize notes storage.")
                return

            selected = getattr(self, "call_popup_selected_person", None)
            caller_name_value = self.call_popup_name_var.get().strip() if hasattr(self, "call_popup_name_var") else ""
            caller_phone_value = self.call_popup_phone_var.get().strip() if hasattr(self, "call_popup_phone_var") else ""
            caller_email_value = self.call_popup_email_var.get().strip() if hasattr(self, "call_popup_email_var") else ""
            note_text = self.call_popup_notes_text.get("1.0", "end").strip() if hasattr(self, "call_popup_notes_text") else ""

            if not caller_name_value and selected:
                try:
                    caller_name_value = str(selected[1] or "").strip()
                except Exception:
                    caller_name_value = ""
            if not caller_phone_value and selected:
                try:
                    caller_phone_value = str(selected[2] or "").strip()
                except Exception:
                    caller_phone_value = ""
            if not caller_email_value and selected:
                try:
                    caller_email_value = str(selected[3] or "").strip()
                except Exception:
                    caller_email_value = ""

            if not caller_name_value:
                self._call_popup_warn("Caller Required", "Select an existing caller or enter a new caller name.")
                return
            if not note_text:
                self._call_popup_warn("Notes Required", "Enter call notes before saving.")
                return

            if create_follow_up:
                followup_date = self.call_popup_followup_date_var.get().strip()
                followup_time = self.call_popup_followup_time_var.get().strip()
                try:
                    followup_due = datetime.strptime(f"{followup_date} {followup_time}", "%Y-%m-%d %H:%M")
                except Exception:
                    self._call_popup_warn("Invalid Follow-up", "Enter follow-up date as YYYY-MM-DD and time as HH:MM.")
                    return
                if not self.ensure_daily_planning_tables():
                    raise RuntimeError("unable to initialize planning tables")
            else:
                followup_due = None

            conn = self._db()
            cursor = conn.cursor()
            owner = self.get_active_owner_user()
            peo_id = 0
            caller_name = caller_name_value
            caller_phone = caller_phone_value
            caller_email = caller_email_value

            if selected:
                try:
                    peo_id = int(selected[0] or 0)
                except Exception:
                    peo_id = 0

            if peo_id > 0:
                cursor.execute(
                    """
                    UPDATE peo
                    SET name = ?, phone = ?, email = ?
                    WHERE peo_id = ?
                    """,
                    (caller_name, caller_phone, caller_email, peo_id),
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO peo (owner_user_id, name, phone, email, status)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (owner, caller_name_value, caller_phone_value, caller_email_value, "Active"),
                )
                peo_id = int(cursor.lastrowid or 0)
                if peo_id <= 0:
                    raise RuntimeError("caller record was not created")
                caller_name = caller_name_value
                caller_phone = caller_phone_value
                caller_email = caller_email_value

            timestamp_text = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            note_title = f"Call | {caller_name or 'Unknown Caller'}"
            note_body = (
                f"Caller: {caller_name or '(unknown)'}\n"
                f"Contact ID: {peo_id or 0}\n"
                f"Phone: {caller_phone or '(not provided)'}\n"
                f"Email: {caller_email or '(not provided)'}\n"
                f"Handled By: {self.session_user or 'SYSTEM'}\n"
                f"Received At: {timestamp_text}\n"
                f"Screen: {self.current_screen_id or 'UNKNOWN'}\n\n"
                f"Notes:\n{note_text}\n"
            )
            call_note_type_id = self.get_or_create_note_type_id(cursor, "sqlite", "Call")
            cursor.execute(
                "INSERT INTO notes_ledger (note_title, note_type_id, note_body) VALUES (?, ?, ?)",
                (note_title, call_note_type_id, note_body),
            )
            note_id = int(cursor.lastrowid or 0)

            if create_follow_up and followup_due is not None:
                cursor.execute(
                    """
                    INSERT INTO planning_items
                    (due_at, end_at, status, item_type, title, notes, created_by)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        followup_due.strftime('%Y-%m-%d %H:%M'),
                        (followup_due + timedelta(minutes=30)).strftime('%Y-%m-%d %H:%M'),
                        "Open",
                        "Task",
                        f"Follow up call: {caller_name or 'Unknown Caller'}",
                        f"Follow-up from incoming call.\n\nOriginal Call Notes:\n{note_text}",
                        self.session_user or "SYSTEM",
                    ),
                )
                planning_item_id = int(cursor.lastrowid or 0)
                if planning_item_id <= 0:
                    raise RuntimeError("follow-up task was not created")
                if planning_item_id and peo_id:
                    cursor.execute(
                        "INSERT OR IGNORE INTO planning_item_people (planning_item_id, peo_id) VALUES (?, ?)",
                        (planning_item_id, peo_id),
                    )

            conn.commit()
            cursor.close()
            conn.close()

            self.call_popup_selected_person = (peo_id, caller_name, caller_phone, caller_email)
            self.call_popup_selected_people = [self.call_popup_selected_person]
            self.call_popup_selected_history_note_id = 0
            self.call_popup_history_view_mode = False
        # Zone 3: removed call_popup_zone3_draft_text assignment
            self._update_incoming_call_history_results()

            notes_widget = getattr(self, "call_popup_notes_text", None)
            if notes_widget is not None:
                try:
                    notes_widget.configure(state="normal")
                    notes_widget.delete("1.0", tk.END)
                    notes_widget.focus_set()
                    notes_widget.mark_set(tk.INSERT, tk.END)
                except Exception:
                    pass

            if hasattr(self, "refresh_daily_command_center"):
                try:
                    self.refresh_daily_command_center()
                except Exception:
                    pass
            if create_follow_up:
                # Zone 3: removed status message
                pass
            else:
                # Zone 3: removed status message
                pass
            try:
                with open("/tmp/save_diag.txt", "a") as _f:
                    _f.write(f"  RESULT: SUCCESS — note_id={note_id}  peo_id={peo_id}\n")
            except Exception:
                pass
            if close_popup:
                self._close_incoming_call_popup()
        except Exception as e:
            try:
                with open("/tmp/save_diag.txt", "a") as _f:
                    _f.write(f"  RESULT: EXCEPTION — {e}\n")
            except Exception:
                pass
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            self._call_popup_error("Incoming Call Error", f"Unable to save incoming call: {e}")

    def open_scheduler_people_popup(self):
        people_rows = self.get_scheduler_people_options()
        if not people_rows:
            messagebox.showinfo("No People", "No people records were found in the peo table.")
            return

        current_type = str(self.quick_type_var.get() or "Appointment").strip()
        multi_select = current_type in ("Meeting", "Task")
        selected_ids = {row[0] for row in getattr(self, "quick_people_selection", [])}

        popup = tk.Toplevel(self.root)
        popup.title("Select People")
        popup.transient(self.root)
        popup.grab_set()
        popup.configure(bg="#0e1726")
        popup.geometry("360x420")

        shell = tk.Frame(popup, bg="#0e1726", padx=12, pady=12)
        shell.pack(fill="both", expand=True)
        tk.Label(shell, text="Who", bg="#0e1726", fg="#d9f1ff", font=("Helvetica", 12, "bold")).pack(anchor="w")
        tk.Label(
            shell,
            text="Pick one person for appointments, one or more for meetings, optional people for tasks.",
            bg="#0e1726",
            fg="#9bd1ff",
            justify="left",
            wraplength=320,
        ).pack(anchor="w", pady=(4, 8))

        listbox = tk.Listbox(shell, selectmode=(tk.EXTENDED if multi_select else tk.BROWSE), bg="white", fg="black", activestyle="none")
        for idx, (_peo_id, display_name) in enumerate(people_rows):
            listbox.insert(tk.END, display_name)
            if people_rows[idx][0] in selected_ids:
                listbox.selection_set(idx)
        listbox.pack(fill="both", expand=True)

        buttons = tk.Frame(shell, bg="#0e1726")
        buttons.pack(fill="x", pady=(12, 0))

        def clear_selection():
            listbox.selection_clear(0, tk.END)

        def commit_selection():
            selected_indices = listbox.curselection()
            chosen = [people_rows[idx] for idx in selected_indices]
            if current_type == "Appointment" and len(chosen) > 1:
                chosen = chosen[:1]
            self.quick_people_selection = chosen
            self.on_scheduler_type_change()
            popup.destroy()

        tk.Button(buttons, text="Use Selection", command=commit_selection, bg="#1e8449", fg="white", relief="flat", padx=12, pady=4).pack(side="left")
        tk.Button(buttons, text="Clear", command=clear_selection, bg="#f39c12", fg="white", relief="flat", padx=12, pady=4).pack(side="left", padx=(6, 0))
        tk.Button(buttons, text="Cancel", command=popup.destroy, bg="#7f8c8d", fg="white", relief="flat", padx=12, pady=4).pack(side="right")
        popup.wait_window()

    def on_scheduler_type_change(self, *_):
        """Update scheduler form hints and constraints when Type changes."""
        current_type = str(getattr(self, "quick_type_var", tk.StringVar(value="Appointment")).get() or "Appointment").strip()
        selected_people = list(getattr(self, "quick_people_selection", []))

        if current_type == "Appointment":
            if len(selected_people) > 1:
                selected_people = selected_people[:1]
                self.quick_people_selection = selected_people
            hint = "Who: choose exactly one person from peo"
            button_text = "Select Person"
            fallback_summary = "Required"
        elif current_type == "Meeting":
            hint = "Who: choose one or more people from peo"
            button_text = "Select People"
            fallback_summary = "Required"
        else:
            hint = "Who: optional people from peo"
            button_text = "Select People"
            fallback_summary = "Optional"

        if hasattr(self, "quick_people_hint_var"):
            self.quick_people_hint_var.set(hint)
        if hasattr(self, "quick_people_button"):
            self.quick_people_button.config(text=button_text)
        if hasattr(self, "quick_people_summary_var"):
            if selected_people:
                self.quick_people_summary_var.set(", ".join(str(name).strip() for _peo_id, name in selected_people if str(name).strip()))
            else:
                self.quick_people_summary_var.set(fallback_summary)

    def on_schedular_type_change(self, *_):
        """Backward-compatible alias for legacy misspelling."""
        self.on_scheduler_type_change(*_)

    def get_scheduler_type_options(self):
        try:
            if not self.ensure_daily_planning_tables():
                return ["Appointment", "Meeting", "Task"]
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT qualifier_text
                FROM qualifiers
                WHERE parent_table = 'planning_items' AND qualifier_kind = 'Type'
                ORDER BY qualifier_text COLLATE NOCASE ASC, qualifier_id ASC
                """
            )
            rows = [str(row[0]).strip() for row in cursor.fetchall() if str(row[0] or "").strip()]
            cursor.close()
            conn.close()
            return rows or ["Appointment", "Meeting", "Task"]
        except Exception as e:
            self.log_error(f"get_scheduler_type_options: {e}")
            return ["Appointment", "Meeting", "Task"]

    def ensure_q_org_type_schema(self):
        """SQLite: org type qualifiers managed via ensure_sqlite_record_maintenance_schema."""
        return True

    def ensure_entity_schema(self):
        """SQLite: entity tables managed via ensure_sqlite_record_maintenance_schema."""
        return True

    def get_billable_target_options(self):
        return []

    def get_billable_time_logs(self, limit=2000):
        _ = limit
        return []

    def get_client_picker_rows(self, source_table):
        _ = source_table
        return []

    def get_department_picker_rows(self):
        return []

    def get_person_picker_rows(self):
        return []

    def calculate_billable_amount(self, elapsed_seconds):
        _ = elapsed_seconds
        return Decimal("0"), Decimal("0")

    def stop_billable_timer(self, save_entry=True, silent=False):
        _ = (save_entry, silent)
        return False

    def get_professional_timer_entity_options(self):
        return []

    def get_professional_timer_performed_for_options(self):
        return []

    def get_invoice_party_profile(self, entity_id=None, entity_name=""):
        _ = entity_id
        entity_name = (entity_name or "").strip()
        return {
            "name": entity_name,
            "phone": "",
            "email": "",
            "address": "",
            "city": "",
            "state": "",
            "zip": "",
            "source_table": "",
        }

    def build_next_billable_invoice_no(self):
        return "INV-DISABLED"

    def shutdown_user_timers(self):
        """Minimal mode: timer systems are disabled."""
        self.billable_running = False
        self.billable_timer_started_at = None
        self.billable_active_entry_id = None
        if self.billable_timer_after_id:
            try:
                self.root.after_cancel(self.billable_timer_after_id)
            except Exception:
                pass
            self.billable_timer_after_id = None

    def get_owner_registration_path(self):
        app_root = os.path.dirname(os.path.abspath(__file__))
        return os.path.join(app_root, OWNER_REGISTRATION_FILE)

    def read_text_file(self, path):
        try:
            with open(path, "rb") as f:
                raw = f.read()
            return raw.decode("utf-8", errors="ignore").replace("\x00", "").strip()
        except Exception:
            return ""

    def get_pi_primary_serial(self):
        serial = self.read_text_file("/proc/device-tree/serial-number")
        if serial:
            return serial
        try:
            with open('/proc/cpuinfo', 'r', encoding='utf-8', errors='ignore') as f:
                for line in f:
                    if line.startswith('Serial'):
                        return line.split(':', 1)[1].strip()
        except Exception:
            pass
        return ""

    def get_pi_revision(self):
        try:
            with open('/proc/cpuinfo', 'r', encoding='utf-8', errors='ignore') as f:
                for line in f:
                    if line.startswith('Revision'):
                        return line.split(':', 1)[1].strip()
        except Exception:
            pass
        return ""

    def get_pi_model(self):
        model = self.read_text_file("/proc/device-tree/model")
        if model:
            return model
        return ""

    def get_pi_hardware_banner_label(self):
        model = str(self.get_pi_model() or "").strip()
        if not model:
            return "Pi"

        lower_model = model.lower()
        if "zero 2" in lower_model:
            return "Pi Zero 2 W"
        if "zero" in lower_model and "model" not in lower_model:
            return "Pi Zero"

        match = re.search(r"raspberry\s+pi\s+(\d+)\s+model\s+([ab])\s*(\+)?", lower_model)
        if match:
            generation = match.group(1)
            model_letter = match.group(2).upper()
            plus = "+" if match.group(3) else ""
            return f"Pi {generation}{model_letter}{plus}"

        return model.replace("Raspberry ", "").replace("raspberry ", "").strip()

    def get_assistant_banner_title(self):
        return COMPANY_NAME

    def get_primary_mac_address(self):
        for iface in ("eth0", "wlan0"):
            mac = self.read_text_file(f"/sys/class/net/{iface}/address").lower()
            if mac and mac != "00:00:00:00:00:00":
                return mac
        return ""

    def _normalize_disk_device_path(self, device_path):
        path = str(device_path or "").strip()
        if not path.startswith("/dev/"):
            return ""
        if re.match(r"^/dev/mmcblk\d+p\d+$", path):
            return re.sub(r"p\d+$", "", path)
        if re.match(r"^/dev/nvme\d+n\d+p\d+$", path):
            return re.sub(r"p\d+$", "", path)
        return re.sub(r"\d+$", "", path)

    def get_boot_storage_disk(self):
        try:
            root_source = subprocess.check_output(
                ["findmnt", "-no", "SOURCE", "/"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=2,
            ).strip()
        except Exception:
            root_source = ""

        if not root_source.startswith("/dev/"):
            return ""

        source_path = root_source
        try:
            source_type = subprocess.check_output(
                ["lsblk", "-ndo", "TYPE", source_path],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=2,
            ).strip().lower()
        except Exception:
            source_type = ""

        if source_type == "disk":
            return source_path

        try:
            parent_name = subprocess.check_output(
                ["lsblk", "-ndo", "PKNAME", source_path],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=2,
            ).strip()
        except Exception:
            parent_name = ""

        if parent_name:
            return f"/dev/{parent_name}"

        return self._normalize_disk_device_path(source_path)

    def get_boot_storage_identity(self):
        disk_path = self.get_boot_storage_disk()
        if not disk_path:
            return {"device": "", "serial": "", "model": ""}

        disk_name = os.path.basename(disk_path)
        model = ""
        serial = ""

        for key in ("MODEL", "SERIAL"):
            try:
                value = subprocess.check_output(
                    ["lsblk", "-ndo", key, disk_path],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    timeout=2,
                ).strip()
            except Exception:
                value = ""
            if key == "MODEL" and value:
                model = value
            if key == "SERIAL" and value:
                serial = value

        if not serial:
            for sysfs_name in ("serial", "cid", "wwid"):
                sysfs_path = f"/sys/class/block/{disk_name}/device/{sysfs_name}"
                sysfs_value = self.read_text_file(sysfs_path)
                if sysfs_value:
                    serial = sysfs_value
                    break

        if not serial:
            try:
                udev_info = subprocess.check_output(
                    ["udevadm", "info", "--query=property", f"--name={disk_path}"],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    timeout=2,
                )
            except Exception:
                udev_info = ""
            if udev_info:
                for line in udev_info.splitlines():
                    if line.startswith("ID_SERIAL_SHORT="):
                        serial = line.split("=", 1)[1].strip()
                        break
                    if line.startswith("ID_SERIAL="):
                        serial = line.split("=", 1)[1].strip()
                        break

        return {
            "device": disk_path,
            "serial": serial,
            "model": model,
        }

    def get_hardware_identity(self):
        serial = self.get_pi_primary_serial()
        revision = self.get_pi_revision()
        model = self.get_pi_model()
        mac = self.get_primary_mac_address()
        seed = "|".join([serial, revision, model, mac, self.ws_id or ""])
        fingerprint = hashlib.sha256(seed.encode("utf-8")).hexdigest() if seed else ""
        return {
            "serial": serial,
            "revision": revision,
            "model": model,
            "mac": mac,
            "ws_id": self.ws_id,
            "fingerprint": fingerprint,
        }

    def build_registration_username(self, owner_name):
        cleaned = re.findall(r"[A-Za-z0-9]+", owner_name or "")
        initials = "".join([part[0].upper() for part in cleaned if part])[:3]
        if not initials:
            initials = "OWN"
        return f"{initials}{datetime.now().strftime('%Y%m%d')}0"

    def load_owner_registration(self):
        path = self.get_owner_registration_path()
        if not os.path.exists(path):
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            return payload if isinstance(payload, dict) else {}
        except Exception as e:
            self.log_error(f"load_owner_registration: {e}")
            return {}

    def save_owner_registration(self, payload, allow_locked_update=False):
        path = self.get_owner_registration_path()
        existing = self.load_owner_registration()
        existing_is_complete = self.is_owner_registered(str(existing.get("registration_user_name", existing.get("user_id", ""))).strip()) if existing else False
        if existing and bool(existing.get("registration_locked", False)) and existing_is_complete and not allow_locked_update:
            messagebox.showerror("Registration Locked", "Registration is read-only and cannot be modified.")
            return False
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
                f.write("\n")
            return True
        except Exception as e:
            self.log_error(f"save_owner_registration: {e}")
            messagebox.showerror("Save Error", f"Unable to save owner registration: {e}")
            return False

    def backfill_owner_registration_storage_identity(self):
        payload = self.load_owner_registration()
        if not payload:
            return False
        if str(payload.get("sd_card_serial", "")).strip():
            return False

        storage = self.get_boot_storage_identity()
        if not (storage.get("serial") or storage.get("device") or storage.get("model")):
            return False

        updated = dict(payload)
        updated.setdefault("sd_card_device", storage.get("device", ""))
        updated.setdefault("sd_card_serial", storage.get("serial", ""))
        updated.setdefault("sd_card_model", storage.get("model", ""))

        if (
            updated.get("sd_card_device") == payload.get("sd_card_device")
            and updated.get("sd_card_serial") == payload.get("sd_card_serial")
            and updated.get("sd_card_model") == payload.get("sd_card_model")
        ):
            return False

        return bool(self.save_owner_registration(updated, allow_locked_update=True))

    def is_owner_registered(self, user_id):
        payload = self.load_owner_registration()
        if not payload:
            return False
        reg_user = str(payload.get("registration_user_name", payload.get("user_id", ""))).strip()
        if not reg_user:
            return False
        if str(user_id or "").strip() and reg_user != str(user_id).strip():
            return False
        if not str(payload.get("owner_name", "")).strip():
            return False
        if not str(payload.get("owner_email", "")).strip():
            return False
        if not str(payload.get("owner_password_hash", "")).strip():
            return False
        if not str(payload.get("hardware_serial", "")).strip():
            return False
        if not bool(payload.get("registration_locked", False)):
            return False
        return True

    def get_registered_login_username(self):
        payload = self.load_owner_registration()
        if not payload:
            return ""
        return str(payload.get("registration_user_name", payload.get("user_id", ""))).strip()

    def get_registered_entity_name(self):
        payload = self.load_owner_registration()
        if not payload:
            return "Not registered"
        entity_name = str(payload.get("entity_name", payload.get("firm_name", payload.get("owner_name", "")))).strip()
        return entity_name or "Not registered"

    def get_registered_entity_summary(self):
        payload = self.load_owner_registration()
        if not payload:
            return "Registration required on first boot"
        entity_name = self.get_registered_entity_name()
        owner_name = str(payload.get("owner_name", "")).strip()
        if owner_name:
            return f"Registered to: {entity_name} ({owner_name})"
        return f"Registered to: {entity_name}"

    def get_registration_date_display(self):
        payload = self.load_owner_registration()
        if not payload:
            return "Registration date: unavailable"
        registered_at = str(payload.get("registered_at", "")).strip()
        if not registered_at:
            return "Registration date: unavailable"
        try:
            parsed = datetime.strptime(registered_at, "%Y-%m-%d %H:%M:%S")
            return f"Registered on {parsed.strftime('%B %d, %Y')}"
        except Exception:
            return f"Registered on {registered_at}"

    def _hash_password(self, plain_password, salt_hex=None, iterations=200000):
        _ = salt_hex, iterations
        return hashlib.sha256(str(plain_password or "").encode("utf-8")).hexdigest()

    def verify_owner_password(self, candidate_password):
        payload = self.load_owner_registration()
        if not payload:
            return False
        stored_hash = str(payload.get("owner_password_hash", "")).strip()
        if not stored_hash:
            return False
        candidate_hash = self._hash_password(candidate_password)
        return candidate_hash == stored_hash

    def validate_registration_binding(self):
        payload = self.load_owner_registration()
        if not payload:
            return True, "Unregistered"

        current_hw = self.get_hardware_identity()
        current_serial = str(current_hw.get("serial", "")).strip()
        registered_serial = str(payload.get("hardware_serial", "")).strip()
        registration_locked = bool(payload.get("registration_locked", False))

        if not registration_locked or not registered_serial:
            return True, "Unregistered"
        if not current_serial:
            return False, "Hardware serial not readable. Registration validation failed."
        if current_serial != registered_serial:
            return False, (
                "Registered motherboard serial does not match this system.\n"
                "This installation is locked to the first registered Raspberry Pi."
            )
        return True, "Hardware validated"

    def ensure_owner_registration(self, user_id):
        binding_ok, binding_msg = self.validate_registration_binding()
        if not binding_ok:
            messagebox.showerror("Registration Validation Failed", binding_msg)
            return False
        reg_user = self.get_registered_login_username()
        if reg_user and self.is_owner_registered(reg_user):
            self.backfill_owner_registration_storage_identity()
            return True
        return self.show_owner_registration_form(user_id)

    def start_first_time_registration(self):
        binding_ok, binding_msg = self.validate_registration_binding()
        if not binding_ok:
            self.show_registration_blocked_screen(binding_msg)
            return
        if self.is_owner_registered(self.get_registered_login_username()):
            messagebox.showinfo("Registration Locked", "System registration is already complete and locked.")
            return
        saved = self.show_owner_registration_form("")
        if saved:
            messagebox.showinfo("Registration Complete", "Registration saved. Use your new user name and password to log in.")
            self.show_front_door()

    def show_registration_blocked_screen(self, reason_text):
        messagebox.showerror("Registration", str(reason_text or "Access blocked"))

    def get_reregistration_endpoint(self):
        return ""

    def build_reregistration_request_payload(self, code):
        return {"code": str(code or "").strip(), "system_id": SYSTEM_ID}

    def validate_reregistration_code_online(self, code):
        return {"code": str(code or "").strip(), "valid": False}

    def apply_reregistration_binding(self, validation_data):
        return bool(validation_data)

    def show_owner_registration_form(self, user_id):
        if self.is_owner_registered(self.get_registered_login_username()):
            messagebox.showinfo("Registration Locked", "System registration is already complete and read-only.")
            return False

        result = {"saved": False}
        hw = self.get_hardware_identity()
        storage = self.get_boot_storage_identity()

        reg_win = tk.Toplevel(self.root)
        reg_win.title("Owner Registration Required")
        reg_win.geometry("640x560+120+80")
        reg_win.configure(bg="#e6f4e6")
        reg_win.transient(self.root)
        reg_win.grab_set()

        frame = tk.Frame(reg_win, bg="#e6f4e6", padx=16, pady=14)
        frame.pack(fill="both", expand=True)

        tk.Label(
            frame,
            text="First Boot Registration",
            bg="#e6f4e6",
            fg="#1b4332",
            font=("Helvetica", 12, "bold"),
        ).pack(anchor="w", pady=(0, 6))
        tk.Label(
            frame,
            text="Register this installation before first login.",
            bg="#e6f4e6",
            fg="#2f6f2f",
            font=("Helvetica", 11),
        ).pack(anchor="w", pady=(0, 12))

        form = tk.Frame(frame, bg="#e6f4e6")
        form.pack(fill="x")

        owner_name_var = tk.StringVar()
        owner_email_var = tk.StringVar()
        entity_name_var = tk.StringVar(value=COMPANY_NAME)
        registration_user_var = tk.StringVar(value=str(user_id or "").strip())
        owner_password_var = tk.StringVar()
        owner_password_confirm_var = tk.StringVar()
        reg_entries = []

        def add_row(row_idx, label, var, width=42):
            tk.Label(form, text=label, bg="#e6f4e6", anchor="w", font=("Helvetica", 11, "bold")).grid(row=row_idx, column=0, sticky="w", padx=(0, 8), pady=6)
            entry = tk.Entry(form, textvariable=var, width=width, font=("Helvetica", 11))
            entry.grid(row=row_idx, column=1, sticky="w", pady=6)
            reg_entries.append(entry)
            return entry

        first_entry = add_row(0, "Owner Full Name*", owner_name_var)
        add_row(1, "Owner Email*", owner_email_var)
        add_row(2, "Entity Name*", entity_name_var)
        add_row(3, "Registration User Name*", registration_user_var)
        pwd_entry = add_row(4, "System Password*", owner_password_var)
        pwd_entry.config(show='*')
        pwd_confirm_entry = add_row(5, "Confirm Password*", owner_password_confirm_var)
        pwd_confirm_entry.config(show='*')

        if not registration_user_var.get().strip():
            registration_user_var.set(OWNER_USER_ID)

        def sync_registration_username(*_):
            generated = self.build_registration_username(owner_name_var.get().strip())
            current = registration_user_var.get().strip()
            if not current or current == OWNER_USER_ID or current.startswith("OWN"):
                registration_user_var.set(generated)

        owner_name_var.trace_add('write', sync_registration_username)

        hw_frame = tk.LabelFrame(frame, text="Hardware Binding", bg="#e6f4e6", font=("Helvetica", 11, "bold"))
        hw_frame.pack(fill="x", pady=(12, 0))
        tk.Label(hw_frame, text=f"Serial: {hw.get('serial') or '(unavailable)'}", bg="#e6f4e6", anchor="w").pack(fill="x", padx=8, pady=2)
        tk.Label(hw_frame, text=f"Model: {hw.get('model') or '(unavailable)'}", bg="#e6f4e6", anchor="w").pack(fill="x", padx=8, pady=2)
        tk.Label(hw_frame, text=f"SD Serial: {storage.get('serial') or '(unavailable)'}", bg="#e6f4e6", anchor="w").pack(fill="x", padx=8, pady=2)

        status_label = tk.Label(frame, text="* required", bg="#e6f4e6", fg="#7f8c8d", font=("Helvetica", 10))
        status_label.pack(anchor="w", pady=(10, 6))

        btn_row = tk.Frame(frame, bg="#e6f4e6")
        btn_row.pack(fill="x", pady=(8, 0))

        def save_registration():
            owner_name = owner_name_var.get().strip()
            owner_email = owner_email_var.get().strip()
            entity_name = entity_name_var.get().strip()
            registration_user = registration_user_var.get().strip()
            owner_password = owner_password_var.get().strip()
            owner_password_confirm = owner_password_confirm_var.get().strip()

            if not owner_name or not owner_email or not entity_name or not registration_user or not owner_password or not owner_password_confirm:
                status_label.config(text="All required fields must be completed.", fg="#c0392b")
                return
            if owner_password != owner_password_confirm:
                status_label.config(text="Password and confirmation do not match.", fg="#c0392b")
                return
            if not hw.get("serial"):
                status_label.config(text="Hardware serial is unavailable. Registration blocked.", fg="#c0392b")
                return

            payload = {
                "user_id": registration_user,
                "registration_user_name": registration_user,
                "owner_name": owner_name,
                "owner_email": owner_email,
                "entity_name": entity_name,
                "reseller_id": str(os.getenv(AISS_RESELLER_ID_ENV, "") or "").strip(),
                "shipment_serial": str(os.getenv(AISS_SHIPMENT_SERIAL_ENV, "") or "").strip(),
                "owner_password_hash": self._hash_password(owner_password),
                "registered_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "ws_id": self.ws_id,
                "system_id": SYSTEM_ID,
                "hardware_serial": hw.get("serial", ""),
                "hardware_revision": hw.get("revision", ""),
                "hardware_model": hw.get("model", ""),
                "hardware_mac": hw.get("mac", ""),
                "hardware_fingerprint": hw.get("fingerprint", ""),
                "sd_card_device": storage.get("device", ""),
                "sd_card_serial": storage.get("serial", ""),
                "sd_card_model": storage.get("model", ""),
                "registration_locked": True,
            }
            if self.save_owner_registration(payload):
                result["saved"] = True
                reg_win.destroy()

        def cancel_registration():
            if messagebox.askyesno("Registration Required", "Registration is required before login. Close this form?"):
                result["saved"] = False
                reg_win.destroy()

        tk.Button(btn_row, text="SAVE REGISTRATION", width=18, command=save_registration, bg="#27ae60", fg="white").pack(side="left", padx=(0, 8))
        tk.Button(btn_row, text="CANCEL", width=12, command=cancel_registration, bg="#7f8c8d", fg="white").pack(side="left")

        if reg_entries:
            self.bind_tab_navigation(reg_entries)
            self.bind_enter_navigation(reg_entries, on_submit=save_registration)

        reg_win.protocol("WM_DELETE_WINDOW", cancel_registration)
        first_entry.focus_set()
        self.root.wait_window(reg_win)
        return bool(result["saved"])


    def show_front_door(self):
        """Starfleet-styled secure access screen with keyboard-first login controls."""
        self.stop_front_door_twinkle()
        binding_ok, binding_msg = self.validate_registration_binding()
        if not binding_ok:
            self.show_registration_blocked_screen(binding_msg)
            return

        for widget in self.root.winfo_children():
            widget.destroy()

        self.auth_frame = tk.Frame(self.root, bg=self.theme_dark_blue)
        self.auth_frame.pack(expand=True, fill="both")

        bg_canvas = tk.Canvas(self.auth_frame, bg=self.theme_dark_blue, highlightthickness=0)
        bg_canvas.pack(expand=True, fill="both")

        # Starfield + moon background, leaving the login panel as the only foreground control.
        self.root.update_idletasks()
        canvas_w = max(640, int(bg_canvas.winfo_width()))
        canvas_h = max(420, int(bg_canvas.winfo_height()))
        bg_canvas.config(width=canvas_w, height=canvas_h)

        moon_r = max(58, min(canvas_w, canvas_h) // 10)
        moon_cx = int(canvas_w * 0.82)
        moon_cy = int(canvas_h * 0.22)
        bg_canvas.create_oval(moon_cx - moon_r, moon_cy - moon_r, moon_cx + moon_r, moon_cy + moon_r, fill="#d6e5ff", outline="#9fb7e8", width=2)
        bg_canvas.create_oval(moon_cx - int(moon_r * 0.45), moon_cy - int(moon_r * 0.25), moon_cx + int(moon_r * 0.1), moon_cy + int(moon_r * 0.2), fill="#c5d6f5", outline="")
        bg_canvas.create_oval(moon_cx - int(moon_r * 0.05), moon_cy - int(moon_r * 0.55), moon_cx + int(moon_r * 0.35), moon_cy - int(moon_r * 0.22), fill="#c5d6f5", outline="")

        star_items = []
        for i in range(120):
            x = (37 * i + 23) % canvas_w
            y = (91 * i + 71) % canvas_h
            size = 2 if i % 6 == 0 else 1
            warm = (i % 5 == 0)
            color = "#fef3c7" if warm else "#dbeafe"
            star_id = bg_canvas.create_oval(x, y, x + size, y + size, fill=color, outline="")
            star_items.append((star_id, warm))

        bg_canvas.create_line(0, int(canvas_h * 0.82), canvas_w, int(canvas_h * 0.74), fill="#0f1f3a", width=2)

        login_pad_x = 20 if canvas_w < 900 else 32
        login_pad_y = 18 if canvas_h < 600 else 28
        login_box = tk.Frame(bg_canvas, bg="#111a33", padx=login_pad_x, pady=login_pad_y, highlightthickness=2, highlightbackground="#f7a63a")
        login_center_y = 0.50 if canvas_h < 700 else 0.53
        bg_canvas.create_window(int(canvas_w * 0.50), int(canvas_h * login_center_y), window=login_box, anchor="center")
        self.start_front_door_twinkle(bg_canvas, star_items)

        login_title_row = tk.Frame(login_box, bg="#111a33")
        login_title_row.pack(fill="x", pady=(0, 2))
        tk.Label(login_title_row, text=COMPANY_NAME.upper(), font=("Helvetica", 16, "bold"), bg="#111a33", fg="#f4c26b").pack(side="left", anchor="w")
        self.add_logo_to_frame(login_title_row, bg="#111a33", padx=(0, 0), pady=0)
        tk.Label(login_box, text="STARFLEET ACCESS TERMINAL", font=("Helvetica", 11, "bold"), bg="#111a33", fg="#7dd3fc").pack(anchor="w", pady=(0, 8))
        tk.Label(login_box, text=self.get_registered_entity_summary(), bg="#111a33", fg="#fca5a5", font=("Helvetica", 11, "bold")).pack(anchor="w", pady=(0, 14))

        tk.Label(login_box, text="COMMAND USER ID", bg="#111a33", fg="#e2e8f0", font=("Helvetica", 10, "bold")).pack(anchor="w")
        self.uid_ent = tk.Entry(
            login_box,
            font=("Helvetica", 12),
            width=24,
            bg="white",
            fg="black",
            insertbackground="black",
            relief="flat",
            highlightthickness=1,
            highlightbackground="#334155",
            highlightcolor="#38bdf8",
            takefocus=1,
        )
        self.uid_ent.pack(anchor="w", pady=(4, 10), ipadx=6, ipady=4)
        self.uid_ent.bind("<Button-1>", lambda event, widget=self.uid_ent: widget.focus_set())
        self.uid_ent.bind("<FocusIn>", lambda event, widget=self.uid_ent: widget.configure(highlightbackground="#38bdf8"))
        self.uid_ent.bind("<FocusOut>", lambda event, widget=self.uid_ent: widget.configure(highlightbackground="#334155"))
        reg_user = self.get_registered_login_username()
        if reg_user:
            self.uid_ent.insert(0, reg_user)

        tk.Label(login_box, text="SECURITY KEY", bg="#111a33", fg="#e2e8f0", font=("Helvetica", 10, "bold")).pack(anchor="w")
        self.pwd_ent = tk.Entry(
            login_box,
            show="*",
            font=("Helvetica", 12),
            width=24,
            bg="white",
            fg="black",
            insertbackground="black",
            relief="flat",
            highlightthickness=1,
            highlightbackground="#334155",
            highlightcolor="#38bdf8",
            takefocus=1,
        )
        self.pwd_ent.pack(anchor="w", pady=(4, 12), ipadx=6, ipady=4)
        self.pwd_ent.bind("<Button-1>", lambda event, widget=self.pwd_ent: widget.focus_set())
        self.pwd_ent.bind("<FocusIn>", lambda event, widget=self.pwd_ent: widget.configure(highlightbackground="#38bdf8"))
        self.pwd_ent.bind("<FocusOut>", lambda event, widget=self.pwd_ent: widget.configure(highlightbackground="#334155"))
        self.root.after_idle(self.pwd_ent.focus_force)

        # Bind Tab navigation and Enter for login.
        self.bind_tab_navigation([self.uid_ent, self.pwd_ent])
        self.root.bind('<Return>', self.process_login)

        action_row = tk.Frame(login_box, bg="#111a33")
        action_row.pack(fill="x", pady=(6, 2))
        registration_complete = bool(reg_user and self.is_owner_registered(reg_user))
        login_btn = tk.Button(
            action_row,
            text="ENGAGE COMMAND DECK" if registration_complete else "REGISTRATION REQUIRED",
            command=self.process_login if registration_complete else self.start_first_time_registration,
            bg="#f7a63a",
            fg="#111827",
            activebackground="#f8b44f",
            activeforeground="#0f172a",
            relief="flat",
            width=24,
            font=("Helvetica", 11, "bold"),
        )
        login_btn.pack(side="left", padx=(0, 8), ipady=3)
        if not registration_complete:
            tk.Button(
                action_row,
                text="REGISTER SYSTEM",
                command=self.start_first_time_registration,
                bg="#0ea5e9",
                fg="white",
                activebackground="#38bdf8",
                relief="flat",
                width=18,
                font=("Helvetica", 10, "bold"),
            ).pack(side="left", ipady=3)
            if not self._first_boot_registration_prompted:
                self._first_boot_registration_prompted = True
                self.root.after(250, self.start_first_time_registration)
        else:
            self._first_boot_registration_prompted = False

        tk.Label(
            login_box,
            text="Use TAB to move fields. Press ENTER to engage.",
            bg="#111a33",
            fg="#93c5fd",
            font=("Helvetica", 10),
            wraplength=350,
            justify="left",
        ).pack(fill="x", pady=(10, 0))

        self.root.update_idletasks()
        self.root.update()
        if not getattr(self, '_sqlite_schema_ready', False):
            self.root.after(200, self._prewarm_startup_schema)

    def _prewarm_startup_schema(self):
        """Initialize DB schema while login screen is visible so post-login is instant."""
        try:
            self.ensure_sqlite_record_maintenance_schema()
            self.ensure_daily_planning_tables()
        except Exception:
            pass

    def process_login(self, event=None):
        _ = event
        u = self.uid_ent.get().strip()
        p = self.pwd_ent.get().strip()
        reg_user = self.get_registered_login_username()

        if not self.is_owner_registered(reg_user):
            messagebox.showwarning("Registration Required", "Register this system first, then log in.")
            return

        if u == reg_user and self.verify_owner_password(p):
            if not self.ensure_owner_registration(u):
                return
            session_start = datetime.now()
            self.session_user = u
            self.login_time = session_start
            self.office_session_started_at = session_start
            self.in_building = True
            self.log_info(f"FORENSIC ACCESS: {u} @ {self.ws_id}")
            self.ensure_office_time_log_table()
            self.show_default_opening_screen()
            self.start_top_menu_timer()
            if bool(self.auto_open_email_on_login):
                self.root.after(250, self.launch_default_email_client)
        else:
            messagebox.showerror("Denied", "Invalid Credentials.")

    def show_default_opening_screen(self):
        """Single indexed route for the default post-login screen."""
        self.current_screen_id = self.default_opening_screen_id
        self.show_appointment_scheduler()

    def ensure_logged_in(self):
        """Central guard to prevent accidental access to internal screens."""
        if not self.session_user or not self.in_building:
            self.show_front_door()
            return False
        if not self.menu_timer_after_id:
            self.start_top_menu_timer()
        return True

    # =========================================================================
    # STAGE 2: MAIN MENU
    # =========================================================================
    def launch_default_email_client(self):
        self.prepare_external_app_handoff()
        subject = "Command Center Message"
        body = (
            f"Operator: {self.session_user or ''}\n"
            f"Entity: {self.get_registered_entity_name()}\n"
            f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n"
        )
        support_email = str(SUPPORT_CONTACT_EMAIL or "").strip()
        mailto_url = f"mailto:{support_email}?subject={quote(subject)}&body={quote(body)}" if support_email else "mailto:"

        def launch_and_verify(cmd):
            try:
                proc = subprocess.Popen(cmd, start_new_session=True)
                time.sleep(0.6)
                code = proc.poll()
                if code is not None and int(code) != 0:
                    self.log_error(f"Email launcher failed (code={code}): {' '.join(cmd)}")
                    return False
                return True
            except Exception as e:
                self.log_error(f"Email launcher exception: {e}")
                return False

        def launch_direct_client_fallback():
            claws = shutil.which("claws-mail")
            if claws:
                if support_email:
                    return launch_and_verify([claws, "--compose", f"{support_email}?subject={quote(subject)}&body={quote(body)}"])
                return launch_and_verify([claws])
            thunderbird = shutil.which("thunderbird")
            if thunderbird:
                if support_email:
                    return launch_and_verify([thunderbird, "-compose", f"to={support_email},subject={subject},body={body}"])
                return launch_and_verify([thunderbird])
            return False

        try:
            xdg_email = shutil.which("xdg-email")
            if xdg_email and support_email and launch_and_verify([xdg_email, "--subject", subject, "--body", body, support_email]):
                return
            xdg_open = shutil.which("xdg-open")
            if xdg_open and launch_and_verify([xdg_open, mailto_url]):
                return
            gio = shutil.which("gio")
            if gio and launch_and_verify([gio, "open", mailto_url]):
                return
            if launch_direct_client_fallback():
                return
            messagebox.showwarning(
                "Email Launcher Missing",
                "No email launcher is available on this system (xdg-email/claws-mail/thunderbird).\n"
                "Install an email client from TASKS before using email features.",
            )
        except Exception as e:
            try:
                if launch_direct_client_fallback():
                    return
            except Exception:
                pass
            messagebox.showerror("Email Launch Error", f"Unable to open email client: {e}")

    def _send_email_to_address(self, email_address):
        addr = str(email_address or "").strip()
        if not addr:
            return
        self.prepare_external_app_handoff()
        mailto_url = f"mailto:{addr}"

        def launch_and_verify(cmd):
            try:
                proc = subprocess.Popen(cmd, start_new_session=True)
                time.sleep(0.6)
                code = proc.poll()
                return code is None or int(code) == 0
            except Exception as e:
                self.log_error(f"_send_email_to_address launcher: {e}")
                return False

        try:
            xdg_email = shutil.which("xdg-email")
            if xdg_email and launch_and_verify([xdg_email, addr]):
                return
            xdg_open = shutil.which("xdg-open")
            if xdg_open and launch_and_verify([xdg_open, mailto_url]):
                return
            gio = shutil.which("gio")
            if gio and launch_and_verify([gio, "open", mailto_url]):
                return
            claws = shutil.which("claws-mail")
            if claws and launch_and_verify([claws, "--compose", addr]):
                return
            thunderbird = shutil.which("thunderbird")
            if thunderbird and launch_and_verify([thunderbird, "-compose", f"to={addr}"]):
                return
            messagebox.showwarning(
                "Email Launcher Missing",
                "No email launcher found (xdg-email/claws-mail/thunderbird).\n"
                "Install an email client from TASKS.",
            )
        except Exception as e:
            self.log_error(f"_send_email_to_address: {e}")

    def prepare_external_app_handoff(self):
        """Release modal input grabs and topmost so desktop apps can receive input."""
        try:
            current_grab = self.root.grab_current()
            if current_grab is not None:
                current_grab.grab_release()
        except Exception:
            pass
        try:
            self.root.attributes('-topmost', False)
        except Exception:
            pass
        try:
            self.root.update_idletasks()
        except Exception:
            pass

    def is_internet_reachable(self, timeout=4):
        urls = (
            "https://www.google.com/generate_204",
            "https://www.cloudflare.com/cdn-cgi/trace",
        )
        for url in urls:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "AISS-Registration/1.0"})
                with urllib.request.urlopen(req, timeout=timeout) as response:
                    if int(getattr(response, "status", 200) or 0) < 500:
                        return True
            except Exception:
                continue
        return False

    def get_registration_email_dispatched(self):
        settings = getattr(self, "app_settings", None) or self.load_app_settings()
        return bool(settings.get("registration_email_dispatched", False))

    def mark_registration_email_dispatched(self, method_name):
        method = str(method_name or "").strip().lower()
        updated = dict(getattr(self, "app_settings", None) or self.load_app_settings())
        updated["registration_email_dispatched"] = True
        updated["registration_email_dispatched_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        updated["registration_email_dispatch_method"] = method
        self.save_app_settings(updated)

    def build_registration_email_content(self, payload):
        owner_name = str(payload.get("owner_name", "")).strip()
        owner_email = str(payload.get("owner_email", "")).strip()
        entity_name = str(payload.get("entity_name", payload.get("firm_name", ""))).strip()
        reg_user = str(payload.get("registration_user_name", payload.get("user_id", ""))).strip()
        registered_at = str(payload.get("registered_at", "")).strip()
        reseller_id = str(payload.get("reseller_id", os.getenv(AISS_RESELLER_ID_ENV, ""))).strip()
        shipment_serial = str(payload.get("shipment_serial", os.getenv(AISS_SHIPMENT_SERIAL_ENV, ""))).strip()
        subject = f"AISS Registration | {entity_name or owner_name or 'Unknown Entity'}"
        body = (
            "AISS registration form submission (first web-enabled event).\n\n"
            f"Registration User: {reg_user}\n"
            f"Owner Name: {owner_name}\n"
            f"Owner Email: {owner_email}\n"
            f"Entity Name: {entity_name}\n"
            f"Registered At: {registered_at}\n"
            f"Reseller ID: {reseller_id}\n"
            f"Shipment Serial: {shipment_serial}\n"
            f"System ID: {str(payload.get('system_id', SYSTEM_ID)).strip()}\n"
            f"Hardware Serial: {str(payload.get('hardware_serial', '')).strip()}\n"
            f"Hardware Model: {str(payload.get('hardware_model', '')).strip()}\n"
            f"Hardware Revision: {str(payload.get('hardware_revision', '')).strip()}\n"
            f"Hardware MAC: {str(payload.get('hardware_mac', '')).strip()}\n"
            f"SD Device: {str(payload.get('sd_card_device', '')).strip()}\n"
            f"SD Serial: {str(payload.get('sd_card_serial', '')).strip()}\n"
            f"SD Model: {str(payload.get('sd_card_model', '')).strip()}\n"
        )
        return subject, body

    def get_registration_post_url(self):
        env_url = str(os.getenv(REGISTRATION_POST_URL_ENV, "") or "").strip()
        if env_url:
            return env_url
        settings = getattr(self, "app_settings", None) or self.load_app_settings()
        return str(settings.get("registration_post_url", "") or "").strip()

    def build_registration_dispatch_payload(self, payload):
        settings = getattr(self, "app_settings", None) or self.load_app_settings()
        return {
            "event_type": "registration.first_web_enabled",
            "event_timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "system_id": str(payload.get("system_id", SYSTEM_ID)).strip(),
            "registration_user_name": str(payload.get("registration_user_name", payload.get("user_id", ""))).strip(),
            "owner_name": str(payload.get("owner_name", "")).strip(),
            "owner_email": str(payload.get("owner_email", "")).strip(),
            "entity_name": str(payload.get("entity_name", payload.get("firm_name", ""))).strip(),
            "registered_at": str(payload.get("registered_at", "")).strip(),
            "reseller_id": str(payload.get("reseller_id", settings.get("reseller_id", os.getenv(AISS_RESELLER_ID_ENV, "")))).strip(),
            "shipment_serial": str(payload.get("shipment_serial", settings.get("shipment_serial", os.getenv(AISS_SHIPMENT_SERIAL_ENV, "")))).strip(),
            "hardware_serial": str(payload.get("hardware_serial", "")).strip(),
            "hardware_model": str(payload.get("hardware_model", "")).strip(),
            "hardware_revision": str(payload.get("hardware_revision", "")).strip(),
            "hardware_mac": str(payload.get("hardware_mac", "")).strip(),
            "hardware_fingerprint": str(payload.get("hardware_fingerprint", "")).strip(),
            "sd_card_device": str(payload.get("sd_card_device", "")).strip(),
            "sd_card_serial": str(payload.get("sd_card_serial", "")).strip(),
            "sd_card_model": str(payload.get("sd_card_model", "")).strip(),
        }

    def post_registration_payload(self, endpoint_url, dispatch_payload, timeout=8):
        endpoint = str(endpoint_url or "").strip()
        if not endpoint:
            return False
        try:
            data = json.dumps(dispatch_payload).encode("utf-8")
            req = urllib.request.Request(
                endpoint,
                data=data,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "User-Agent": "AISS-Registration/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout) as response:
                return int(getattr(response, "status", 0) or 0) in (200, 201, 202, 204)
        except Exception as e:
            self.log_error(f"post_registration_payload: {e}")
            return False

    def send_registration_email_via_sendmail(self, recipient, subject, body):
        sendmail = shutil.which("sendmail")
        if not sendmail:
            return False
        message = (
            f"To: {recipient}\n"
            f"Subject: {subject}\n"
            "Content-Type: text/plain; charset=utf-8\n"
            "\n"
            f"{body}\n"
        )
        try:
            result = subprocess.run(
                [sendmail, "-t", "-oi"],
                input=message,
                text=True,
                capture_output=True,
                timeout=12,
            )
            return int(result.returncode) == 0
        except Exception:
            return False

    def open_registration_email_draft(self, recipient, subject, body):
        xdg_email = shutil.which("xdg-email")
        if not xdg_email:
            return False
        cmd = [xdg_email, "--subject", subject, "--body", body, recipient]
        registration_path = self.get_owner_registration_path()
        if os.path.isfile(registration_path):
            cmd.extend(["--attach", registration_path])
        try:
            subprocess.Popen(cmd, start_new_session=True)
            return True
        except Exception:
            return False

    def attempt_registration_email_dispatch_on_web_enable(self):
        if self.get_registration_email_dispatched():
            return False

        support_email = str(SUPPORT_CONTACT_EMAIL or "").strip()
        if not support_email:
            return False

        payload = self.load_owner_registration()
        reg_user = str(payload.get("registration_user_name", payload.get("user_id", ""))).strip()
        if not payload or not self.is_owner_registered(reg_user):
            return False

        if not self.is_internet_reachable(timeout=4):
            return False

        dispatch_payload = self.build_registration_dispatch_payload(payload)
        post_url = self.get_registration_post_url()
        if post_url and self.post_registration_payload(post_url, dispatch_payload, timeout=8):
            self.mark_registration_email_dispatched("api-post")
            self.log_info("Registration dispatched to AISS endpoint.")
            return True

        subject, body = self.build_registration_email_content(payload)
        if self.send_registration_email_via_sendmail(support_email, subject, body):
            self.mark_registration_email_dispatched("sendmail")
            self.log_info("Registration email auto-sent to AISS via sendmail.")
            return True

        if self.open_registration_email_draft(support_email, subject, body):
            # Opening a draft is not delivery. Keep dispatch pending so a real
            # send path (API or sendmail) can still complete later.
            self.log_info("Registration email draft opened for AISS; awaiting manual send.")
            try:
                messagebox.showwarning(
                    "Registration Email Pending",
                    "A draft email was opened for AISS, but it is not sent automatically.\n\n"
                    "Press Send in the email client to complete registration notification.",
                )
            except Exception:
                pass
            return False

        return False

    def launch_featherpad_notes(self):
        app_root = os.path.dirname(os.path.abspath(__file__))
        notes_root = os.path.join(app_root, "record_notes")
        people_dir = os.path.join(notes_root, "people")
        places_dir = os.path.join(notes_root, "places")
        things_dir = os.path.join(notes_root, "things")
        for path in (notes_root, people_dir, places_dir, things_dir):
            os.makedirs(path, exist_ok=True)

        hub_path = os.path.join(notes_root, "_README.txt")
        people_path = os.path.join(people_dir, "_people_notes.txt")
        places_path = os.path.join(places_dir, "_places_notes.txt")
        things_path = os.path.join(things_dir, "_things_notes.txt")
        default_files = {
            hub_path: (
                "Alamode Record Notes Workspace\n\n"
                "Keep one Featherpad workspace open for notes.\n\n"
                "Folders:\n"
                "- people/\n"
                "- places/\n"
                "- things/\n\n"
                "Recommended file naming:\n"
                "- peo_<id>_<short-name>.txt\n"
                "- pla_<id>_<short-name>.txt\n"
                "- ite_<id>_<short-name>.txt\n"
            ),
            people_path: "People Notes\n\n",
            places_path: "Places Notes\n\n",
            things_path: "Things Notes\n\n",
        }
        for file_path, initial_text in default_files.items():
            if not os.path.exists(file_path):
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(initial_text)

        editor_cmd = None
        for editor_name in ("featherpad", "mousepad", "leafpad", "gedit"):
            editor_cmd = shutil.which(editor_name)
            if editor_cmd:
                break
        if not editor_cmd:
            for candidate in (
                "/usr/bin/featherpad",
                "/bin/featherpad",
                "/usr/local/bin/featherpad",
                "/usr/bin/mousepad",
                "/bin/mousepad",
                "/usr/local/bin/mousepad",
            ):
                if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                    editor_cmd = candidate
                    break

        if not editor_cmd:
            messagebox.showwarning("Editor Missing", "No supported text editor found (featherpad/mousepad/leafpad/gedit).")
            return

        try:
            subprocess.Popen(
                [editor_cmd, hub_path, people_path, places_path, things_path],
                cwd=notes_root,
                start_new_session=True,
            )
        except Exception as e:
            messagebox.showerror("Launch Error", f"Unable to open notes editor: {e}")

    def launch_scheduler_note_pad(self):
        app_root = os.path.dirname(os.path.abspath(__file__))
        notes_path = os.path.join(app_root, "appointment_note_draft.txt")
        current_type = str(getattr(self, "quick_type_var", tk.StringVar(value="Appointment")).get() or "Appointment").strip()
        current_date = str(getattr(self, "quick_date_var", tk.StringVar(value="")).get() or "").strip()
        current_time = str(getattr(self, "quick_time_var", tk.StringVar(value="")).get() or "").strip()
        current_end_time = str(getattr(self, "quick_end_time_var", tk.StringVar(value="")).get() or "").strip()
        current_subject = str(getattr(self, "quick_title_var", tk.StringVar(value="")).get() or "").strip()
        current_people = ", ".join(name for _, name in getattr(self, "quick_people_selection", []))
        current_notes = ""
        if hasattr(self, "quick_desc_text"):
            try:
                current_notes = self.quick_desc_text.get("1.0", "end").strip()
            except Exception:
                current_notes = ""

        draft_text = (
            "# Appointment Notes Draft\n\n"
            f"Type: {current_type}\n"
            f"Date: {current_date}\n"
            f"Start Time: {current_time}\n"
            f"End Time: {current_end_time}\n"
            f"Who: {current_people or '(none)'}\n"
            f"Subject: {current_subject}\n\n"
            "Notes:\n"
            f"{current_notes}\n"
        )
        try:
            with open(notes_path, "w", encoding="utf-8") as f:
                f.write(draft_text)
        except Exception as e:
            messagebox.showerror("Notes Error", f"Unable to create note draft: {e}")
            return

        editor_cmd = None
        for editor_name in ("featherpad", "mousepad", "leafpad", "gedit"):
            editor_cmd = shutil.which(editor_name)
            if editor_cmd:
                break
        if not editor_cmd:
            for candidate in (
                "/usr/bin/featherpad",
                "/bin/featherpad",
                "/usr/local/bin/featherpad",
                "/usr/bin/mousepad",
                "/bin/mousepad",
                "/usr/local/bin/mousepad",
            ):
                if os.path.exists(candidate):
                    editor_cmd = candidate
                    break
        if not editor_cmd:
            messagebox.showerror("Launch Error", "No supported text editor found (featherpad/mousepad/leafpad/gedit).")
            return
        try:
            subprocess.Popen([editor_cmd, notes_path], cwd=app_root, start_new_session=True)
        except Exception as e:
            messagebox.showerror("Launch Error", f"Unable to open text editor: {e}")

    def refresh_main_command_center_today(self):
        if not hasattr(self, 'daily_queue_tree'):
            return

        selected_date = self.daily_selected_date_var.get().strip() if hasattr(self, 'daily_selected_date_var') else datetime.now().strftime('%Y-%m-%d')
        try:
            datetime.strptime(selected_date, "%Y-%m-%d")
        except Exception:
            selected_date = datetime.now().strftime('%Y-%m-%d')
            if hasattr(self, 'daily_selected_date_var'):
                self.daily_selected_date_var.set(selected_date)

        rows = []
        try:
            owner = self.session_user or "SYSTEM"
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, item_type, title, due_at, COALESCE(end_at, due_at) AS end_at, status, priority
                FROM planning_items
                                WHERE (
                                                date(due_at) = ?
                                                AND item_type IN ('Appointment', 'Meeting', 'Parent-Teacher Meeting', 'To Do Task')
                        AND COALESCE(created_by, 'SYSTEM') = ?
                                            )
                                     OR (
                                                item_type = 'To Do Task'
                                                AND status <> 'Done'
                                                AND TRIM(COALESCE(due_at, '')) = ''
                        AND COALESCE(created_by, 'SYSTEM') = ?
                                            )
                ORDER BY
                    CASE WHEN status = 'Done' THEN 1 ELSE 0 END,
                                        CASE WHEN TRIM(COALESCE(due_at, '')) = '' THEN 1 ELSE 0 END,
                    due_at ASC,
                    id ASC
                """,
                (selected_date, owner, owner)
            )
            rows = self.fetch_rows(cursor)
            cursor.close()
            conn.close()
        except Exception as e:
            self.log_error(f"refresh_main_command_center_today: {e}")

        self.daily_queue_tree.delete(*self.daily_queue_tree.get_children())
        open_count = 0
        done_count = 0
        unscheduled_todo_count = 0
        for row in rows:
            item_id = row[0]
            status_value = str(row[5] or "")
            if status_value == "Done":
                done_count += 1
            else:
                open_count += 1
            due_raw = row[3]
            end_raw = row[4]
            due_text = due_raw.strftime('%Y-%m-%d %H:%M') if hasattr(due_raw, 'strftime') else str(due_raw or "").strip()
            end_text = end_raw.strftime('%Y-%m-%d %H:%M') if hasattr(end_raw, 'strftime') else str(end_raw or "").strip()
            if not due_text:
                due_text = "UNSCHEDULED"
                if str(row[1] or "") == "To Do Task" and status_value != "Done":
                    unscheduled_todo_count += 1
            if not end_text:
                end_text = due_text
            self.daily_queue_tree.insert('', 'end', iid=str(item_id), values=(item_id, row[1], row[2], due_text, end_text, status_value, row[6]))

        if hasattr(self, 'daily_summary_var'):
            self.daily_summary_var.set(
                f"Day {selected_date}: {open_count} open, {done_count} completed, {unscheduled_todo_count} unscheduled to-do(s), {len(rows)} total"
            )

    # ------------------------------------------------------------------
    # Daily Navigator clock & upcoming helpers
    # ------------------------------------------------------------------
    def _start_nav_clock(self):
        self._stop_nav_clock()
        self._tick_nav_clock()

    def _stop_nav_clock(self):
        if self._nav_clock_after_id:
            try:
                self.root.after_cancel(self._nav_clock_after_id)
            except Exception:
                pass
            self._nav_clock_after_id = None

    def _tick_nav_clock(self):
        now = datetime.now()
        if self._nav_clock_var is not None:
            self._nav_clock_var.set(now.strftime('%H:%M:%S'))
        if self._nav_date_var is not None:
            self._nav_date_var.set(now.strftime('%A, %B %d  %Y'))
        tick_ms = ZERO_NAV_CLOCK_TICK_MS if self.is_performance_mode() else 1000
        self._nav_clock_after_id = self.root.after(tick_ms, self._tick_nav_clock)

    def _fetch_upcoming_count(self):
        """Return count of open items in the next 7 days (excluding today)."""
        try:
            owner = self.session_user or "SYSTEM"
            today = datetime.now().date()
            horizon = today + timedelta(days=7)
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT COUNT(*) FROM planning_items
                WHERE date(due_at) > ? AND date(due_at) <= ?
                  AND status <> 'Done'
                  AND COALESCE(created_by, 'SYSTEM') = ?
                """,
                (today.strftime('%Y-%m-%d'), horizon.strftime('%Y-%m-%d'), owner)
            )
            row = cursor.fetchone()
            cursor.close()
            conn.close()
            return int(row[0]) if row else 0
        except Exception:
            return 0

    def _refresh_nav_upcoming(self):
        if self._nav_upcoming_var is None:
            return
        count = self._fetch_upcoming_count()
        if count == 0:
            self._nav_upcoming_var.set("Nothing scheduled in the next 7 days")
        elif count == 1:
            self._nav_upcoming_var.set("1 item coming up in the next 7 days")
        else:
            self._nav_upcoming_var.set(f"{count} items coming up in the next 7 days")

    def stop_header_ticker(self):
        if self._header_ticker_after_id:
            try:
                self.root.after_cancel(self._header_ticker_after_id)
            except Exception:
                pass
            self._header_ticker_after_id = None
        if self._header_ticker_refresh_after_id:
            try:
                self.root.after_cancel(self._header_ticker_refresh_after_id)
            except Exception:
                pass
            self._header_ticker_refresh_after_id = None
        if self._header_external_refresh_after_id:
            try:
                self.root.after_cancel(self._header_external_refresh_after_id)
            except Exception:
                pass
            self._header_external_refresh_after_id = None
        self._header_ticker_var = None
        self._header_ticker_scroll_text = ""
        self._header_temp_var = None
        # Keep external ticker cache across screen transitions to avoid
        # re-fetching network feeds every time a screen is opened.

    def _read_system_temp_c(self):
        try:
            with open("/sys/class/thermal/thermal_zone0/temp", "r", encoding="utf-8") as f:
                raw = f.read().strip()
            return float(raw) / 1000.0
        except Exception:
            return None

    def _format_system_temp(self):
        temp_c = self._read_system_temp_c()
        if temp_c is None:
            return "TEMP --.-C"
        return f"TEMP {temp_c:04.1f}C"

    def _fetch_today_task_counts(self):
        """Return today's open/done planning item counts for the active owner."""
        open_count = 0
        done_count = 0
        try:
            owner = self.session_user or "SYSTEM"
            today = datetime.now().date().strftime('%Y-%m-%d')
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT status, COUNT(*)
                FROM planning_items
                WHERE date(due_at) = ?
                  AND COALESCE(created_by, 'SYSTEM') = ?
                GROUP BY status
                """,
                (today, owner)
            )
            rows = cursor.fetchall()
            cursor.close()
            conn.close()
            for status, count in rows:
                if str(status or "").strip().lower() == "done":
                    done_count += int(count or 0)
                else:
                    open_count += int(count or 0)
        except Exception:
            pass
        return open_count, done_count

    def _fetch_url_text(self, url, timeout=2.5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AlamodeTicker/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as response:
                data = response.read()
            return data.decode("utf-8", errors="replace")
        except Exception:
            return ""

    def _clip_ticker_text(self, text, max_len=90):
        cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
        if len(cleaned) <= max_len:
            return cleaned
        return cleaned[: max_len - 3].rstrip() + "..."

    def _fetch_first_rss_title(self, url):
        xml_text = self._fetch_url_text(url)
        if not xml_text:
            return ""
        try:
            root = ET.fromstring(xml_text)
            title_node = root.find("./channel/item/title")
            if title_node is None:
                title_node = root.find("./entry/title")
            if title_node is None:
                return ""
            return self._clip_ticker_text(title_node.text or "")
        except Exception:
            return ""

    def _fetch_area_alert_count(self, area_code):
        code = str(area_code or "").strip().upper()
        if not code:
            code = "OR"
        payload = self._fetch_url_text(f"https://api.weather.gov/alerts/active?area={quote(code)}", timeout=3.0)
        if not payload:
            return f"{code} ALERTS n/a"
        try:
            data = json.loads(payload)
            features = data.get("features", [])
            return f"{code} ALERTS {len(features)}"
        except Exception:
            return f"{code} ALERTS n/a"

    def _fetch_nfl_score_brief(self):
        payload = self._fetch_url_text("https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard", timeout=3.0)
        if not payload:
            return "NFL n/a"
        try:
            data = json.loads(payload)
            events = data.get("events", [])
            if not events:
                return "NFL no games listed"
            comp = (events[0].get("competitions") or [{}])[0]
            teams = comp.get("competitors") or []
            if len(teams) < 2:
                return "NFL update pending"
            home = teams[0]
            away = teams[1]
            home_abbr = ((home.get("team") or {}).get("abbreviation") or "HOME").upper()
            away_abbr = ((away.get("team") or {}).get("abbreviation") or "AWAY").upper()
            home_score = str(home.get("score") or "0")
            away_score = str(away.get("score") or "0")
            status = ((comp.get("status") or {}).get("type") or {}).get("shortDetail") or ""
            status = self._clip_ticker_text(status, max_len=24)
            detail = f" {status}" if status else ""
            return f"NFL {away_abbr} {away_score}-{home_score} {home_abbr}{detail}"
        except Exception:
            return "NFL n/a"

    def _refresh_external_ticker_cache(self):
        settings = dict(self.ticker_feed_settings or self.load_ticker_feed_settings())
        self.ticker_feed_settings = settings
        segments = []

        weather_location = str(settings.get("weather_location") or "Portland,OR").strip() or "Portland,OR"
        alert_area = str(settings.get("alert_area") or "OR").strip().upper() or "OR"
        local_news_rss_url = str(settings.get("local_news_rss_url") or "https://www.opb.org/feeds/news/").strip()

        if settings.get("weather_or", True):
            weather_line = self._fetch_url_text(f"https://wttr.in/{quote(weather_location)}?format=3", timeout=2.5)
            if weather_line:
                segments.append(f"WX {self._clip_ticker_text(weather_line, max_len=72)}")
            else:
                segments.append(f"WX {weather_location} n/a")

        if settings.get("or_alerts", True):
            segments.append(self._fetch_area_alert_count(alert_area))
        if settings.get("nfl_scores", True):
            segments.append(self._fetch_nfl_score_brief())

        if settings.get("or_news", True):
            local_headline = self._fetch_first_rss_title(local_news_rss_url)
            segments.append(f"LOCAL {local_headline}" if local_headline else "LOCAL news n/a")

        if settings.get("us_news", True):
            nation_headline = self._fetch_first_rss_title("https://feeds.npr.org/1003/rss.xml")
            segments.append(f"US {nation_headline}" if nation_headline else "US news n/a")

        if settings.get("world_news", True):
            world_headline = self._fetch_first_rss_title("https://feeds.bbci.co.uk/news/world/rss.xml")
            segments.append(f"WORLD {world_headline}" if world_headline else "WORLD news n/a")

        self._header_external_segments = [self._clip_ticker_text(seg, max_len=100) for seg in segments if str(seg).strip()]
        if not self._header_external_segments:
            self._header_external_segments = ["LOCAL FEEDS STANDBY"]
        self._header_external_index = 0
        self._header_external_last_refresh_at = time.time()

        self._header_external_refresh_after_id = self.root.after(600000, self._refresh_external_ticker_cache)

    def _next_external_ticker_segment(self):
        if not self._header_external_segments:
            return "LOCAL FEEDS STANDBY"
        idx = self._header_external_index % len(self._header_external_segments)
        segment = self._header_external_segments[idx]
        self._header_external_index += 1
        return segment

    def _build_header_ticker_message(self):
        """Build ticker showing only external news feeds, cycling through segments."""
        external_segment = self._next_external_ticker_segment()
        return f"  ◆ {external_segment}  ◆  "

    def _refresh_header_ticker(self):
        if self._header_ticker_var is None:
            return
        self._header_ticker_scroll_text = self._build_header_ticker_message() + "   "
        self._header_ticker_var.set(self._header_ticker_scroll_text)
        if self._header_temp_var is not None:
            self._header_temp_var.set(self._format_system_temp())
        self._header_ticker_refresh_after_id = self.root.after(15000, self._refresh_header_ticker)

    def _tick_header_ticker(self):
        if self._header_ticker_var is None:
            return
        text = self._header_ticker_scroll_text or self._build_header_ticker_message() + "   "
        if len(text) > 1:
            text = text[1:] + text[0]
        self._header_ticker_scroll_text = text
        self._header_ticker_var.set(text)
        tick_ms = ZERO_HEADER_TICK_MS if self.is_performance_mode() else 600
        self._header_ticker_after_id = self.root.after(tick_ms, self._tick_header_ticker)

    def start_header_ticker(self):
        if self._header_ticker_var is None:
            return
        if self.is_zero_profile():
            # Zero profile: use a lightweight local ticker and avoid external feed refresh overhead.
            self._header_ticker_scroll_text = f"  ◆ {COMPANY_NAME.upper()} READY  ◆  "
            self._header_ticker_var.set(self._header_ticker_scroll_text)
            if self._header_temp_var is not None:
                self._header_temp_var.set(self._format_system_temp())
            self._tick_header_ticker()
            return

        # Reuse cached external feed segments for fast screen transitions.
        # Refresh only when cache is empty/stubbed or older than 10 minutes.
        cache_age = 0.0
        if self._header_external_last_refresh_at > 0:
            cache_age = time.time() - self._header_external_last_refresh_at
        cache_ready = bool(self._header_external_segments) and self._header_external_segments != ["LOCAL FEEDS STANDBY"]

        if not cache_ready or cache_age >= 600:
            self._refresh_external_ticker_cache()
        else:
            self._header_external_refresh_after_id = self.root.after(600000, self._refresh_external_ticker_cache)

        self._refresh_header_ticker()
        self._tick_header_ticker()

    def build_standard_action_header(self, parent, title_text="", show_return=True, show_logout=True):
        """Build a consistent top navigation header used across operational screens."""
        _ = show_return
        top_panel = tk.Frame(parent, bg="#13223a", highlightthickness=2, highlightbackground="#5fa8d3")
        top_panel.pack(fill="x", padx=16, pady=(10, 8))

        row = tk.Frame(top_panel, bg="#13223a")
        row.pack(fill="x", padx=14, pady=8)

        nav_frame = tk.Frame(row, bg="#13223a")
        nav_frame.pack(side="left", anchor="w")

        if self.is_zero_profile():
            nav_actions = [
                ("CALL",  self.open_incoming_call_popup,              "#c0392b", "#e74c3c"),
                ("TASKS", self.show_tasks_record_maintenance_chooser, "#7d3c98", "#9b59b6"),
                ("MONEY", self.show_money_workspace_screen,           "#1e8449", "#27ae60"),
                ("WEB",   self.handle_web_button_action,              "#148f77", "#1abc9c"),
            ]
        else:
            nav_actions = [
                ("CALL",  self.open_incoming_call_popup,              "#c0392b", "#e74c3c"),
                ("TASKS", self.show_tasks_record_maintenance_chooser, "#7d3c98", "#9b59b6"),
                ("MONEY", self.show_money_workspace_screen,           "#1e8449", "#27ae60"),
                ("TIME",  self.show_office_time_ledger_screen,        "#6c3483", "#8e44ad"),
                ("NOTES", self.launch_featherpad_notes,               "#b7600e", "#d35400"),
                ("WEB",   self.handle_web_button_action,              "#148f77", "#1abc9c"),
            ]

        for label, cmd, bg, hover in nav_actions + self.get_extra_nav_actions():
            tk.Button(
                nav_frame,
                text=label,
                command=cmd,
                bg=bg,
                fg="white",
                relief="flat",
                font=("Helvetica", 9, "bold"),
                padx=10,
                pady=4,
                cursor="hand2",
                activebackground=hover,
                activeforeground="white",
            ).pack(side="left", padx=(0, 6))

        right_wrap = tk.Frame(row, bg="#13223a")
        right_wrap.pack(side="right", anchor="e")
        self.add_logo_to_frame(right_wrap, bg="#13223a", padx=(0, 0), pady=0)

        is_command_center = (self.current_screen_id == "THREE_ZONE_COMMAND_SCREEN")
        if is_command_center and show_logout:
            action_text = "LOGOUT"
            action_command = self.logout
        else:
            action_text = "COMMAND CENTER"
            action_command = self.show_appointment_scheduler

        tk.Button(
            right_wrap,
            text=action_text,
            command=action_command,
            bg="#1e8449",
            fg="white",
            relief="flat",
            font=("Helvetica", 9, "bold"),
            padx=10,
            pady=4,
            cursor="hand2",
            activebackground="#27ae60",
            activeforeground="white",
        ).pack(side="right", padx=(8, 0))

        if title_text:
            tk.Label(
                row,
                text=str(title_text),
                fg="#f4c26b",
                bg="#13223a",
                font=("Helvetica", 13, "bold"),
            ).pack(side="right", padx=(0, 12))

        status_strip = tk.Frame(top_panel, bg="#0b1629", height=20)
        status_strip.pack(fill="x", padx=8, pady=(0, 6))
        status_strip.pack_propagate(False)

        self._header_temp_var = tk.StringVar(value=self._format_system_temp())
        tk.Label(
            status_strip,
            textvariable=self._header_temp_var,
            bg="white",
            fg="#8ef2a0",
            font=("Courier", 9, "bold"),
            anchor="w",
            width=12,
        ).pack(side="left", padx=(8, 10))

        self._header_ticker_var = tk.StringVar(value="Initializing instrument bus...")
        tk.Label(
            status_strip,
            textvariable=self._header_ticker_var,
            bg="white",
            fg="#9bd1ff",
            font=("Courier", 9),
            anchor="w",
        ).pack(side="left", fill="x", expand=True)

        self.start_header_ticker()

        return top_panel

    def show_main_menu(self):
        self.show_default_opening_screen()

    def show_zero_command_center(self):
        # Compatibility wrapper: Zero now uses the full command center scheduler.
        self.show_appointment_scheduler()

    def show_appointment_scheduler(self):
        if not self.prepare_screen():
            return
        self.current_screen_id = "THREE_ZONE_COMMAND_SCREEN"

        main_frame = tk.Frame(self.root, bg="#0e1726")
        main_frame.pack(expand=True, fill="both")
        self.build_standard_action_header(
            main_frame,
            title_text=self.get_assistant_banner_title(),
            show_return=False,
            show_logout=True,
        )

        # ========== ZONE 1 AND ZONE 2 (Vertical Stack - Full Width) ==========
        zones_12_container = tk.Frame(main_frame, bg="#0e1726")
        zones_12_container.pack(fill="x", expand=False, padx=16, pady=(0, 6))

        # ZONE 1: Schedule Control (Top Panel)
        self.ensure_daily_planning_tables()

        
        self.quick_people_selection = []
        self.scheduler_selected_item_id = None
        zone1_frame = tk.LabelFrame(
            zones_12_container, text="Zone 1 | Schedule Appointments, Meetings, Tasks", bg="#0a1220", fg="#88b8de",
            font=("Helvetica", 12, "bold"), labelanchor="n"
        )
        zone1_frame.pack(fill="x", expand=False, pady=(0, 6))

        tk.Label(
            zone1_frame,
            text="Add New Meeting / Appointment",
            bg="#0a1220",
            fg="black",
            font=("Helvetica", 10, "bold"),
        ).pack(anchor="w", padx=12, pady=(10, 6))

        scheduler_row = tk.Frame(zone1_frame, bg="#0a1220")
        scheduler_row.pack(fill="x", padx=10, pady=2)

        tk.Label(scheduler_row, text="Type:", bg="#0a1220", fg="#9bd1ff", font=("Helvetica", 10)).pack(side="left", padx=(0, 4))
        scheduler_type_values = [str(v).strip() for v in self.get_scheduler_type_options() if str(v).strip()]
        if not scheduler_type_values:
            scheduler_type_values = ["Appointment", "Meeting", "Task"]
        self.quick_type_var = tk.StringVar(value=scheduler_type_values[0])
        type_menu = tk.OptionMenu(
            scheduler_row,
            self.quick_type_var,
            *scheduler_type_values,
            command=lambda _value: self.on_scheduler_type_change(),
        )
        type_menu.config(bg="white", fg="black", activebackground="#1f5f8b", activeforeground="white", relief="flat", highlightthickness=0, width=10, padx=2, pady=1)
        type_menu["menu"].config(bg="white", fg="black", activebackground="#1f5f8b", activeforeground="white")
        type_menu.pack(side="left", padx=(0, 8))

        # Initialize time var before Calendar button args are evaluated.
        self.quick_time_var = tk.StringVar(value="09:00")

        tk.Label(scheduler_row, text="Date:", bg="#0a1220", fg="#9bd1ff", font=("Helvetica", 10)).pack(side="left", padx=(0, 4))
        self.quick_date_var = tk.StringVar(value=datetime.now().strftime('%Y-%m-%d'))
        tk.Entry(scheduler_row, textvariable=self.quick_date_var, bg="white", fg="black", width=10).pack(side="left")
        tk.Button(
            scheduler_row,
            text="Cal",
            command=lambda: self.open_calendar_popup(
                self.quick_date_var,
                include_time=True,
                default_time=self.quick_time_var.get(),
                title="Select Appointment Date",
                on_commit=lambda selected_date, selected_time: (self.quick_date_var.set(selected_date), self.quick_time_var.set(selected_time)),
            ),
            bg="#1f5f8b",
            fg="white",
            relief="flat",
            padx=4,
            pady=2,
        ).pack(side="left", padx=(4, 8))

        tk.Label(scheduler_row, text="Time:", bg="#0a1220", fg="#9bd1ff", font=("Helvetica", 10)).pack(side="left", padx=(0, 4))
        tk.Entry(scheduler_row, textvariable=self.quick_time_var, bg="white", fg="black", width=5).pack(side="left")
        tk.Button(
            scheduler_row,
            text="24h",
            command=lambda: self.open_time_popup(self.quick_time_var, title="Select Time (24 Hour)"),
            bg="#1f5f8b",
            fg="white",
            relief="flat",
            padx=4,
            pady=2,
        ).pack(side="left", padx=(4, 8))

        tk.Label(scheduler_row, text="End:", bg="#0a1220", fg="#9bd1ff", font=("Helvetica", 10)).pack(side="left", padx=(0, 4))
        self.quick_end_time_var = tk.StringVar(value="10:00")
        tk.Entry(scheduler_row, textvariable=self.quick_end_time_var, bg="white", fg="black", width=5).pack(side="left")
        tk.Button(
            scheduler_row,
            text="24h",
            command=lambda: self.open_time_popup(self.quick_end_time_var, title="Select End Time (24 Hour)"),
            bg="#1f5f8b",
            fg="white",
            relief="flat",
            padx=4,
            pady=2,
        ).pack(side="left", padx=(4, 8))

        tk.Label(scheduler_row, text="Who:", bg="#0a1220", fg="#9bd1ff", font=("Helvetica", 10)).pack(side="left", padx=(0, 4))
        self.quick_people_summary_var = tk.StringVar(value="Required")
        self.quick_people_button = tk.Button(
            scheduler_row,
            text="Select",
            command=self.open_scheduler_people_popup,
            bg="#1f5f8b",
            fg="white",
            relief="flat",
            padx=6,
            pady=2,
        )
        self.quick_people_button.pack(side="left")
        tk.Label(scheduler_row, textvariable=self.quick_people_summary_var, bg="#0a1220", fg="#d7ecff", font=("Helvetica", 10), anchor="w").pack(side="left", fill="x", expand=True, padx=(6, 0))

        self.quick_people_hint_var = tk.StringVar(value="Who: choose one person from peo")
        tk.Label(zone1_frame, textvariable=self.quick_people_hint_var, bg="#0a1220", fg="#88b8de", font=("Helvetica", 9), anchor="w").pack(fill="x", padx=10)

        subject_frame = tk.Frame(zone1_frame, bg="#0a1220")
        subject_frame.pack(fill="x", padx=10, pady=2)
        tk.Label(subject_frame, text="Subject:", bg="#0a1220", fg="#9bd1ff", font=("Helvetica", 10)).pack(side="left", padx=(0, 4))
        self.quick_title_var = tk.StringVar()
        tk.Entry(subject_frame, textvariable=self.quick_title_var, bg="white", fg="black", width=18).pack(side="left")

        self.build_scheduler_matter_panel(zone1_frame)

        desc_frame = tk.Frame(zone1_frame, bg="#0a1220")
        desc_frame.pack(fill="x", expand=False, padx=10, pady=2)
        tk.Label(desc_frame, text="Notes:", bg="#0a1220", fg="#9bd1ff", font=("Helvetica", 10)).pack(anchor="w")
        self.quick_desc_text = tk.Text(desc_frame, bg="white", fg="black", height=1)
        self.quick_desc_text.pack(fill="x", expand=False)

        schedule_meta_frame = tk.Frame(zone1_frame, bg="#0a1220")
        schedule_meta_frame.pack(fill="x", padx=10, pady=2)
        tk.Label(schedule_meta_frame, text="Repeat:", bg="#0a1220", fg="#9bd1ff", font=("Helvetica", 10)).pack(side="left", padx=(0, 4))
        self.quick_recurrence_var = tk.StringVar(value="None")
        recurrence_menu = tk.OptionMenu(
            schedule_meta_frame,
            self.quick_recurrence_var,
            *self.get_scheduler_recurrence_options(),
        )
        recurrence_menu.config(bg="white", fg="black", activebackground="#1f5f8b", activeforeground="white", relief="flat", highlightthickness=0, width=9, padx=2, pady=1)
        recurrence_menu["menu"].config(bg="white", fg="black", activebackground="#1f5f8b", activeforeground="white")
        recurrence_menu.pack(side="left")

        tk.Label(schedule_meta_frame, text="Remind:", bg="#0a1220", fg="#9bd1ff", font=("Helvetica", 10)).pack(side="left", padx=(12, 4))
        self.quick_reminder_var = tk.StringVar(value="15 min")
        reminder_menu = tk.OptionMenu(
            schedule_meta_frame,
            self.quick_reminder_var,
            *self.get_scheduler_reminder_options(),
        )
        reminder_menu.config(bg="white", fg="black", activebackground="#1f5f8b", activeforeground="white", relief="flat", highlightthickness=0, width=8, padx=2, pady=1)
        reminder_menu["menu"].config(bg="white", fg="black", activebackground="#1f5f8b", activeforeground="white")
        reminder_menu.pack(side="left")

        tk.Label(schedule_meta_frame, text="Status:", bg="#0a1220", fg="#9bd1ff", font=("Helvetica", 10)).pack(side="left", padx=(12, 4))
        self.quick_status_var = tk.StringVar(value="Open")
        status_menu = tk.OptionMenu(
            schedule_meta_frame,
            self.quick_status_var,
            "Open", "Done", "Completed", "Cancelled", "Closed",
        )
        status_menu.config(bg="white", fg="black", activebackground="#1f5f8b", activeforeground="white", relief="flat", highlightthickness=0, width=9, padx=2, pady=1)
        status_menu["menu"].config(bg="white", fg="black", activebackground="#1f5f8b", activeforeground="white")
        status_menu.pack(side="left")

        action_frame = tk.Frame(zone1_frame, bg="#0a1220")
        action_frame.pack(fill="x", padx=10, pady=(3, 8))
        self.scheduler_submit_button = tk.Button(
            action_frame,
            text="ADD ITEM",
            command=self.quick_add_planning_item,
            bg="#f7a63a",
            fg="#111827",
            relief="flat",
            font=("Helvetica", 10, "bold"),
            padx=12,
            pady=4,
        )
        self.scheduler_submit_button.pack(side="left", padx=(0, 6))
        tk.Button(
            action_frame,
            text="REFRESH",
            command=self.refresh_daily_command_center,
            bg="#0ea5e9",
            fg="white",
            relief="flat",
            font=("Helvetica", 10, "bold"),
            padx=12,
            pady=4,
        ).pack(side="left")

        self.planner_alert_var = tk.StringVar(value="Alerts: checking...")
        tk.Label(
            zone1_frame,
            textvariable=self.planner_alert_var,
            bg="#0a1220",
            fg="#f7c873",
            font=("Helvetica", 9, "bold"),
            anchor="w",
        ).pack(fill="x", padx=10, pady=(0, 6))

        # ZONE 2: Today's Appointments (Bottom Panel)
        zone2_frame = tk.LabelFrame(
            zones_12_container, text="Zone 2 | Day's Agenda", bg="#0a1220", fg="#88b8de",
            font=("Helvetica", 12, "bold"), labelanchor="n"
        )
        zone2_frame.pack(fill="x", expand=False)
        zone2_frame.configure(height=130)
        zone2_frame.pack_propagate(False)

        tree_wrap = tk.Frame(zone2_frame, bg="#0a1220")
        tree_wrap.pack(fill="both", expand=True, padx=10, pady=10)

        scheduler_style = ttk.Style()
        scheduler_style.configure("Scheduler.Treeview", font=("Helvetica", 10), rowheight=24)
        scheduler_style.configure("Scheduler.Treeview.Heading", font=("Helvetica", 10, "bold"))
        self.daily_queue_tree = ttk.Treeview(
            tree_wrap,
            columns=("ID", "Type", "Title", "Start", "End", "Status"),
            height=4,
            show="headings",
            style="Scheduler.Treeview",
        )
        self.daily_queue_tree.column("ID", width=35, minwidth=30, anchor="center", stretch=False)
        self.daily_queue_tree.column("Type", width=85, minwidth=70, anchor="center", stretch=False)
        self.daily_queue_tree.column("Title", width=180, minwidth=120, anchor="w", stretch=True)
        self.daily_queue_tree.column("Start", width=70, minwidth=60, anchor="center", stretch=False)
        self.daily_queue_tree.column("End", width=70, minwidth=60, anchor="center", stretch=False)
        self.daily_queue_tree.column("Status", width=80, minwidth=70, anchor="center", stretch=False)

        for col in ("ID", "Type", "Title", "Start", "End", "Status"):
            self.daily_queue_tree.heading(col, text=col)

        self.daily_queue_tree.pack(fill="both", expand=True)
        vscroll = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.daily_queue_tree.yview)
        vscroll.pack(side="right", fill="y")
        hscroll = ttk.Scrollbar(tree_wrap, orient="horizontal", command=self.daily_queue_tree.xview)
        hscroll.pack(side="bottom", fill="x")
        self.daily_queue_tree.configure(yscrollcommand=vscroll.set, xscrollcommand=hscroll.set)
        self.daily_queue_tree.bind("<<TreeviewSelect>>", self.on_daily_queue_select)

        # Zone 3 (Other Appointments) UI and logic removed

        # ========== BOTTOM ACTION BAR ==========
        bottom = tk.Frame(main_frame, bg="#0e1726")
        bottom.pack(fill="x", padx=16, pady=(0, 10))
        tk.Button(
            bottom, text="RECORD MAINTENANCE", command=self.show_record_maintenance,
            bg="#1f5f8b", fg="white", relief="flat", font=("Helvetica", 10, "bold"), padx=12, pady=5
        ).pack(side="left", padx=(0, 6))
        for label, cmd, bg in self.get_command_center_slice_buttons():
            tk.Button(
                bottom, text=label, command=cmd,
                bg=bg, fg="white", relief="flat",
                font=("Helvetica", 10, "bold"), padx=12, pady=5,
            ).pack(side="left", padx=(0, 6))
        tk.Button(
            bottom, text="LOGOUT", command=self.logout,
            bg="#c0392b", fg="white", relief="flat", font=("Helvetica", 10, "bold"), padx=12, pady=5
        ).pack(side="right")

        self.refresh_daily_command_center()
        self.refresh_planner_alerts()
        self.on_scheduler_type_change()

    def quick_add_planning_item(self):
        """Add a new planning item from the quick-add form."""
        try:
            if not self.ensure_daily_planning_tables():
                return
            item_type = self.quick_type_var.get().strip() or "Appointment"
            selected_date = self.quick_date_var.get().strip()
            selected_time = self.quick_time_var.get().strip()
            selected_end_time = self.quick_end_time_var.get().strip()
            selected_people = list(getattr(self, "quick_people_selection", []))
            title = self.quick_title_var.get().strip()
            description = self.quick_desc_text.get("1.0", "end").strip()
            recurrence_type = self.quick_recurrence_var.get().strip() if hasattr(self, "quick_recurrence_var") else "None"
            reminder_minutes = self.parse_reminder_minutes(self.quick_reminder_var.get() if hasattr(self, "quick_reminder_var") else "15 min")

            if not selected_date:
                messagebox.showwarning("Missing Date", "Please choose a date.")
                return
            if not selected_time:
                messagebox.showwarning("Missing Time", "Please choose a time.")
                return
            if item_type in ("Appointment", "Meeting") and not selected_end_time:
                messagebox.showwarning("Missing End Time", f"{item_type}s require an end time.")
                return
            try:
                due_at = datetime.strptime(f"{selected_date} {selected_time}", "%Y-%m-%d %H:%M")
            except Exception:
                messagebox.showwarning("Invalid Date/Time", "Please enter date as YYYY-MM-DD and time as HH:MM in 24-hour format.")
                return
            if selected_end_time:
                try:
                    end_at = datetime.strptime(f"{selected_date} {selected_end_time}", "%Y-%m-%d %H:%M")
                except Exception:
                    messagebox.showwarning("Invalid End Time", "Please enter end time as HH:MM in 24-hour format.")
                    return
            else:
                end_at = due_at
            if end_at < due_at:
                messagebox.showwarning("Invalid End Time", "End Time must be the same as or after the start time.")
                return

            if item_type == "Appointment" and len(selected_people) != 1:
                messagebox.showwarning("Who Required", "Appointments require exactly one person in the Who field.")
                return
            if item_type == "Meeting" and not selected_people:
                messagebox.showwarning("Who Required", "Meetings require one or more people in the Who field.")
                return

            people_names = [name for _, name in selected_people]
            if not title:
                if people_names:
                    title = f"{item_type}: {', '.join(people_names)}"
                else:
                    title = item_type

            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO planning_items
                (due_at, end_at, status, item_type, title, notes, recurrence_type, reminder_minutes, created_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    due_at.strftime('%Y-%m-%d %H:%M'),
                    end_at.strftime('%Y-%m-%d %H:%M'),
                    "Open",
                    item_type,
                    title,
                    description,
                    recurrence_type,
                    reminder_minutes,
                    self.session_user or "SYSTEM",
                ),
            )
            planning_item_id = int(cursor.lastrowid or 0)
            if planning_item_id and recurrence_type != "None":
                cursor.execute(
                    "UPDATE planning_items SET recurrence_parent_id = ? WHERE id = ?",
                    (planning_item_id, planning_item_id),
                )
            if planning_item_id and selected_people:
                cursor.executemany(
                    """
                    INSERT OR IGNORE INTO planning_item_people (planning_item_id, peo_id)
                    VALUES (?, ?)
                    """,
                    [(planning_item_id, int(peo_id)) for peo_id, _name in selected_people]
                )
            conn.commit()
            cursor.close()
            conn.close()

            self.on_scheduler_appointment_saved(planning_item_id)

            self.quick_title_var.set("")
            self.quick_desc_text.delete("1.0", "end")
            self.quick_date_var.set(datetime.now().strftime('%Y-%m-%d'))
            self.quick_time_var.set("09:00")
            self.quick_end_time_var.set("10:00")
            self.quick_type_var.set("Appointment")
            self.quick_recurrence_var.set("None")
            self.quick_reminder_var.set("15 min")
            self.quick_people_selection = []
            self.on_scheduler_type_change()
            messagebox.showinfo("Success", f"Added {item_type}: {title}")
            self.refresh_daily_command_center()
        except Exception as e:
            messagebox.showerror("Error", f"Failed to add item: {e}")

    def clear_scheduler_form(self):
        self.scheduler_selected_item_id = None
        self.quick_type_var.set((self.get_scheduler_type_options()[0] if self.get_scheduler_type_options() else "Appointment"))
        self.quick_date_var.set(datetime.now().strftime('%Y-%m-%d'))
        self.quick_time_var.set("09:00")
        self.quick_end_time_var.set("10:00")
        self.quick_title_var.set("")
        self.quick_desc_text.delete("1.0", "end")
        if hasattr(self, "quick_recurrence_var"):
            self.quick_recurrence_var.set("None")
        if hasattr(self, "quick_reminder_var"):
            self.quick_reminder_var.set("15 min")
        self.quick_people_selection = []
        self.on_scheduler_type_change()
        # Zone 3: removed zone3_details_text logic
        if hasattr(self, "scheduler_submit_button"):
            self.scheduler_submit_button.config(text="ADD ITEM", command=self.quick_add_planning_item)

    def _get_selected_planning_item_people(self, planning_item_id):
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT peo.peo_id, peo.name
                FROM planning_item_people pip
                JOIN peo ON peo.peo_id = pip.peo_id
                WHERE pip.planning_item_id = ?
                ORDER BY peo.name COLLATE NOCASE ASC, peo.peo_id ASC
                """,
                (planning_item_id,)
            )
            rows = [(int(row[0]), str(row[1]).strip()) for row in cursor.fetchall() if str(row[1] or "").strip()]
            cursor.close()
            conn.close()
            return rows
        except Exception as e:
            self.log_error(f"_get_selected_planning_item_people: {e}")
            return []

    def load_planning_item_into_form(self, planning_item_id):
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, item_type, title, due_at, end_at, COALESCE(notes, ''), status,
                       COALESCE(recurrence_type, 'None'), COALESCE(reminder_minutes, 15),
                       COALESCE(status, 'Open')
                FROM planning_items
                WHERE id = ?
                """,
                (planning_item_id,)
            )
            row = cursor.fetchone()
            cursor.close()
            conn.close()
            if not row:
                return False

            due_text = str(row[3] or "")
            end_text = str(row[4] or "")
            try:
                due_dt = datetime.strptime(due_text, "%Y-%m-%d %H:%M")
            except Exception:
                due_dt = datetime.now()
            try:
                end_dt = datetime.strptime(end_text, "%Y-%m-%d %H:%M") if end_text else due_dt
            except Exception:
                end_dt = due_dt

            self.scheduler_selected_item_id = int(row[0])
            self.quick_type_var.set(str(row[1] or "Appointment"))
            self.quick_title_var.set(str(row[2] or ""))
            self.quick_date_var.set(due_dt.strftime('%Y-%m-%d'))
            self.quick_time_var.set(due_dt.strftime('%H:%M'))
            self.quick_end_time_var.set(end_dt.strftime('%H:%M'))
            self.quick_desc_text.delete("1.0", "end")
            self.quick_desc_text.insert("1.0", str(row[5] or ""))
            if hasattr(self, "quick_recurrence_var"):
                self.quick_recurrence_var.set(str(row[7] or "None"))
            if hasattr(self, "quick_reminder_var"):
                self.quick_reminder_var.set(self.format_reminder_minutes(row[8]))
            if hasattr(self, "quick_status_var"):
                self.quick_status_var.set(str(row[9] or "Open"))
            self.quick_people_selection = self._get_selected_planning_item_people(self.scheduler_selected_item_id)
            self.on_scheduler_type_change()
            # Zone 3: removed zone3_details_text logic
            if hasattr(self, "scheduler_submit_button"):
                self.scheduler_submit_button.config(text="ADD ITEM", command=self.quick_add_planning_item)
            return True
        except Exception as e:
            self.log_error(f"load_planning_item_into_form: {e}")
            return False

    def update_selected_planning_item(self):
        if not self.scheduler_selected_item_id:
            messagebox.showwarning("No Selection", "Select an appointment from Zone 3 first.")
            return
        try:
            if not self.ensure_daily_planning_tables():
                return
            item_type = self.quick_type_var.get().strip() or "Appointment"
            selected_date = self.quick_date_var.get().strip()
            selected_time = self.quick_time_var.get().strip()
            selected_end_time = self.quick_end_time_var.get().strip()
            selected_people = list(getattr(self, "quick_people_selection", []))
            title = self.quick_title_var.get().strip()
            description = self.quick_desc_text.get("1.0", "end").strip()
            recurrence_type = self.quick_recurrence_var.get().strip() if hasattr(self, "quick_recurrence_var") else "None"
            reminder_minutes = self.parse_reminder_minutes(self.quick_reminder_var.get() if hasattr(self, "quick_reminder_var") else "15 min")
            item_status = self.quick_status_var.get().strip() if hasattr(self, "quick_status_var") else "Open"

            if not selected_date:
                messagebox.showwarning("Missing Date", "Please choose a date.")
                return
            if not selected_time:
                messagebox.showwarning("Missing Time", "Please choose a time.")
                return
            if item_type in ("Appointment", "Meeting") and not selected_end_time:
                messagebox.showwarning("Missing End Time", f"{item_type}s require an end time.")
                return
            try:
                due_at = datetime.strptime(f"{selected_date} {selected_time}", "%Y-%m-%d %H:%M")
            except Exception:
                messagebox.showwarning("Invalid Date/Time", "Please enter date as YYYY-MM-DD and time as HH:MM in 24-hour format.")
                return
            try:
                end_at = datetime.strptime(f"{selected_date} {selected_end_time}", "%Y-%m-%d %H:%M") if selected_end_time else due_at
            except Exception:
                messagebox.showwarning("Invalid End Time", "Please enter end time as HH:MM in 24-hour format.")
                return
            if end_at < due_at:
                messagebox.showwarning("Invalid End Time", "End Time must be the same as or after the start time.")
                return
            if item_type == "Appointment" and len(selected_people) != 1:
                messagebox.showwarning("Who Required", "Appointments require exactly one person in the Who field.")
                return
            if item_type == "Meeting" and not selected_people:
                messagebox.showwarning("Who Required", "Meetings require one or more people in the Who field.")
                return
            people_names = [name for _, name in selected_people]
            if not title:
                title = f"{item_type}: {', '.join(people_names)}" if people_names else item_type

            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE planning_items
                SET item_type = ?, title = ?, due_at = ?, end_at = ?, notes = ?,
                    recurrence_type = ?, reminder_minutes = ?, status = ?,
                    completed_at = CASE WHEN ? IN ('Done', 'Completed') THEN COALESCE(completed_at, datetime('now', 'localtime')) ELSE completed_at END,
                    recurrence_parent_id = CASE
                        WHEN ? <> 'None' THEN COALESCE(recurrence_parent_id, id)
                        ELSE NULL
                    END,
                    created_by = COALESCE(created_by, ?)
                WHERE id = ?
                """,
                (
                    item_type,
                    title,
                    due_at.strftime('%Y-%m-%d %H:%M'),
                    end_at.strftime('%Y-%m-%d %H:%M'),
                    description,
                    recurrence_type,
                    reminder_minutes,
                    item_status,
                    item_status,
                    recurrence_type,
                    self.session_user or "SYSTEM",
                    self.scheduler_selected_item_id,
                ),
            )
            cursor.execute("DELETE FROM planning_item_people WHERE planning_item_id = ?", (self.scheduler_selected_item_id,))
            if selected_people:
                cursor.executemany(
                    "INSERT OR IGNORE INTO planning_item_people (planning_item_id, peo_id) VALUES (?, ?)",
                    [(self.scheduler_selected_item_id, int(peo_id)) for peo_id, _name in selected_people],
                )
            conn.commit()
            cursor.close()
            conn.close()
            saved_item_id = int(self.scheduler_selected_item_id or 0)
            self.refresh_daily_command_center()
            self.clear_scheduler_form()
            target_tree = self.daily_queue_tree if due_at.date() == datetime.now().date() else self.other_queue_tree
            if saved_item_id and target_tree is not None:
                try:
                    target_iid = str(saved_item_id)
                    if target_iid in target_tree.get_children():
                        target_tree.selection_set(target_iid)
                        target_tree.see(target_iid)
                except Exception:
                    pass
            messagebox.showinfo("Saved", f"Saved {item_type}: {title}")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to update item: {e}")

    def delete_selected_planning_item(self):
        if not self.scheduler_selected_item_id:
            messagebox.showwarning("No Selection", "Select an appointment from Zone 3 first.")
            return
        if not messagebox.askyesno("Delete Appointment", "Delete the selected appointment? This cannot be undone."):
            return
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute("DELETE FROM planning_item_people WHERE planning_item_id = ?", (self.scheduler_selected_item_id,))
            cursor.execute("DELETE FROM planning_items WHERE id = ?", (self.scheduler_selected_item_id,))
            conn.commit()
            cursor.close()
            conn.close()
            self.clear_scheduler_form()
            self.refresh_daily_command_center()
            messagebox.showinfo("Deleted", "Appointment deleted.")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to delete item: {e}")

    def refresh_daily_command_center(self):
        """Refresh the daily appointments treeview."""
        try:
            if not hasattr(self, 'daily_queue_tree'):
                return
            if not self.ensure_daily_planning_tables():
                return
            self.ensure_recurring_planning_rollforward()
            for item in self.daily_queue_tree.get_children():
                self.daily_queue_tree.delete(item)

            owner = self.session_user or "SYSTEM"
            today = datetime.now().date()
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, item_type, title, due_at, COALESCE(end_at, due_at) AS end_at, status
                FROM planning_items
                WHERE date(due_at) = ?
                  AND COALESCE(created_by, 'SYSTEM') = ?
                ORDER BY due_at ASC, id ASC
                """,
                (today.strftime('%Y-%m-%d'), owner),
            )
            rows = cursor.fetchall()
            cursor.close()
            conn.close()

            for row in rows:
                due_text = str(row[3] or "")
                end_text = str(row[4] or "")
                if len(due_text) >= 16:
                    due_text = due_text[11:16]
                if len(end_text) >= 16:
                    end_text = end_text[11:16]
                row_tag = f"sched_{len(self.daily_queue_tree.get_children()) % 2}"
                self.daily_queue_tree.insert(
                    '', 'end',
                    iid=str(row[0]),
                    values=(row[0], row[1], row[2], due_text, end_text, row[5]),
                    tags=(row_tag,)
                )

            if hasattr(self, 'other_queue_tree'):
                for item in self.other_queue_tree.get_children():
                    self.other_queue_tree.delete(item)
                other_conn = self._db()
                cursor = other_conn.cursor()
                cursor.execute(
                    """
                    SELECT p.id, p.item_type, p.title, p.due_at, COALESCE(p.end_at, p.due_at) AS end_at, p.status,
                           COALESCE(GROUP_CONCAT(peo.name, ', '), '') AS who_text
                    FROM planning_items p
                    LEFT JOIN planning_item_people pip ON pip.planning_item_id = p.id
                    LEFT JOIN peo ON peo.peo_id = pip.peo_id
                    WHERE date(p.due_at) <> ?
                      AND COALESCE(p.created_by, 'SYSTEM') = ?
                    GROUP BY p.id
                    ORDER BY p.due_at ASC, p.id ASC
                    """,
                    (today.strftime('%Y-%m-%d'), owner),
                )
                other_rows = cursor.fetchall()
                cursor.close()
                other_conn.close()
                for row in other_rows:
                    due_value = str(row[3] or "").strip()
                    end_value = str(row[4] or "").strip()
                    due_date = ""
                    due_time = ""
                    end_time = ""

                    if len(due_value) >= 16:
                        due_date = due_value[:10]
                        due_time = due_value[11:16]
                    elif len(due_value) >= 10:
                        due_date = due_value[:10]
                        due_time = due_value[10:].strip()[:5]

                    if len(end_value) >= 16:
                        end_time = end_value[11:16]
                    elif len(end_value) >= 5:
                        end_time = end_value[:5]

                    row_tag = f"sched_{len(self.other_queue_tree.get_children()) % 2}"
                    self.other_queue_tree.insert(
                        '', 'end',
                        iid=str(row[0]),
                        values=(row[0], due_date, due_time, end_time, row[1], row[2], row[6], row[5]),
                        tags=(row_tag,)
                    )
            self.daily_queue_tree.tag_configure("sched_0", background="#eef7ee")
            self.daily_queue_tree.tag_configure("sched_1", background="#ffffff")
            self.other_queue_tree.tag_configure("sched_0", background="#eef7ee")
            self.other_queue_tree.tag_configure("sched_1", background="#ffffff")
            if self.planner_alert_var is not None:
                self.planner_alert_var.set(self.get_planning_alert_summary())
            self.on_daily_queue_select()
        except Exception as e:
            self.log_error(f"refresh_daily_command_center: {e}")

    def on_other_queue_select(self, _event=None):
        if not hasattr(self, 'other_queue_tree'):
            return
        selection = self.other_queue_tree.selection()
        if not selection:
            return
        self.load_planning_item_into_form(selection[0])

    def on_daily_queue_select(self, _event=None):
        # Zone 3: removed on_daily_queue_select logic for zone3_details_text
        pass

    def _update_dashboard_timer(self):
        """Update the login time display every second."""
        try:
            if hasattr(self, 'dashboard_time_label') and self.login_time:
                elapsed = datetime.now() - self.login_time
                hours, remainder = divmod(int(elapsed.total_seconds()), 3600)
                minutes, seconds = divmod(remainder, 60)
                time_str = f"{hours}h {minutes:02d}m {seconds:02d}s"
                self.dashboard_time_label.config(text=f"Logged in: {time_str}")
        except Exception:
            pass
        
        # Schedule next update in 1 second
        if hasattr(self, '_dashboard_timer_id'):
            try:
                self.root.after_cancel(self._dashboard_timer_id)
            except Exception:
                pass
        self._dashboard_timer_id = self.root.after(1000, self._update_dashboard_timer)
    def enter_door(self, door_name):
        self.current_door = door_name
        for widget in self.root.winfo_children():
            widget.destroy()
        self.show_door_screen()

    def get_sqlite_db_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "pi_assistant.db")

    def ensure_sqlite_record_maintenance_schema(self):
        """Ensure the SQLite DB and core maintenance tables exist."""
        if getattr(self, "_sqlite_schema_ready", False):
            if self.table_exists("qualifiers") and self.table_exists("peo") and self.table_exists("pla") and self.table_exists("ite") and self.table_exists("job"):
                return True
            self._sqlite_schema_ready = False

        conn = None
        cursor = None
        try:
            conn = self._connect_sqlite(timeout=SQLITE_TIMEOUT_SECONDS, busy_timeout_ms=SQLITE_BUSY_TIMEOUT_MS)
            cursor = conn.cursor()

            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS state (
                    state_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT UNIQUE NOT NULL
                )
                """
            )

            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS qualifiers (
                    qualifier_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    parent_table TEXT NOT NULL,
                    qualifier_kind TEXT NOT NULL,
                    qualifier_text TEXT NOT NULL,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1
                )
                """
            )
            cursor.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_qualifiers_unique
                ON qualifiers(parent_table, qualifier_kind, qualifier_text)
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS notes_ledger (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    note_title TEXT NOT NULL,
                    note_type_id INTEGER,
                    note_body TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
                )
                """
            )
            cursor.execute("PRAGMA table_info(notes_ledger)")
            nl_cols = {str(row[1] or "").strip().lower() for row in cursor.fetchall()}
            if "note_type_id" not in nl_cols:
                cursor.execute("ALTER TABLE notes_ledger ADD COLUMN note_type_id INTEGER")
            if "updated_at" not in nl_cols:
                cursor.execute("ALTER TABLE notes_ledger ADD COLUMN updated_at TEXT")
                cursor.execute(
                    """
                    UPDATE notes_ledger
                    SET updated_at = COALESCE(updated_at, created_at, datetime('now', 'localtime'))
                    """
                )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_notes_ledger_created_at
                ON notes_ledger(created_at)
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_notes_ledger_type
                ON notes_ledger(note_type_id)
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_notes_ledger_updated_at
                ON notes_ledger(updated_at)
                """
            )

            state_values = [
                "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
                "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
                "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
                "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
                "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
            ]

            for parent_name in ("peo", "pla"):
                cursor.executemany(
                    """
                    INSERT OR IGNORE INTO qualifiers (parent_table, qualifier_kind, qualifier_text)
                    VALUES (?, 'State', ?)
                    """,
                    [(parent_name, abbr) for abbr in state_values]
                )
            cursor.executemany(
                "INSERT OR IGNORE INTO state (code) VALUES (?)",
                [(abbr,) for abbr in state_values]
            )

            starter_qualifiers = [
                ("peo", "Type", ["Employee", "Client", "Vendor", "Prospect"]),
                ("peo", "Category", ["Internal", "External", "Field"]),
                ("pla", "Type", ["Office", "Jobsite", "Warehouse"]),
                ("pla", "Category", ["Commercial", "Residential", "Industrial"]),
                ("ite", "Type", ["Equipment", "Material", "Consumable"]),
                ("ite", "Category", ["Hand Tool", "Power Tool", "Accessory"]),
                ("notes_ledger", "Type", ["General", "Record", "Call", "Email", "Task"]),
            ]
            for parent_name, qualifier_kind, values in starter_qualifiers:
                # Seed defaults only when this qualifier bucket is empty.
                # This prevents deleted defaults from being recreated on every app startup.
                cursor.execute(
                    """
                    SELECT COUNT(*)
                    FROM qualifiers
                    WHERE parent_table = ? AND qualifier_kind = ?
                    """,
                    (parent_name, qualifier_kind)
                )
                bucket_count = int((cursor.fetchone() or (0,))[0] or 0)
                if bucket_count == 0:
                    cursor.executemany(
                        """
                        INSERT OR IGNORE INTO qualifiers (parent_table, qualifier_kind, qualifier_text)
                        VALUES (?, ?, ?)
                        """,
                        [(parent_name, qualifier_kind, value) for value in values]
                    )

            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS peo (
                    peo_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_user_id TEXT,
                    peo_type_id INTEGER REFERENCES qualifiers(qualifier_id),
                    peo_cat_id INTEGER REFERENCES qualifiers(qualifier_id),
                    name TEXT, initials TEXT, phone TEXT, email TEXT,
                    address TEXT, city TEXT, state VARCHAR(3), zip VARCHAR(12),
                    docs TEXT, ref_id TEXT, status TEXT, code TEXT
                )
                """
            )

            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS pla (
                    pla_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_user_id TEXT,
                    pla_type_id INTEGER REFERENCES qualifiers(qualifier_id),
                    pla_cat_id INTEGER REFERENCES qualifiers(qualifier_id),
                    name TEXT, address TEXT, city TEXT, state VARCHAR(3),
                    zip VARCHAR(12), phone TEXT, email TEXT, website TEXT,
                    docs TEXT, ref_id TEXT, status TEXT, code TEXT
                )
                """
            )

            self._migrate_peo_pla_state_zip_lengths(cursor)

            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS ite (
                    ite_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_user_id TEXT,
                    ite_type_id INTEGER REFERENCES qualifiers(qualifier_id),
                    ite_cat_id INTEGER REFERENCES qualifiers(qualifier_id),
                    name TEXT, description TEXT, sku TEXT, unit TEXT,
                    cost TEXT, price TEXT, qty TEXT,
                    docs TEXT, ref_id TEXT, status TEXT, code TEXT
                )
                """
            )

            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS job (
                    job_id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_user_id TEXT,
                    job_type_id   INTEGER REFERENCES qualifiers(qualifier_id),
                    job_cat_id    INTEGER REFERENCES qualifiers(qualifier_id),
                    peo_id        INTEGER REFERENCES peo(peo_id)
                )
                """
            )

            for parent_name, qualifier_kind, values in [
                ("job", "Type",     ["New Construction", "Renovation", "Repair",
                                     "Maintenance", "Inspection", "Consultation"]),
                ("job", "Category", ["Residential", "Commercial", "Industrial", "Government"]),
            ]:
                cursor.execute(
                    "SELECT COUNT(*) FROM qualifiers WHERE parent_table=? AND qualifier_kind=?",
                    (parent_name, qualifier_kind)
                )
                if int((cursor.fetchone() or (0,))[0] or 0) == 0:
                    cursor.executemany(
                        "INSERT OR IGNORE INTO qualifiers "
                        "(parent_table, qualifier_kind, qualifier_text) VALUES (?,?,?)",
                        [(parent_name, qualifier_kind, v) for v in values]
                    )

            for notes_table in ("peo", "pla", "ite"):
                cursor.execute(f"PRAGMA table_info({notes_table})")
                notes_cols = {str(row[1]).lower() for row in cursor.fetchall()}
                if "notes" in notes_cols:
                    cursor.execute(f"ALTER TABLE {notes_table} DROP COLUMN notes")

            owner_seed = self.get_active_owner_user()
            for scoped_table in ("peo", "pla", "ite", "job"):
                cursor.execute(f"PRAGMA table_info({scoped_table})")
                scoped_cols = {str(row[1]).lower() for row in cursor.fetchall()}
                if "owner_user_id" not in scoped_cols:
                    cursor.execute(f"ALTER TABLE {scoped_table} ADD COLUMN owner_user_id TEXT")
                cursor.execute(
                    f"UPDATE {scoped_table} SET owner_user_id = ? WHERE owner_user_id IS NULL OR TRIM(owner_user_id) = ''",
                    (owner_seed,)
                )
                cursor.execute(
                    f"CREATE INDEX IF NOT EXISTS idx_{scoped_table}_owner_user_id ON {scoped_table}(owner_user_id)"
                )

            cursor.execute("PRAGMA table_info(peo)")
            peo_cols = {str(row[1]).lower() for row in cursor.fetchall()}
            if "credit_limit" not in peo_cols:
                cursor.execute("ALTER TABLE peo ADD COLUMN credit_limit TEXT")

            # Create peo-to-CoA mapping table for financial transactions
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS peo_to_coa_mapping (
                    mapping_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_user_id TEXT NOT NULL,
                    peo_id INTEGER NOT NULL REFERENCES peo(peo_id),
                    coa_id INTEGER NOT NULL REFERENCES p_coa(id),
                    mapping_type TEXT CHECK(mapping_type IN ('Asset', 'Revenue', 'Expense', 'Liability')),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(owner_user_id, peo_id, coa_id)
                )
                """
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_peo_to_coa_peo_id ON peo_to_coa_mapping(owner_user_id, peo_id)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_peo_to_coa_coa_id ON peo_to_coa_mapping(owner_user_id, coa_id)"
            )

            # Create CoA postings table to track journal entries from money transactions
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS money_to_coa_postings (
                    posting_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_user_id TEXT NOT NULL,
                    tx_id INTEGER REFERENCES money_transactions(tx_id),
                    coa_id INTEGER REFERENCES p_coa(id),
                    debit_amount TEXT,
                    credit_amount TEXT,
                    description TEXT,
                    posting_date TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_money_to_coa_tx_id ON money_to_coa_postings(owner_user_id, tx_id)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_money_to_coa_coa_id ON money_to_coa_postings(owner_user_id, coa_id)"
            )

            conn.commit()
            self._sqlite_schema_ready = True
            return True
        except Exception as e:
            self.log_error(f"ensure_sqlite_record_maintenance_schema: {e}")
            return False
        finally:
            try:
                if cursor is not None:
                    cursor.close()
            except Exception:
                pass
            try:
                if conn is not None:
                    conn.close()
            except Exception:
                pass

    def ensure_chart_of_accounts_schema(self):
        """Create and initialize Chart of Accounts tables: p_coa, q_coa, q_coa_classes, q_status."""
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute("PRAGMA foreign_keys = OFF")

            # Create lookup tables
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS q_coa_classes (
                    q_coa_class_id INTEGER PRIMARY KEY,
                    q_coa_class_name TEXT UNIQUE NOT NULL
                )
                """
            )

            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS q_coa (
                    q_coa_id INTEGER PRIMARY KEY,
                    "Account Type" TEXT UNIQUE NOT NULL
                )
                """
            )

            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS q_status (
                    q_status_id INTEGER PRIMARY KEY,
                    q_status_name TEXT UNIQUE NOT NULL
                )
                """
            )

            # Create main Chart of Accounts table
            # Migrate old schema if type_id referenced text column instead of integer PK
            cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='p_coa'")
            existing_sql = cursor.fetchone()
            if existing_sql and 'q_coa("Account Type")' in existing_sql[0]:
                cursor.execute("DROP TABLE IF EXISTS p_coa")

            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS p_coa (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    acct_number TEXT UNIQUE NOT NULL,
                    acct_name TEXT NOT NULL,
                    class_id INTEGER REFERENCES q_coa_classes(q_coa_class_id),
                    type_id INTEGER REFERENCES q_coa(q_coa_id),
                    status_id INTEGER REFERENCES q_status(q_status_id),
                    description TEXT,
                    is_balance_sheet INTEGER DEFAULT 0,
                    normal_balance TEXT CHECK(normal_balance IN ('Debit', 'Credit')),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

            # Seed account classes
            account_classes = [
                "Asset",
                "Liability",
                "Equity",
                "Income",
                "Expense",
            ]
            for acct_class in account_classes:
                cursor.execute(
                    "INSERT OR IGNORE INTO q_coa_classes (q_coa_class_name) VALUES (?)",
                    (acct_class,)
                )

            # Seed account types
            account_types = [
                "Cash and Cash Equivalents",
                "Accounts Receivable",
                "Inventory",
                "Fixed Assets",
                "Intangible Assets",
                "Accounts Payable",
                "Accrued Expenses",
                "Short-term Debt",
                "Long-term Debt",
                "Owner Capital",
                "Retained Earnings",
                "Product Revenue",
                "Service Revenue",
                "Cost of Goods Sold",
                "Operating Expense",
                "Administrative Expense",
                "Sales & Marketing Expense",
                "Other Income",
                "Other Expense",
            ]
            for acct_type in account_types:
                cursor.execute(
                    'INSERT OR IGNORE INTO q_coa ("Account Type") VALUES (?)',
                    (acct_type,)
                )

            # Seed status values
            statuses = ["Active", "Inactive", "Archived"]
            for status in statuses:
                cursor.execute(
                    "INSERT OR IGNORE INTO q_status (q_status_name) VALUES (?)",
                    (status,)
                )

            # Seed sample Chart of Accounts with typical small business structure
            sample_accounts = [
                # Assets (1000-1999): Normal balance = Debit
                ("1010", "Cash - Operating", "Asset", "Cash and Cash Equivalents", "Active", 1, "Debit"),
                ("1020", "Cash - Savings", "Asset", "Cash and Cash Equivalents", "Active", 1, "Debit"),
                ("1030", "Money Market", "Asset", "Cash and Cash Equivalents", "Active", 1, "Debit"),
                ("1100", "Accounts Receivable", "Asset", "Accounts Receivable", "Active", 1, "Debit"),
                ("1110", "Allowance for Bad Debts", "Asset", "Accounts Receivable", "Active", 1, "Debit"),
                ("1200", "Inventory", "Asset", "Inventory", "Active", 1, "Debit"),
                ("1500", "Equipment", "Asset", "Fixed Assets", "Active", 1, "Debit"),
                ("1510", "Accumulated Depreciation - Equipment", "Asset", "Fixed Assets", "Active", 1, "Debit"),
                ("1600", "Furniture & Fixtures", "Asset", "Fixed Assets", "Active", 1, "Debit"),
                ("1610", "Accumulated Depreciation - Furniture", "Asset", "Fixed Assets", "Active", 1, "Debit"),

                # Liabilities (2000-2999): Normal balance = Credit
                ("2010", "Accounts Payable", "Liability", "Accounts Payable", "Active", 1, "Credit"),
                ("2020", "Accrued Payroll", "Liability", "Accrued Expenses", "Active", 1, "Credit"),
                ("2030", "Sales Tax Payable", "Liability", "Accrued Expenses", "Active", 1, "Credit"),
                ("2100", "Short-term Loan", "Liability", "Short-term Debt", "Active", 1, "Credit"),
                ("2500", "Long-term Loan", "Liability", "Long-term Debt", "Active", 1, "Credit"),

                # Equity (3000-3999): Normal balance = Credit
                ("3010", "Owner Capital", "Equity", "Owner Capital", "Active", 1, "Credit"),
                ("3020", "Owner Drawings", "Equity", "Owner Capital", "Active", 1, "Debit"),
                ("3100", "Retained Earnings", "Equity", "Retained Earnings", "Active", 1, "Credit"),

                # Income (4000-4999): Normal balance = Credit
                ("4010", "Product Sales", "Income", "Product Revenue", "Active", 0, "Credit"),
                ("4020", "Service Revenue", "Income", "Service Revenue", "Active", 0, "Credit"),
                ("4100", "Consulting Revenue", "Income", "Service Revenue", "Active", 0, "Credit"),

                # Expenses (5000-6999): Normal balance = Debit
                ("5010", "Cost of Goods Sold", "Expense", "Cost of Goods Sold", "Active", 0, "Debit"),
                ("5100", "Salaries & Wages", "Expense", "Operating Expense", "Active", 0, "Debit"),
                ("5110", "Payroll Taxes", "Expense", "Operating Expense", "Active", 0, "Debit"),
                ("5200", "Rent", "Expense", "Operating Expense", "Active", 0, "Debit"),
                ("5300", "Utilities", "Expense", "Operating Expense", "Active", 0, "Debit"),
                ("5400", "Insurance", "Expense", "Operating Expense", "Active", 0, "Debit"),
                ("5500", "Office Supplies", "Expense", "Administrative Expense", "Active", 0, "Debit"),
                ("5600", "Advertising", "Expense", "Sales & Marketing Expense", "Active", 0, "Debit"),
                ("5700", "Travel", "Expense", "Operating Expense", "Active", 0, "Debit"),
                ("5800", "Meals & Entertainment", "Expense", "Operating Expense", "Active", 0, "Debit"),
                ("5900", "Depreciation Expense", "Expense", "Operating Expense", "Active", 0, "Debit"),
                ("6000", "Bank Fees", "Expense", "Administrative Expense", "Active", 0, "Debit"),
                ("6100", "Interest Expense", "Expense", "Other Expense", "Active", 0, "Debit"),
                ("6200", "Miscellaneous Expense", "Expense", "Other Expense", "Active", 0, "Debit"),
                # Home-based business facility accounts
                ("5205", "Home Office Expense", "Expense", "Operating Expense", "Active", 0, "Debit"),
                ("5210", "Warehouse / Production Facility", "Expense", "Operating Expense", "Active", 0, "Debit"),
                ("5215", "Home Depreciation - Business Use", "Expense", "Operating Expense", "Active", 0, "Debit"),
                ("5220", "Property Taxes - Business Use", "Expense", "Operating Expense", "Active", 0, "Debit"),
            ]

            for acct_num, acct_name, class_name, type_name, status_name, is_bs, normal_bal in sample_accounts:
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO p_coa 
                    (acct_number, acct_name, class_id, type_id, status_id, description, is_balance_sheet, normal_balance)
                    SELECT ?, ?, c.q_coa_class_id, t.q_coa_id, s.q_status_id, ?, ?, ?
                    FROM q_coa_classes c, q_coa t, q_status s
                    WHERE c.q_coa_class_name = ? AND t."Account Type" = ? AND s.q_status_name = ?
                    """,
                    (acct_num, acct_name, f"{class_name} account: {acct_name}", is_bs, normal_bal, class_name, type_name, status_name)
                )

            conn.commit()
            cursor.close()
            conn.close()
            self.log_info("Chart of Accounts schema initialized successfully")
            return True
        except Exception as e:
            self.log_error(f"ensure_chart_of_accounts_schema: {e}")
            return False

    def get_record_maintenance_connection(self):
        """Return SQLite connection for Record Maintenance (SQLite-only mode)."""
        if not self.ensure_sqlite_record_maintenance_schema():
            # Do not hard-fail field loading when schema init hits a transient lock.
            self.log_error("get_record_maintenance_connection: schema init failed; continuing with direct SQLite connection")
        conn = self._connect_sqlite(timeout=SQLITE_TIMEOUT_SECONDS, busy_timeout_ms=SQLITE_BUSY_TIMEOUT_MS)
        return conn, "sqlite"

    def is_virtual_qualifier_table(self, table_name):
        return isinstance(table_name, str) and table_name.startswith("qualifiers:")

    def parse_virtual_qualifier_table(self, table_name):
        if not self.is_virtual_qualifier_table(table_name):
            return None, None
        parts = table_name.split(":", 2)
        if len(parts) != 3:
            return None, None
        return parts[1], parts[2]

    def quote_ident(self, identifier, backend):
        if backend == "sqlite":
            return '"' + str(identifier).replace('"', '""') + '"'
        return "`" + str(identifier).replace("`", "``") + "`"

    def sql_param_token(self, backend):
        return "?" if backend == "sqlite" else "%s"

    def get_active_owner_user(self):
        # Single-owner mode: all peo/pla/ite records are owned by the registered owner.
        owner = str(OWNER_USER_ID or "SYSTEM").strip()
        return owner or "SYSTEM"

    def is_owner_scoped_table(self, table_name):
        return str(table_name or "").strip().lower() in ("peo", "pla", "ite", "job")

    def is_record_advanced_visible(self):
        return bool(getattr(self, "record_show_advanced", False))

    def toggle_record_advanced_fields(self):
        self.record_show_advanced = not self.record_show_advanced
        if getattr(self, "record_advanced_toggle_var", None) is not None:
            self.record_advanced_toggle_var.set("ADVANCED: ON" if self.record_show_advanced else "ADVANCED: OFF")
        if getattr(self, "current_table", None):
            self.load_table_data(self.current_table)

    def get_visible_table_columns(self, table_name, table_columns):
        if not table_columns:
            return []
        visible = list(table_columns[1:])
        if self.is_owner_scoped_table(table_name):
            visible = [c for c in visible if str(c).lower() != "owner_user_id"]

            # Keep compact mode focused on frequent-use fields unless Advanced is enabled.
            if not self.is_record_advanced_visible():
                hidden_when_compact = {"docs", "ref_id", "code"}
                visible = [c for c in visible if str(c).lower() not in hidden_when_compact]

        if str(table_name or "").strip().lower() == "peo":
            lower_to_actual = {str(col).lower(): col for col in visible}
            preferred_order = [
                "peo_type_id", "peo_cat_id", "name", "initials", "phone", "email",
                "address", "city", "state", "zip", "docs", "ref_id", "status", "code",
            ]
            ordered = []
            used = set()
            for key in preferred_order:
                if key in lower_to_actual:
                    col_name = lower_to_actual[key]
                    ordered.append(col_name)
                    used.add(str(col_name).lower())
            for col_name in visible:
                if str(col_name).lower() not in used:
                    ordered.append(col_name)
            visible = ordered

        if str(table_name or "").strip().lower() == "pla":
            lower_to_actual = {str(col).lower(): col for col in visible}
            preferred_order = [
                "pla_type_id", "pla_cat_id", "name", "phone", "email",
                "address", "city", "state", "zip", "website", "docs", "ref_id", "status", "code",
            ]
            ordered = []
            used = set()
            for key in preferred_order:
                if key in lower_to_actual:
                    col_name = lower_to_actual[key]
                    ordered.append(col_name)
                    used.add(str(col_name).lower())
            for col_name in visible:
                if str(col_name).lower() not in used:
                    ordered.append(col_name)
            visible = ordered

        if str(table_name or "").strip().lower() == "ite":
            lower_to_actual = {str(col).lower(): col for col in visible}
            preferred_order = [
                "ite_type_id", "ite_cat_id", "name", "sku", "unit", "qty", "cost", "price",
                "description", "docs", "ref_id", "status", "code",
            ]
            ordered = []
            used = set()
            for key in preferred_order:
                if key in lower_to_actual:
                    col_name = lower_to_actual[key]
                    ordered.append(col_name)
                    used.add(str(col_name).lower())
            for col_name in visible:
                if str(col_name).lower() not in used:
                    ordered.append(col_name)
            visible = ordered

        return visible

    def get_state_options(self):
        return [
            "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
            "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
            "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
            "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
            "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "DC",
        ]

    def open_combobox_dropdown(self, event=None):
        widget = getattr(event, "widget", None)
        if widget is None:
            return
        try:
            widget.after(10, lambda: widget.event_generate("<Down>"))
        except Exception:
            pass

    def clear_combobox_typeahead(self, event=None, widget=None):
        target = widget or getattr(event, "widget", None)
        if target is None:
            return
        try:
            after_id = getattr(target, "_typeahead_after_id", None)
            if after_id:
                try:
                    target.after_cancel(after_id)
                except Exception:
                    pass
            target._typeahead_after_id = None
            target._typeahead_buffer = ""
            target._typeahead_last_index = -1
        except Exception:
            pass

    def handle_combobox_typeahead(self, event):
        widget = getattr(event, "widget", None)
        if widget is None:
            return

        key = str(getattr(event, "keysym", "") or "")
        char = str(getattr(event, "char", "") or "")
        if key in ("Return", "Escape", "Tab", "ISO_Left_Tab"):
            self.clear_combobox_typeahead(widget=widget)
            return

        prev_buffer = str(getattr(widget, "_typeahead_buffer", "") or "")
        if key == "BackSpace":
            buffer = prev_buffer[:-1]
        elif len(char) == 1 and char.isprintable() and not char.isspace():
            buffer = prev_buffer + char
        else:
            return

        values = [str(v) for v in widget.cget("values") if str(v).strip()]
        if not values:
            return "break"

        normalized = buffer.upper()
        widget._typeahead_buffer = normalized

        after_id = getattr(widget, "_typeahead_after_id", None)
        if after_id:
            try:
                widget.after_cancel(after_id)
            except Exception:
                pass
        widget._typeahead_after_id = widget.after(900, lambda w=widget: self.clear_combobox_typeahead(widget=w))

        last_index = int(getattr(widget, "_typeahead_last_index", -1) or -1)
        if len(normalized) == 1 and len(prev_buffer) == 1 and prev_buffer.upper() == normalized:
            start_index = (last_index + 1) % len(values)
        else:
            start_index = 0

        match_index = None
        for offset in range(len(values)):
            idx = (start_index + offset) % len(values)
            if values[idx].upper().startswith(normalized):
                match_index = idx
                break

        if match_index is not None:
            widget._typeahead_last_index = match_index
            widget.current(match_index)
            widget.event_generate("<<ComboboxSelected>>")

        return "break"

    def on_state_selected_advance(self, event=None):
        widget = event.widget if event is not None else None
        if widget is None:
            return "break"
        try:
            selected = str(widget.get() or "").strip().upper()[:3]
            if selected:
                widget.set(selected)
            widget.after(10, lambda: widget.tk_focusNext().focus_set())
        except Exception:
            return "break"
        return "break"

    def get_all_table_names(self):
        def _read_tables(conn):
            cursor = conn.cursor()
            try:
                cursor.execute(
                    """
                    SELECT name
                    FROM sqlite_master
                    WHERE type='table' AND name NOT LIKE 'sqlite_%'
                    ORDER BY name COLLATE NOCASE
                    """
                )
                return [row[0] for row in cursor.fetchall()]
            finally:
                cursor.close()

        def _read_schema_version(conn):
            cursor = conn.cursor()
            try:
                cursor.execute("PRAGMA schema_version")
                row = cursor.fetchone()
                return int((row or (0,))[0] or 0)
            finally:
                cursor.close()

        sqlite_path = self.get_sqlite_db_path()

        # Fast path: if schema version is unchanged, return cached table list.
        try:
            probe = sqlite3.connect(sqlite_path, timeout=8.0)
            try:
                schema_version = _read_schema_version(probe)
            finally:
                probe.close()

            if (
                self._rm_cached_db_path == sqlite_path
                and self._rm_cached_schema_version == schema_version
                and isinstance(self._rm_cached_table_names, list)
                and self._rm_cached_table_names
            ):
                self.last_table_discovery_error = ""
                self.record_maintenance_backend = "sqlite"
                return list(self._rm_cached_table_names)
        except Exception:
            # Fall through to managed/fallback discovery.
            pass

        try:
            conn, _backend = self.get_record_maintenance_connection()
            try:
                tables = _read_tables(conn)
                schema_version = _read_schema_version(conn)
            finally:
                conn.close()
            self.last_table_discovery_error = ""
            self.record_maintenance_backend = "sqlite"
            discovered = sorted(tables, key=lambda name: name.lower())
            self._rm_cached_table_names = list(discovered)
            self._rm_cached_schema_version = schema_version
            self._rm_cached_db_path = sqlite_path
            return discovered
        except Exception as primary_error:
            # Fallback: read existing tables even if schema init fails.
            # This avoids a false "SQLite unavailable" state when the DB is present.
            self.log_error(f"DB ERROR (managed connection): {primary_error}")
            try:
                conn = self._connect_sqlite(timeout=8.0, busy_timeout_ms=SQLITE_BUSY_TIMEOUT_MS, retries=1)
                try:
                    tables = _read_tables(conn)
                    schema_version = _read_schema_version(conn)
                finally:
                    conn.close()

                if tables:
                    self.last_table_discovery_error = ""
                    self.record_maintenance_backend = "sqlite"
                    discovered = sorted(tables, key=lambda name: name.lower())
                    self._rm_cached_table_names = list(discovered)
                    self._rm_cached_schema_version = schema_version
                    self._rm_cached_db_path = sqlite_path
                    return discovered

                self.last_table_discovery_error = str(primary_error)
                self.record_maintenance_backend = None
                return []
            except Exception as fallback_error:
                self.log_error(f"DB ERROR (fallback connection): {fallback_error}")
                self.last_table_discovery_error = str(primary_error)
                self.record_maintenance_backend = None
                return []

    def get_active_build_config_path(self):
        """Return the active generated build config path when available."""
        candidates = []
        env_path = os.getenv("AISS_BUILD_CONFIG", "").strip()
        if env_path:
            candidates.append(env_path)

        app_root = os.path.dirname(os.path.abspath(__file__))
        candidates.append(os.path.join(app_root, "build_output", "generated_build_config.json"))

        for candidate in candidates:
            if os.path.exists(candidate):
                return candidate
        return None

    def load_active_build_config(self):
        config_path = self.get_active_build_config_path()
        if not config_path:
            return None
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            self.log_error(f"load_active_build_config: {e}")
            return None

    def get_active_build_feature_flags(self):
        """Return enabled feature flags from the active build config, or None if no config exists."""
        config = self.load_active_build_config()
        if not config:
            return None

        flags = set()
        for flag in config.get("enabled_feature_flags", []) or []:
            if isinstance(flag, str) and flag.strip():
                flags.add(flag.strip())

        for blade in config.get("enabled_blades", []) or []:
            if not isinstance(blade, dict):
                continue
            entrypoints = blade.get("entrypoints", {}) or {}
            for flag in entrypoints.get("feature_flags", []) or []:
                if isinstance(flag, str) and flag.strip():
                    flags.add(flag.strip())

        return flags

    def is_feature_flag_enabled(self, feature_flag):
        """Treat missing build config as unrestricted, otherwise require the given flag."""
        if not feature_flag:
            return True

        active_flags = self.get_active_build_feature_flags()
        if active_flags is None:
            return True
        return feature_flag in active_flags

    def filter_nav_items_by_feature_flags(self, nav_items):
        """Remove navigation items whose feature flag is not active in the current build."""
        active_flags = self.get_active_build_feature_flags()
        if active_flags is None:
            return [(label, callback) for label, callback, *_ in nav_items]

        filtered = []
        for item in nav_items:
            label, callback = item[0], item[1]
            feature_flag = item[2] if len(item) > 2 else None
            if feature_flag and feature_flag not in active_flags:
                continue
            filtered.append((label, callback))
        return filtered

    def get_used_tables_for_active_configuration(self):
        """Derive used p_/q_ tables from enabled blades + FK relationships."""
        config = self.load_active_build_config()
        if not config:
            return []

        standalone_tables = {
            "peo", "pla", "ite",
            "qualifiers",
        }

        required = set()
        enabled_blades = config.get("enabled_blades", [])
        for blade in enabled_blades:
            db_req = blade.get("db_requirements", {}) or {}
            for table_name in db_req.get("required_tables", []) or []:
                if isinstance(table_name, str) and table_name.strip():
                    required.add(table_name.strip())

        if not required:
            return []

        # Expand q_ dependencies by inspecting fields in required p_ tables.
        expanded = set(required)
        for table_name in list(required):
            if not table_name.startswith("p_"):
                continue
            fields = self.get_table_fields(table_name)
            for field_name in fields:
                lookup = self.get_fk_reference(table_name, field_name)
                if not lookup:
                    continue
                q_table, _ = lookup
                if q_table and q_table.startswith("q_"):
                    expanded.add(q_table)

        # Return legacy p_/q_ tables plus standalone primary/cb tables.
        filtered = [
            t for t in expanded
            if t.startswith("p_") or t.startswith("q_") or t.lower() in standalone_tables
        ]
        return sorted(filtered, key=lambda name: name.lower())

    def get_record_maintenance_table_names(self):
        """Return all live DB tables for Record Maintenance.

        New tables appear automatically when SQLite schema_version changes.
        """
        all_tables = self.get_all_table_names()
        if not self.is_minimal_mode():
            return all_tables

        allowed = set(self.get_minimal_table_whitelist())
        filtered = [name for name in all_tables if str(name or "").strip().lower() in allowed]
        return sorted(filtered, key=lambda name: str(name).lower())

    def get_door_actions(self, door_name):
        _ = door_name
        return ["Record Maintenance", "Chart of Accounts"]

    def handle_door_action(self, action_name):
        if str(action_name or "").lower().startswith("chart"):
            self.show_record_maintenance_coa()
        else:
            self.show_record_maintenance()

    def show_door_screen(self):
        if self.is_minimal_mode():
            self.show_main_menu()
            return
        self.show_default_opening_screen()

    def show_admin_screen(self):
        self.show_record_maintenance()

    def handle_admin_task(self, task_name):
        if task_name == "1.2 Cash Ledger Transactions":
            self.show_money_workspace_screen()
        else:
            self.show_record_maintenance()

    def show_section_screen(self, title, description, sub_items):
        _ = (title, description, sub_items)
        self.show_main_menu()

    def show_subscreen_workbench(self, screen_code, screen_title, parent_callback):
        _ = (screen_code, screen_title, parent_callback)
        self.show_main_menu()

    def show_planning_screen(self):
        self.show_main_menu()

    def show_planning_market_research(self):
        self.show_main_menu()

    def show_planning_product_research(self):
        self.show_main_menu()

    def show_planning_advertizing(self):
        self.show_main_menu()

    def show_planning_product_development(self):
        self.show_main_menu()

    def show_planning_product_development_alamode(self):
        self.show_main_menu()

    def show_planning_product_development_consultant(self):
        self.show_main_menu()

    def show_planning_product_development_financial(self):
        self.show_main_menu()

    def show_product_slice_choice_screen(self, title, choices, return_command):
        _ = (title, choices, return_command)
        self.show_main_menu()

    def show_product_slice_alamode_screen(self):
        self.show_main_menu()

    def show_product_slice_consultant_screen(self):
        self.show_main_menu()

    def show_consultant_tasks_screen(self):
        self.show_main_menu()

    def show_consultant_tasks_time_management_screen(self):
        self.show_main_menu()

    def show_consultant_tasks_administration_screen(self):
        self.show_record_maintenance_coa()

    def show_alamode_scheduling_screen(self):
        self.show_main_menu()

    def get_pi_alamode_choices(self):
        return []

    def show_pi_alamode_scheduling(self):
        self.show_main_menu()

    def show_pi_alamode_screen(self):
        self.show_main_menu()

    def show_pi_alamode_zone_workbench(self, screen_code, screen_title):
        _ = (screen_code, screen_title)
        self.show_main_menu()

    def get_web_resources_path(self):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        return os.path.join(base_dir, WEB_RESOURCES_FILE)

    def get_ticker_feed_settings_path(self):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        return os.path.join(base_dir, TICKER_FEED_SETTINGS_FILE)

    def get_app_settings_path(self):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        return os.path.join(base_dir, APP_SETTINGS_FILE)

    def get_default_app_settings(self):
        return {
            "auto_open_email_on_login": False,
            "preferred_web_browser": "epiphany" if self.is_zero_hardware() else "firefox",
            "performance_mode": self.is_zero_hardware(),
            "registration_email_dispatched": False,
            "registration_email_dispatched_at": "",
            "registration_email_dispatch_method": "",
            "registration_post_url": "",
            "reseller_id": "",
            "shipment_serial": "",
        }

    def load_app_settings(self):
        defaults = self.get_default_app_settings()
        path = self.get_app_settings_path()
        if not os.path.exists(path):
            return dict(defaults)
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                merged = dict(defaults)
                for key in defaults:
                    if key in data:
                        if isinstance(defaults.get(key), bool):
                            merged[key] = bool(data.get(key))
                        else:
                            merged[key] = str(data.get(key) or "").strip() or str(defaults.get(key) or "")
                return merged
        except Exception as e:
            self.log_error(f"load_app_settings: {e}")
        return dict(defaults)

    def save_app_settings(self, settings):
        path = self.get_app_settings_path()
        try:
            payload = dict(self.get_default_app_settings())
            existing = getattr(self, "app_settings", None)
            if isinstance(existing, dict):
                for key in payload:
                    if key in existing:
                        payload[key] = existing.get(key)
            for key in payload:
                if key in settings:
                    if isinstance(payload.get(key), bool):
                        payload[key] = bool(settings.get(key))
                    else:
                        payload[key] = str(settings.get(key) or "").strip() or str(payload.get(key) or "")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            self.app_settings = payload
        except Exception as e:
            messagebox.showerror("Save Error", f"Unable to save app settings: {e}")

    def normalize_browser_preference(self, value):
        normalized = str(value or "").strip().lower()
        alias_map = {
            "epiphany-browser": "epiphany",
            "epiphany": "epiphany",
            "firefox-esr": "firefox",
            "firefox": "firefox",
            "google-chrome": "chrome",
            "google-chrome-stable": "chrome",
            "chromium": "chrome",
            "chromium-browser": "chrome",
            "chrome": "chrome",
            "default": "default",
        }
        normalized = alias_map.get(normalized, normalized)

        allowed = ("firefox", "chrome", "epiphany", "default")
        return normalized if normalized in allowed else "firefox"

    def get_preferred_web_browser(self):
        # Reload settings from disk so browser changes made by installer scripts
        # are honored immediately without requiring an app restart.
        stored = self.load_app_settings()
        if isinstance(stored, dict):
            self.app_settings = dict(stored)
        return self.normalize_browser_preference(stored.get("preferred_web_browser"))

    def get_device_profile(self):
        return str(os.getenv("AISS_DEVICE_PROFILE", "standard") or "standard").strip().lower()

    def is_zero_profile(self):
        return self.get_device_profile() in ("zero2", "zero2-minimal-x", "pi-zero2", "pi_zero2")

    def get_device_model_string(self):
        try:
            with open("/proc/device-tree/model", "r", encoding="utf-8", errors="ignore") as f:
                return f.read().replace("\x00", "").strip()
        except Exception:
            return ""

    def is_zero_hardware(self):
        model = str(self.get_device_model_string() or "").strip().lower()
        if model:
            return "zero" in model
        return self.is_zero_profile()

    def save_web_browser_preference(self, browser_name):
        normalized = self.normalize_browser_preference(browser_name)
        updated = dict(self.app_settings or self.load_app_settings())
        updated["preferred_web_browser"] = normalized
        self.save_app_settings(updated)
        return normalized

    def get_default_ticker_feed_settings(self):
        return {
            "weather_or": True,
            "or_alerts": True,
            "nfl_scores": True,
            "or_news": True,
            "us_news": True,
            "world_news": True,
            "weather_location": "Portland,OR",
            "alert_area": "OR",
            "local_news_rss_url": "https://www.opb.org/feeds/news/",
        }

    def load_ticker_feed_settings(self):
        defaults = self.get_default_ticker_feed_settings()
        path = self.get_ticker_feed_settings_path()
        if not os.path.exists(path):
            return dict(defaults)
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                merged = dict(defaults)
                for key in merged:
                    if key in data:
                        if isinstance(defaults.get(key), bool):
                            merged[key] = bool(data.get(key))
                        else:
                            merged[key] = str(data.get(key) or "").strip() or str(defaults.get(key) or "")
                return merged
        except Exception as e:
            self.log_error(f"load_ticker_feed_settings: {e}")
        return dict(defaults)

    def save_ticker_feed_settings(self, settings):
        path = self.get_ticker_feed_settings_path()
        try:
            payload = dict(self.get_default_ticker_feed_settings())
            for key in payload:
                if key in settings:
                    if isinstance(payload.get(key), bool):
                        payload[key] = bool(settings.get(key))
                    else:
                        payload[key] = str(settings.get(key) or "").strip()
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            self.ticker_feed_settings = payload
        except Exception as e:
            messagebox.showerror("Save Error", f"Unable to save ticker feed settings: {e}")

    def load_web_resources(self):
        path = self.get_web_resources_path()
        if not os.path.exists(path):
            return []
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return [item for item in data if isinstance(item, str) and item.strip()]
        except Exception as e:
            self.log_error(f"load_web_resources: {e}")
        return []

    def save_web_resources(self, resources):
        path = self.get_web_resources_path()
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(resources, f, indent=2)
        except Exception as e:
            messagebox.showerror("Save Error", f"Unable to save web resources: {e}")

    def show_pi_alamode_web_resources(self):
        if not self.prepare_screen():
            return
        self.current_screen_id = "PI_ALAMODE_WEB_RESOURCES"

        container = tk.Frame(self.root, bg="#e6f4e6")
        container.pack(expand=True, fill="both")

        self.build_standard_action_header(
            container,
            title_text="PI ALAMODE WEB RESOURCES",
            show_return=False,
            show_logout=False,
        )

        right_panel = tk.Frame(container, bg="#e6f4e6", height=800)
        right_panel.pack(fill="both", expand=True, pady=(2, 0))
        right_panel.pack_propagate(False)

        zone1_panel = tk.LabelFrame(right_panel, text="Zone 1 | Website Capture", bg="#e6f4e6", font=("Helvetica", 12, "bold"), height=320)
        zone1_panel.pack(fill="x", padx=20, pady=(10, 0))
        zone1_panel.pack_propagate(False)
        body = tk.Frame(zone1_panel, bg="#e6f4e6")
        body.pack(fill="both", expand=True, padx=10, pady=10)

        self.web_resource_url_var = tk.StringVar()
        row = tk.Frame(body, bg="#e6f4e6")
        row.pack(fill="x", pady=(0, 10))
        tk.Label(row, text="Website URL", bg="#e6f4e6", font=("Helvetica", 12, "bold")).pack(side="left", padx=(0, 8))
        url_entry = tk.Entry(row, textvariable=self.web_resource_url_var, font=("Helvetica", 12))
        url_entry.pack(side="left", fill="x", expand=True)

        button_row = tk.Frame(body, bg="#e6f4e6")
        button_row.pack(fill="x", pady=(0, 10))
        tk.Button(button_row, text="Open Website", width=14, command=self.open_web_resource_url, bg="#2980b9", fg="white").pack(side="left", padx=(0, 8))
        tk.Button(button_row, text="Save to Directory", width=16, command=self.save_current_web_resource, bg="#27ae60", fg="white").pack(side="left")

        # Zero app uses the configured lightweight browser for WEB actions.

        list_wrap = tk.LabelFrame(body, text="Saved Directory", bg="#e6f4e6", font=("Helvetica", 12, "bold"))
        list_wrap.pack(fill="both", expand=True)

        self.web_resource_listbox = tk.Listbox(list_wrap, font=("Courier", 10), bg="#e6f4e6")
        self.web_resource_listbox.pack(fill="both", expand=True, padx=10, pady=10)
        self.web_resource_listbox.bind("<<ListboxSelect>>", self.on_web_resource_selection_change)
        self.web_resource_listbox.bind("<Double-Button-1>", self.on_web_resource_selection_open)
        self.web_resource_listbox.bind("<Return>", self.on_web_resource_selection_open)

        saved = self.load_web_resources()
        for item in saved:
            self.web_resource_listbox.insert(tk.END, item)

        open_row = tk.Frame(body, bg="#e6f4e6")
        open_row.pack(fill="x", pady=(10, 0))
        tk.Button(open_row, text="Open Selected", width=14, command=self.open_selected_web_resource, bg="#8e44ad", fg="white").pack(side="left", padx=(0, 8))
        tk.Button(open_row, text="Remove Selected", width=14, command=self.remove_selected_web_resource, bg="#c0392b", fg="white").pack(side="left")

        zone2_panel = tk.LabelFrame(right_panel, text="Zone 2 | Fields Showing Changes", bg="#e6f4e6", font=("Helvetica", 12, "bold"), height=125)
        zone2_panel.pack(fill="x", padx=20, pady=(10, 0))
        zone2_panel.pack_propagate(False)
        self.web_resources_status = tk.Text(zone2_panel, bg="#e6f4e6", font=("Courier", 10), height=4)
        self.web_resources_status.pack(fill="both", expand=True, padx=10, pady=8)
        self.web_resources_status.insert(
            tk.END,
            "Enter a URL, open it, then save to directory. Browser is configured for this device profile.\n",
        )
        if self.is_zero_profile():
            self.web_resources_status.insert(
                tk.END,
                "Performance note: Pi Zero can open modern websites, but heavy sites will be slow to navigate.\n",
            )

        zone3_panel = tk.LabelFrame(right_panel, text="Zone 3 | Ticker Feed Controls", bg="#e6f4e6", font=("Helvetica", 12, "bold"), height=210)
        zone3_panel.pack(fill="x", padx=20, pady=(10, 0))
        zone3_panel.pack_propagate(False)
        ticker_row = tk.Frame(zone3_panel, bg="#e6f4e6")
        ticker_row.pack(fill="both", expand=True, padx=10, pady=8)

        current_settings = dict(self.ticker_feed_settings or self.load_ticker_feed_settings())
        self.ticker_feed_vars = {
            "weather_or": tk.BooleanVar(value=bool(current_settings.get("weather_or", True))),
            "or_alerts": tk.BooleanVar(value=bool(current_settings.get("or_alerts", True))),
            "nfl_scores": tk.BooleanVar(value=bool(current_settings.get("nfl_scores", True))),
            "or_news": tk.BooleanVar(value=bool(current_settings.get("or_news", True))),
            "us_news": tk.BooleanVar(value=bool(current_settings.get("us_news", True))),
            "world_news": tk.BooleanVar(value=bool(current_settings.get("world_news", True))),
        }
        self.ticker_feed_text_vars = {
            "weather_location": tk.StringVar(value=str(current_settings.get("weather_location") or "Portland,OR")),
            "alert_area": tk.StringVar(value=str(current_settings.get("alert_area") or "OR")),
            "local_news_rss_url": tk.StringVar(value=str(current_settings.get("local_news_rss_url") or "https://www.opb.org/feeds/news/")),
        }

        labels = [
            ("weather_or", "Oregon Weather"),
            ("or_alerts", "OR Alerts"),
            ("nfl_scores", "NFL Scores"),
            ("or_news", "OR News"),
            ("us_news", "US News"),
            ("world_news", "World News"),
        ]
        for idx, (key, label) in enumerate(labels):
            tk.Checkbutton(
                ticker_row,
                text=label,
                variable=self.ticker_feed_vars[key],
                bg="#e6f4e6",
                anchor="w",
                font=("Helvetica", 10),
            ).grid(row=idx // 3, column=idx % 3, sticky="w", padx=8, pady=2)

        location_row = tk.Frame(ticker_row, bg="#e6f4e6")
        location_row.grid(row=2, column=0, columnspan=2, sticky="we", padx=8, pady=(8, 0))
        location_row.grid_columnconfigure(1, weight=1)
        tk.Label(location_row, text="Weather Location", bg="#e6f4e6", font=("Helvetica", 10, "bold")).grid(row=0, column=0, sticky="w", padx=(0, 8))
        tk.Entry(location_row, textvariable=self.ticker_feed_text_vars["weather_location"], font=("Helvetica", 10)).grid(row=0, column=1, sticky="we")

        alert_row = tk.Frame(ticker_row, bg="#e6f4e6")
        alert_row.grid(row=3, column=0, columnspan=2, sticky="we", padx=8, pady=(4, 0))
        alert_row.grid_columnconfigure(1, weight=1)
        tk.Label(alert_row, text="Alert Area Code", bg="#e6f4e6", font=("Helvetica", 10, "bold")).grid(row=0, column=0, sticky="w", padx=(0, 8))
        tk.Entry(alert_row, textvariable=self.ticker_feed_text_vars["alert_area"], font=("Helvetica", 10), width=12).grid(row=0, column=1, sticky="w")

        local_rss_row = tk.Frame(ticker_row, bg="#e6f4e6")
        local_rss_row.grid(row=4, column=0, columnspan=2, sticky="we", padx=8, pady=(4, 0))
        local_rss_row.grid_columnconfigure(1, weight=1)
        tk.Label(local_rss_row, text="Local News RSS URL", bg="#e6f4e6", font=("Helvetica", 10, "bold")).grid(row=0, column=0, sticky="w", padx=(0, 8))
        tk.Entry(local_rss_row, textvariable=self.ticker_feed_text_vars["local_news_rss_url"], font=("Helvetica", 10)).grid(row=0, column=1, sticky="we")

        button_frame = tk.Frame(ticker_row, bg="#e6f4e6")
        button_frame.grid(row=4, column=2, sticky="ew", padx=8, pady=(8, 0))
        button_frame.grid_columnconfigure(0, weight=1)
        button_frame.grid_columnconfigure(1, weight=1)

        tk.Button(
            button_frame,
            text="Save Settings",
            command=self.save_ticker_feed_settings_from_ui,
            bg="#1e8449",
            fg="white",
            width=14,
        ).grid(row=0, column=0, sticky="e", padx=(0, 4))

        tk.Button(
            button_frame,
            text="Refresh Feeds Now",
            command=self.manual_refresh_ticker_feeds,
            bg="#8e44ad",
            fg="white",
            width=14,
        ).grid(row=0, column=1, sticky="w", padx=(4, 0))

        self.web_resources_selected = tk.Text(zone3_panel, bg="#e6f4e6", font=("Courier", 10), height=2)
        self.web_resources_selected.pack(fill="x", padx=10, pady=(0, 8))
        self.web_resources_selected.insert(tk.END, "Ticker feeds are ad-free public sources. Set location/area/RSS, then SAVE or REFRESH.\n")

        zone4_panel = self.create_zone_action_panel(right_panel, bg="#cfe8cf", padx=20, pady=(10, 10), height=50, bd=1, relief="ridge")
        self.build_right_action_button(
            zone4_panel,
            text="COMMAND CENTER",
            width=16,
            command=self.show_appointment_scheduler,
            bg="#1e8449",
            fg="white",
            activebackground="#27ae60",
            padx=10,
            pady=6,
        )

        url_entry.focus_set()
        self.root.update()

    def normalize_url(self, url_text):
        self._last_url_autocorrect_note = ""
        url = str(url_text or "").strip()
        if not url:
            return ""

        # Common operator typo cleanup before scheme/domain normalization.
        url = url.replace(" ", "")
        if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", url):
            url = f"https://{url}"

        try:
            parsed = urlsplit(url)
            netloc = str(parsed.netloc or "")
            fixed_netloc = netloc
            notes = []

            if "," in fixed_netloc:
                fixed_netloc = fixed_netloc.replace(",", ".")
                notes.append("comma replaced with dot")

            if fixed_netloc.lower().endswith(".omm"):
                fixed_netloc = fixed_netloc[:-4] + ".com"
                notes.append(".omm corrected to .com")
            elif fixed_netloc.lower().endswith(".con"):
                fixed_netloc = fixed_netloc[:-4] + ".com"
                notes.append(".con corrected to .com")

            if fixed_netloc != netloc:
                url = urlunsplit((parsed.scheme, fixed_netloc, parsed.path, parsed.query, parsed.fragment))
                self._last_url_autocorrect_note = ", ".join(notes)
                self.log_info(f"normalize_url: autocorrected netloc '{netloc}' -> '{fixed_netloc}'")
        except Exception as e:
            self.log_error(f"normalize_url parse warning: {e}")

        return url

    def handle_web_button_action(self):
        self.show_web_browser_chooser_popup()

    def show_web_browser_chooser_popup(self):
        popup = tk.Toplevel(self.root)
        popup.title("Web Browser")
        popup.configure(bg="#0e1726")
        popup.resizable(False, False)
        popup.transient(self.root)
        popup.grab_set()

        shell = tk.Frame(popup, bg="#0e1726", padx=14, pady=12)
        shell.pack(fill="both", expand=True)

        tk.Label(
            shell,
            text="Install a browser or open Web Resources:",
            bg="#0e1726",
            fg="black",
            font=("Helvetica", 11, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 8))

        # Binaries to check per browser name (same order as launch_url_with_browser_command).
        _browser_binaries = {
            "chrome":    ["chromium-browser", "chromium", "google-chrome-stable", "google-chrome"],
            "firefox":   ["firefox-esr", "firefox"],
            "epiphany":  ["epiphany-browser", "epiphany"],
        }

        def _browser_already_installed(browser_name):
            for binary in _browser_binaries.get(browser_name, []):
                if shutil.which(binary):
                    return shutil.which(binary)
            return None

        def do_install(browser_name):
            popup.destroy()
            existing_path = _browser_already_installed(browser_name)
            if existing_path:
                self.save_web_browser_preference(browser_name)
                label_map = {"chrome": "Chromium (Chrome)", "firefox": "Firefox", "epiphany": "Epiphany"}
                messagebox.showinfo(
                    "Browser Ready",
                    f"{label_map.get(browser_name, browser_name.title())} is already installed on this system.\n\n"
                    f"Binary: {existing_path}\n\n"
                    "Set as default browser and ready to use."
                )
                return
            if not self.confirm_owner_operator_for_optional_installer():
                return
            self.save_web_browser_preference(browser_name)
            app_root = os.path.dirname(os.path.abspath(__file__))
            logs_dir = os.path.join(app_root, "ship_records")
            try:
                os.makedirs(logs_dir, exist_ok=True)
            except Exception:
                logs_dir = os.path.join(tempfile.gettempdir(), "alamode_ship_records")
                os.makedirs(logs_dir, exist_ok=True)
            log_path = os.path.join(logs_dir, f"install_browser_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
            started = self.launch_install_optional_apps_script_in_terminal(log_path=log_path, browser_pref=browser_name)
            if started:
                messagebox.showinfo(
                    "Browser Install",
                    f"Installing {browser_name.title()} in a terminal window.\n\nFollow any sudo/apt prompts there.",
                )
            else:
                messagebox.showerror(
                    "Install Failed",
                    "Could not open a terminal window to run the installer.\n\nInstall manually with:\n"
                    f"  sudo apt-get install -y {'chromium' if browser_name == 'chrome' else browser_name}"
                )

        browsers = [
            ("Epiphany  (lightweight — recommended for Pi Zero II)", "epiphany", "#1a5f2a"),
            ("Chromium  (Chrome)", "chrome", "#1a4a7a"),
            ("Firefox", "firefox", "#7a3a1a"),
        ]
        for label, browser_name, bg_color in browsers:
            tk.Button(
                shell,
                text=label,
                command=lambda b=browser_name: do_install(b),
                bg=bg_color,
                fg="white",
                relief="flat",
                font=("Helvetica", 10, "bold"),
                padx=12,
                pady=5,
                cursor="hand2",
                activeforeground="white",
            ).pack(fill="x", pady=3)

        tk.Frame(shell, bg="#2a3a4a", height=1).pack(fill="x", pady=(8, 4))

        tk.Button(
            shell,
            text="Open Web Resources",
            command=lambda: [popup.destroy(), self.show_pi_alamode_web_resources()],
            bg="#1f5f8b",
            fg="white",
            relief="flat",
            font=("Helvetica", 10, "bold"),
            padx=12,
            pady=5,
            cursor="hand2",
            activeforeground="white",
        ).pack(fill="x", pady=3)

        tk.Button(
            shell,
            text="Cancel",
            command=popup.destroy,
            bg="#7f8c8d",
            fg="white",
            relief="flat",
            font=("Helvetica", 10, "bold"),
            padx=12,
            pady=5,
            cursor="hand2",
        ).pack(fill="x", pady=(8, 0))

        popup.update_idletasks()
        pw = popup.winfo_width()
        ph = popup.winfo_height()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - pw) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - ph) // 3)
        popup.geometry(f"+{x}+{y}")

    def launch_url_with_browser_command(self, browser_name, target):
        browser_commands = {
            "firefox": ["firefox-esr", "firefox"],
            "chrome": ["chromium-browser", "chromium", "google-chrome-stable", "google-chrome"],
            "epiphany": ["epiphany-browser", "epiphany"],
            "default": ["xdg-open", "epiphany-browser", "epiphany"],
        }
        default_search_dirs = ["/usr/bin", "/bin", "/usr/local/bin", "/snap/bin"]
        launch_env = dict(os.environ)
        existing_path = str(launch_env.get("PATH", "") or "")
        path_parts = [p for p in existing_path.split(":") if p]
        for directory in default_search_dirs:
            if directory not in path_parts:
                path_parts.append(directory)
        launch_env["PATH"] = ":".join(path_parts)

        def build_launch_variants(command_name):
            if command_name == "xdg-open":
                return [[target]]

            variants = [[target], ["--new-window", target]]

            # Chromium can fail to start when the default profile is locked/corrupt.
            # Provide an isolated profile fallback so WEB button still opens.
            if command_name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
                safe_profile = os.path.join(tempfile.gettempdir(), "aiss_chromium_profile")
                variants.append([
                    "--new-window",
                    f"--user-data-dir={safe_profile}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    target,
                ])
            return variants

        for command_name in browser_commands.get(browser_name, []):
            candidates = [command_name]
            if "/" not in command_name:
                for directory in default_search_dirs:
                    candidates.append(f"{directory}/{command_name}")
            try:
                resolved = shutil.which(command_name, path=launch_env.get("PATH", ""))
                if resolved:
                    for args in build_launch_variants(command_name):
                        proc = subprocess.Popen([resolved, *args], start_new_session=True, env=launch_env)
                        if command_name != "xdg-open":
                            time.sleep(0.6)
                            exit_code = proc.poll()
                            if exit_code is not None and int(exit_code) != 0:
                                self.log_error(
                                    f"Browser launch failed ({command_name}, code={exit_code}) with args: {args}"
                                )
                                continue
                        return True
                for candidate in candidates:
                    if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                        for args in build_launch_variants(command_name):
                            proc = subprocess.Popen([candidate, *args], start_new_session=True, env=launch_env)
                            if command_name != "xdg-open":
                                time.sleep(0.6)
                                exit_code = proc.poll()
                                if exit_code is not None and int(exit_code) != 0:
                                    self.log_error(
                                        f"Browser launch failed ({command_name}, code={exit_code}) with args: {args}"
                                    )
                                    continue
                            return True
            except Exception as e:
                self.log_error(f"Browser launch exception ({command_name}): {e}")
                continue
        return False

    def save_web_browser_preference_from_ui(self):
        selected = self.save_web_browser_preference(self.prompt_for_web_browser_choice())
        if hasattr(self, "web_resources_status"):
            self.web_resources_status.delete("1.0", tk.END)
            self.web_resources_status.insert(tk.END, f"Browser preference saved: {selected}.\n")

    def prompt_for_web_browser_choice(self):
        """Modal button picker — returns 'epiphany', 'chrome', or 'firefox'."""
        result = [None]

        dialog = tk.Toplevel(self.root)
        dialog.title("Choose Browser")
        dialog.configure(bg="#0e1726")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        shell = tk.Frame(dialog, bg="#0e1726", padx=14, pady=12)
        shell.pack(fill="both", expand=True)

        header = "Choose the default browser for web actions:"
        if self.is_zero_hardware():
            header += "\n\nPi Zero detected — Epiphany recommended."
        tk.Label(
            shell,
            text=header,
            bg="#0e1726",
            fg="black",
            font=("Helvetica", 11, "bold"),
            anchor="w",
            justify="left",
            wraplength=380,
        ).pack(fill="x", pady=(0, 10))

        browsers = [
            ("Epiphany  (recommended for Pi Zero II)", "epiphany", "#1a5f2a"),
            ("Chromium  (Chrome)", "chrome", "#1a4a7a"),
            ("Firefox", "firefox", "#7a3a1a"),
        ]

        def pick(browser_name):
            result[0] = browser_name
            dialog.destroy()

        for label, browser_name, bg_color in browsers:
            tk.Button(
                shell,
                text=label,
                command=lambda b=browser_name: pick(b),
                bg=bg_color,
                fg="white",
                relief="flat",
                font=("Helvetica", 10, "bold"),
                padx=12,
                pady=5,
                cursor="hand2",
                activeforeground="white",
            ).pack(fill="x", pady=3)

        tk.Button(
            shell,
            text="Keep current",
            command=dialog.destroy,
            bg="#7f8c8d",
            fg="white",
            relief="flat",
            font=("Helvetica", 10, "bold"),
            padx=12,
            pady=5,
            cursor="hand2",
        ).pack(fill="x", pady=(8, 0))

        dialog.update_idletasks()
        pw = dialog.winfo_width()
        ph = dialog.winfo_height()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - pw) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - ph) // 3)
        dialog.geometry(f"+{x}+{y}")

        self.root.wait_window(dialog)
        return result[0] if result[0] else self.get_preferred_web_browser()

    def launch_url(self, url):
        """Open URL using the configured browser."""
        target = self.normalize_url(url)
        if not target:
            return False
        self.prepare_external_app_handoff()
        preferred_browser = self.get_preferred_web_browser()
        browser_name = self.normalize_browser_preference(preferred_browser)
        launch_order = [browser_name]
        # If preferred browser fails (missing binary/crashed), try other known browsers.
        for candidate in ("chrome", "epiphany", "firefox"):
            if candidate not in launch_order:
                launch_order.append(candidate)
        launch_order.append("default")

        launched = False
        for candidate in launch_order:
            if self.launch_url_with_browser_command(candidate, target):
                launched = True
                break
        if launched:
            try:
                self.attempt_registration_email_dispatch_on_web_enable()
            except Exception as e:
                self.log_error(f"attempt_registration_email_dispatch_on_web_enable: {e}")
        return launched

    def open_web_resource_url(self):
        typed_url = str(self.web_resource_url_var.get() or "").strip()
        url = self.normalize_url(typed_url)
        if not url:
            messagebox.showwarning("Missing URL", "Enter a website URL first.")
            return
        if not self.launch_url(url):
            active_browser = self.normalize_browser_preference(self.get_preferred_web_browser())
            messagebox.showerror(
                "Open Failed",
                f"Unable to open website with configured browser ({active_browser}):\n{url}",
            )
            return
        self.web_resource_url_var.set(url)
        if hasattr(self, 'web_resources_status'):
            self.web_resources_status.delete("1.0", tk.END)
            autocorrect_note = str(getattr(self, "_last_url_autocorrect_note", "") or "").strip()
            if autocorrect_note:
                self.web_resources_status.insert(tk.END, f"Auto-corrected URL ({autocorrect_note}): {url}\n")
            self.web_resources_status.insert(tk.END, f"Opened: {url}\n")

    def save_current_web_resource(self):
        url = self.normalize_url(self.web_resource_url_var.get())
        if not url:
            messagebox.showwarning("Missing URL", "Enter a website URL first.")
            return

        existing = list(self.web_resource_listbox.get(0, tk.END)) if hasattr(self, 'web_resource_listbox') else []
        if url not in existing:
            existing.append(url)
            existing.sort(key=lambda item: item.lower())
            self.save_web_resources(existing)
            self.web_resource_listbox.delete(0, tk.END)
            for item in existing:
                self.web_resource_listbox.insert(tk.END, item)
            messagebox.showinfo("Saved", "Website saved to directory.")
        else:
            messagebox.showinfo("Already Saved", "Website is already in the directory.")

    def open_selected_web_resource(self):
        if not hasattr(self, 'web_resource_listbox'):
            return
        idx = self.web_resource_listbox.curselection()
        if not idx:
            messagebox.showwarning("No Selection", "Select a website from the directory.")
            return
        url = self.web_resource_listbox.get(idx[0])
        self.web_resource_url_var.set(url)
        if not self.launch_url(url):
            messagebox.showerror("Open Failed", f"Unable to open saved website:\n{url}")
            return
        if hasattr(self, 'web_resources_selected'):
            self.web_resources_selected.delete("1.0", tk.END)
            self.web_resources_selected.insert(tk.END, f"Selected: {url}\n")

    def on_web_resource_selection_change(self, event=None):
        _ = event
        if not hasattr(self, 'web_resource_listbox') or not hasattr(self, 'web_resource_url_var'):
            return
        idx = self.web_resource_listbox.curselection()
        if not idx:
            return
        selected_url = str(self.web_resource_listbox.get(idx[0]) or "").strip()
        if not selected_url:
            return
        self.web_resource_url_var.set(selected_url)
        if hasattr(self, 'web_resources_status'):
            self.web_resources_status.delete("1.0", tk.END)
            self.web_resources_status.insert(
                tk.END,
                "Selected website loaded in Zone 1 URL field. Press OPEN WEBSITE to launch.\n",
            )

    def on_web_resource_selection_open(self, event=None):
        _ = event
        self.on_web_resource_selection_change()
        self.open_web_resource_url()

    def remove_selected_web_resource(self):
        if not hasattr(self, 'web_resource_listbox'):
            return
        idx = self.web_resource_listbox.curselection()
        if not idx:
            messagebox.showwarning("No Selection", "Select a website to remove.")
            return
        selected = self.web_resource_listbox.get(idx[0])
        remaining = [item for item in self.web_resource_listbox.get(0, tk.END) if item != selected]
        self.save_web_resources(remaining)
        self.web_resource_listbox.delete(0, tk.END)
        for item in remaining:
            self.web_resource_listbox.insert(tk.END, item)

    def save_ticker_feed_settings_from_ui(self):
        if not hasattr(self, 'ticker_feed_vars'):
            return
        updated = {
            key: bool(var.get())
            for key, var in self.ticker_feed_vars.items()
        }
        if hasattr(self, 'ticker_feed_text_vars'):
            updated["weather_location"] = str(self.ticker_feed_text_vars["weather_location"].get() or "").strip() or "Portland,OR"
            updated["alert_area"] = str(self.ticker_feed_text_vars["alert_area"].get() or "").strip().upper() or "OR"
            updated["local_news_rss_url"] = self.normalize_url(
                str(self.ticker_feed_text_vars["local_news_rss_url"].get() or "").strip()
            ) or "https://www.opb.org/feeds/news/"
        self.save_ticker_feed_settings(updated)
        self._refresh_external_ticker_cache()
        self._refresh_header_ticker()
        if hasattr(self, 'web_resources_status'):
            self.web_resources_status.delete("1.0", tk.END)
            self.web_resources_status.insert(
                tk.END,
                f"Ticker feed settings saved and applied.\n"
                f"Local weather: {updated.get('weather_location')} | Alert area: {updated.get('alert_area')}\n"
            )

    def manual_refresh_ticker_feeds(self):
        """Manually trigger feed refresh and show status in UI."""
        if not hasattr(self, 'web_resources_status'):
            return
        self.web_resources_status.delete("1.0", tk.END)
        self.web_resources_status.insert(tk.END, "Refreshing feeds... (may take 5-10 seconds)\n")
        self.web_resources_status.update()
        
        try:
            self._refresh_external_ticker_cache()
            segment_count = len(self._header_external_segments) if hasattr(self, '_header_external_segments') else 0
            enabled_count = sum(1 for k, v in (self.ticker_feed_settings or {}).items() if k not in ('weather_location', 'alert_area', 'local_news_rss_url') and v)
            self.web_resources_status.delete("1.0", tk.END)
            self.web_resources_status.insert(
                tk.END,
                f"Feed refresh complete.\n"
                f"Loaded {segment_count} segments from {enabled_count} enabled sources.\n"
                f"Ticker will rotate through sources every 15 seconds.\n"
            )
        except Exception as e:
            self.web_resources_status.delete("1.0", tk.END)
            self.web_resources_status.insert(tk.END, f"Feed refresh error: {str(e)}\n")

    def show_operations_screen(self):
        messagebox.showinfo("Disabled in Minimal Mode", "Operations screens are disabled.")
        self.show_main_menu()

    def show_operations_work_orders(self):
        self.show_operations_screen()

    def show_operations_dispatch(self):
        self.show_operations_screen()

    def show_operations_quality(self):
        self.show_operations_screen()

    def show_operations_support(self):
        self.show_operations_screen()

    def show_operations_custom_configurations(self):
        self.show_operations_screen()

    def show_estimator_screen(self):
        self.show_main_menu()

    def show_legal_matters_screen(self):
        self.show_main_menu()

    def get_extra_nav_actions(self):
        """Hook for slices to inject additional header nav buttons.
        Return list of (label, command, bg_color, hover_color)."""
        return []

    def get_command_center_slice_buttons(self):
        """Hook for slices to add buttons to the command center bottom bar.
        Return list of (label, command, bg_color)."""
        return []

    def build_scheduler_matter_panel(self, parent):
        """Hook for slices to inject a Matter selector into the scheduler form."""
        pass

    def get_record_zone4_extra_left_buttons(self):
        """Hook for slices to add buttons to the record maintenance CRUD bar.
        Return list of dicts with keys: text, command, bg, fg (optional)."""
        return []

    def on_record_maintenance_table_opened(self, table_name):
        """Hook called after a table is fully loaded in Record Maintenance.
        Slices use this to show/hide context-specific buttons in zone4."""
        _ = table_name

    def show_ite_csv_import_screen(self):
        """Stub — overridden by slices that provide CSV import."""
        messagebox.showinfo("Not Available",
                            "CSV import is not enabled in this build.")

    def on_scheduler_appointment_saved(self, planning_item_id):
        """Hook called after a planning item is committed — slices use this to
        save cross-reference records (e.g., matter-to-appointment links)."""
        _ = planning_item_id

    def _sanitize_machine_name(self, value):
        return str(value or "").strip().lower().replace(" ", "_")

    def _compose_build_config_from_profile(self, profile_name, customer_name, output_name):
        _ = (profile_name, customer_name, output_name)
        return {}

    def render_logistics_subscreen(self, active_label, header_text, detail_lines):
        self.show_operations_screen()

    def show_logistics_screen(self):
        self.show_operations_screen()

    def show_supplier_links_screen(self):
        self.show_operations_screen()

    def show_supplier_item_entry_screen(self):
        self.show_operations_screen()

    def extract_supplier_asin(self, product_url):
        _ = product_url
        return ""

    def get_party_records(self, table_name="peo", entity_type=None):
        _ = (table_name, entity_type)
        return []

    def ensure_ledger_coa_assignment_schema(self):
        return True

    def ensure_ledger_workflow_schema(self):
        return True

    def get_bank_account_options(self, account_options):
        _ = account_options
        return []

    def pick_default_bank_option(self, bank_options):
        _ = bank_options
        return ""

    def pick_offset_account_option(self, bank_option):
        _ = bank_option
        return ""

    def get_account_option_by_id(self, account_id):
        _ = account_id
        return ""

    def is_ledger_money_out_selection(self, direction_value):
        _ = direction_value
        return False

    def get_p_coa_accounts(self):
        return []

    def get_coa_account_options(self):
        return []

    def get_coa_option_by_id(self, account_id):
        _ = account_id
        return ""

    def resolve_coa_account_display(self, raw_value):
        return "" if raw_value is None else str(raw_value)

    def set_peo_coa_mapping(self, peo_id, coa_id, mapping_type="Asset"):
        """Create or update a mapping from a peo to a CoA account."""
        owner = self.get_active_owner_user()
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO peo_to_coa_mapping
                  (owner_user_id, peo_id, coa_id, mapping_type)
                VALUES (?, ?, ?, ?)
                """,
                (owner, int(peo_id), int(coa_id), mapping_type),
            )
            conn.commit()
            cursor.close()
            conn.close()
            return True
        except Exception as e:
            self.log_error(f"set_peo_coa_mapping: {e}")
            return False

    def get_coa_mapping_for_peo(self, peo_id):
        """Get the CoA accounts mapped to a peo entity (returns list of (coa_id, coa_number, coa_name, mapping_type))."""
        owner = self.get_active_owner_user()
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT m.coa_id, c.acct_number, c.acct_name, m.mapping_type
                FROM peo_to_coa_mapping m
                LEFT JOIN p_coa c ON c.id = m.coa_id
                WHERE m.owner_user_id = ? AND m.peo_id = ?
                ORDER BY m.coa_id ASC
                """,
                (owner, int(peo_id)),
            )
            results = cursor.fetchall()
            cursor.close()
            conn.close()
            return results
        except Exception as e:
            self.log_error(f"get_coa_mapping_for_peo: {e}")
            return []

    def get_peo_by_coa_mapping(self, coa_id):
        """Get all peo entities mapped to a specific CoA account (returns list of (peo_id, peo_name, mapping_type))."""
        owner = self.get_active_owner_user()
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT m.peo_id, p.name, m.mapping_type
                FROM peo_to_coa_mapping m
                LEFT JOIN peo p ON p.peo_id = m.peo_id
                WHERE m.owner_user_id = ? AND m.coa_id = ?
                ORDER BY p.name COLLATE NOCASE ASC
                """,
                (owner, int(coa_id)),
            )
            results = cursor.fetchall()
            cursor.close()
            conn.close()
            return results
        except Exception as e:
            self.log_error(f"get_peo_by_coa_mapping: {e}")
            return []

    def post_money_transaction_to_coa(self, conn, tx_id, tx_date, source_peo_id, destination_peo_id, amount_text, tx_kind):
        """Create CoA postings (journal entries) for a money transaction based on peo-to-coa mappings."""
        owner = self.get_active_owner_user()
        try:
            amount_value = Decimal(str(amount_text or "0.00"))
            cursor = conn.cursor()
            
            # Get source and destination CoA mappings
            source_mappings = self.get_coa_mapping_for_peo(source_peo_id) if source_peo_id else []
            dest_mappings = self.get_coa_mapping_for_peo(destination_peo_id) if destination_peo_id else []
            
            # Treat Deposit/Charge as inflow to selected account and Check/Payment as outflow.
            tx_kind_name = str(tx_kind or "").strip()
            is_inflow = tx_kind_name in ("Deposit", "Charge")

            # For each mapping pair, create balanced journal entry
            if is_inflow:
                # Inflow: credit comes FROM source, debit goes TO destination
                for dest_coa_id, _dest_acct_num, dest_acct_name, _ in dest_mappings:
                    cursor.execute(
                        """
                        INSERT INTO money_to_coa_postings
                          (owner_user_id, tx_id, coa_id, debit_amount, credit_amount, description, posting_date)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            owner,
                            int(tx_id),
                            int(dest_coa_id),
                            f"{amount_value:.2f}",
                            None,
                            f"{tx_kind_name or 'Deposit'} to {dest_acct_name}",
                            tx_date,
                        ),
                    )
                for source_coa_id, _source_acct_num, source_acct_name, _ in source_mappings:
                    cursor.execute(
                        """
                        INSERT INTO money_to_coa_postings
                          (owner_user_id, tx_id, coa_id, debit_amount, credit_amount, description, posting_date)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            owner,
                            int(tx_id),
                            int(source_coa_id),
                            None,
                            f"{amount_value:.2f}",
                            f"{tx_kind_name or 'Deposit'} from {source_acct_name}",
                            tx_date,
                        ),
                    )
            else:
                # Outflow: debit comes FROM source, credit goes TO destination
                for source_coa_id, _source_acct_num, source_acct_name, _ in source_mappings:
                    cursor.execute(
                        """
                        INSERT INTO money_to_coa_postings
                          (owner_user_id, tx_id, coa_id, debit_amount, credit_amount, description, posting_date)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            owner,
                            int(tx_id),
                            int(source_coa_id),
                            f"{amount_value:.2f}",
                            None,
                            f"{tx_kind_name or 'Check'} from {source_acct_name}",
                            tx_date,
                        ),
                    )
                for dest_coa_id, _dest_acct_num, dest_acct_name, _ in dest_mappings:
                    cursor.execute(
                        """
                        INSERT INTO money_to_coa_postings
                          (owner_user_id, tx_id, coa_id, debit_amount, credit_amount, description, posting_date)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            owner,
                            int(tx_id),
                            int(dest_coa_id),
                            None,
                            f"{amount_value:.2f}",
                            f"{tx_kind_name or 'Check'} to {dest_acct_name}",
                            tx_date,
                        ),
                    )
        except Exception as e:
            self.log_error(f"post_money_transaction_to_coa: {e}")

    def ensure_po_tables(self):
        return True

    def get_vendor_records(self):
        return []

    def get_po_vendor_details(self, provider_id):
        _ = provider_id
        return {}

    def get_provider_things(self, provider_id):
        _ = provider_id
        return []

    def get_legacy_orphan_things(self, limit=200):
        _ = limit
        return []

    def parse_gl_account_id(self, gl_label):
        try:
            return int(str(gl_label).split("-", 1)[0].strip())
        except Exception:
            return None

    def build_next_po_number(self):
        return "PO-DISABLED"

    def get_po_headers(self, status_filter=None):
        _ = status_filter
        return []

    def approve_po(self, po_id):
        _ = po_id
        return False

    def reject_po(self, po_id):
        _ = po_id
        return False
    def create_sidebar_with_zones(self, container, width=280, bg="#228b22"):
        """Create a left sidebar with Zone 1 (content) and Zone 2 (bottom controls)."""
        sidebar = tk.Frame(
            container,
            width=width,
            bg=bg,
            highlightthickness=1,
            highlightbackground=self.theme_green_line,
        )
        sidebar.pack(side="left", fill="y")

        zone1 = tk.Frame(sidebar, bg=bg)
        zone1.pack(side="top", fill="both", expand=True)

        zone2 = tk.Frame(sidebar, bg=bg)
        zone2.pack(side="bottom", fill="x", pady=(0, 10))

        return sidebar, zone1, zone2

    def build_sidebar_actions(self, zone2, back_command, back_text="BACK", padx=15):
        """Render standard bottom sidebar actions for navigation consistency."""
        tk.Button(
            zone2,
            text=back_text,
            width=20,
            command=back_command,
            bg="#f39c12",
            fg="white",
        ).pack(pady=(0, 6), padx=padx)
        tk.Button(
            zone2,
            text="LOGOUT",
            width=20,
            command=self.logout,
            bg="#c0392b",
            fg="white",
        ).pack(pady=6, padx=padx)

    def build_header_row(self, parent, header_text, bg, fg="white", padx=16, pady=(12, 0), show_logo=False):
        """Render a compact, reusable header row with optional logo."""
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", padx=padx, pady=pady)
        tk.Label(row, text=header_text, fg=fg, bg=bg, font=("Helvetica", 12, "bold")).pack(side="left", anchor="w")
        if show_logo:
            self.add_logo_to_frame(row, bg=bg, padx=(0, 0), pady=0)
        return row

    def create_zone_action_panel(self, parent, bg="#cfe8cf", padx=20, pady=(10, 10), height=50, bd=1, relief="ridge"):
        """Create a standard fixed-height footer/action panel for zone screens."""
        panel = tk.Frame(parent, bg=bg, height=height, bd=bd, relief=relief)
        panel.pack(fill="x", padx=padx, pady=pady)
        panel.pack_propagate(False)
        return panel

    def build_right_action_button(
        self,
        parent,
        text,
        command,
        width=10,
        bg="#1e8449",
        fg="white",
        activebackground=None,
        padx=10,
        pady=6,
        font=None,
    ):
        """Create a standard right-aligned action button."""
        options = {
            "text": text,
            "width": width,
            "command": command,
            "bg": bg,
            "fg": fg,
        }
        if font is not None:
            options["font"] = font
        if activebackground is not None:
            options["activebackground"] = activebackground
            options["activeforeground"] = "white"
        btn = tk.Button(parent, **options)
        btn.pack(side="right", padx=padx, pady=pady)
        return btn

    def build_maintenance_crud_bar(self, parent, bg, left_buttons, right_buttons=None, padx=10, pady=(6, 4), group_gap=6):
        """Render a consistent maintenance CRUD/action bar with left and right button groups."""
        bar = tk.Frame(parent, bg=bg)
        bar.pack(fill="x", padx=padx, pady=pady)

        left_group = tk.Frame(bar, bg=bg)
        left_group.pack(side="left", padx=(0, group_gap))

        right_group = tk.Frame(bar, bg=bg)
        right_group.pack(side="right", padx=(group_gap, 0))

        created = {}

        def _execute_crud_button(label, action):
            try:
                stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                line = f"[{stamp}] CRUD_BUTTON: {label}\n"
                try:
                    with open("/tmp/button_click_diag.txt", "a") as f:
                        f.write(line)
                    local_diag = os.path.join(os.path.dirname(os.path.abspath(__file__)), "button_click_diag.txt")
                    with open(local_diag, "a") as f2:
                        f2.write(line)
                except Exception:
                    pass

                if hasattr(self, "call_popup_status_var") and getattr(self, "call_popup_status_var", None) is not None:
                    try:
                        self.call_popup_status_var.set(f"Button pressed: {label}")
                    except Exception:
                        pass

                if not callable(action):
                    return None
                return action()
            except Exception as e:
                try:
                    self.log_error(f"CRUD button '{label}' failed: {e}")
                except Exception:
                    pass
                messagebox.showerror("Button Action Error", f"{label} failed: {e}")
                return None

        def _add_button(group, spec, is_right_group=False):
            options = dict(spec or {})
            text = options.pop("text", "")
            command = options.pop("command", None)
            btn = tk.Button(
                group,
                text=text,
                command=lambda t=text, c=command: _execute_crud_button(t, c),
                bg=options.pop("bg", "#1f5f8b"),
                fg=options.pop("fg", "white"),
                relief=options.pop("relief", "flat"),
                font=options.pop("font", ("Helvetica", 10, "bold")),
                padx=options.pop("padx", 12),
                pady=options.pop("pady", 6),
                cursor=options.pop("cursor", "hand2"),
                **options,
            )
            btn.pack(side="left", padx=(6, 0) if is_right_group else (0, 6))
            created[text] = btn
            return btn

        for spec in left_buttons or []:
            _add_button(left_group, spec, is_right_group=False)

        for spec in right_buttons or []:
            _add_button(right_group, spec, is_right_group=True)

        return bar, left_group, right_group, created

    def build_nav_screen_layout(self, sidebar_title, sidebar_subtitle, nav_items, back_command, header_text, active_label=None):
        """Screen Type A: sidebar navigation + right content panel."""
        if not self.prepare_screen():
            return None

        container = tk.Frame(self.root, bg=self.theme_green_mid)
        container.pack(expand=True, fill="both")

        header = tk.Frame(container, bg=self.theme_green_mid)
        header.pack(fill="x")
        self.build_header_row(header, header_text, bg=self.theme_green_mid, fg="white", padx=16, pady=(12, 0), show_logo=False)

        _sidebar, zone1, zone2 = self.create_sidebar_with_zones(container, width=280, bg=self.theme_green_dark)
        tk.Label(zone1, text=sidebar_title, fg="white", bg=self.theme_green_dark, font=("Helvetica", 12, "bold")).pack(pady=20)
        tk.Label(zone1, text=sidebar_subtitle, fg=self.theme_green_light, bg=self.theme_green_dark, font=("Helvetica", 12, "bold")).pack(pady=(0, 10))
        for label, callback in nav_items:
            is_active = (active_label is not None and label == active_label)
            bg = "#2980b9" if is_active else self.theme_green_dark
            fg = "white" if is_active else "#cfe8cf"
            tk.Button(
                zone1,
                text=label,
                width=24,
                anchor="w",
                command=callback,
                bg=bg,
                fg=fg,
                activebackground=self.theme_green_mid,
                activeforeground="white",
                bd=0,
                font=("Helvetica", 12),
            ).pack(anchor="center", padx=15, pady=3)

        self.build_sidebar_actions(zone2, back_command=back_command, back_text="BACK", padx=15)

        main_area = tk.Frame(container, bg=self.theme_green_light)
        main_area.pack(side="right", expand=True, fill="both")

        header = tk.Frame(
            main_area,
            bg="#cfe8cf",
            height=60,
            highlightthickness=1,
            highlightbackground=self.theme_green_line,
        )
        header.pack(side="top", fill="x")
        self.build_header_row(header, header_text, bg="#cfe8cf", fg="#1b4332", padx=20, pady=12, show_logo=True)

        body = tk.Frame(main_area, bg=self.theme_green_light)
        body.pack(expand=True, fill="both", padx=20, pady=15)
        return {"container": container, "main_area": main_area, "body": body}

    def build_zone_only_layout(self):
        """Screen Type B: full-width zone stack (no sidebar)."""
        if not self.prepare_screen():
            return None

        container = tk.Frame(self.root, bg="#e6f4e6")
        container.pack(expand=True, fill="both")

        right_panel = tk.Frame(container, bg="#e6f4e6", height=800)
        right_panel.pack(fill="both", expand=True)
        right_panel.pack_propagate(False)
        return {"container": container, "right_panel": right_panel}

    def render_wrapped_fields(self, parent, fields, empty_message="No data.", max_cols=4):
        """Render name/value fields left-to-right with wrapping into new rows."""
        parent_bg = parent.cget("bg") if hasattr(parent, "cget") else "#f7f7f7"
        for child in parent.winfo_children():
            child.destroy()

        if not fields:
            tk.Label(parent, text=empty_message, bg=parent_bg, fg="#7f8c8d", font=("Helvetica", 12, "italic")).pack(anchor="w", padx=8, pady=8)
            return

        grid = tk.Frame(parent, bg=parent_bg)
        grid.pack(fill="both", expand=True, padx=4, pady=2)

        for col in range(max_cols):
            grid.grid_columnconfigure(col, weight=1, uniform="wrapped_fields")

        for idx, (field, value) in enumerate(fields):
            row = idx // max_cols
            col = idx % max_cols
            value_text = '' if value is None else str(value)
            cell = tk.Label(
                grid,
                text=f"{field}: {value_text}",
                bg=parent_bg,
                fg="#1b4332",
                font=self.right_panel_font,
                anchor="w",
                justify="left"
            )
            cell.grid(row=row, column=col, sticky="ew", padx=8, pady=2)

    def build_accounting_sidebar(self, container, active_screen):
        sidebar, zone1, zone2 = self.create_sidebar_with_zones(container, width=280, bg="#228b22")
        tk.Label(zone1, text="1.2 Cash Ledger Transactions", fg="white", bg="#228b22", font=("Helvetica", 12, "bold")).pack(pady=20)
        tk.Label(zone1, text="Cash Ledger", fg="#e6f4e6", bg="#228b22", font=("Helvetica", 12, "bold")).pack(pady=(0,10))
        tk.Label(zone1, text="Track and report cash transactions", fg="#cfe8cf", bg="#228b22", font=("Helvetica", 12), wraplength=220, justify="left").pack(padx=15, pady=10)
        options = [
            ("Entry", self.show_ledger_entry_screen),
            ("Ledger Rows", self.show_ledger_list_screen),
            ("Cash Position", self.show_cash_flow_report_screen),
            ("Trial Balance", self.show_trial_balance_screen),
            ("Net Worth", self.show_net_worth_screen),
        ]
        for label, callback in options:
            bg = "#2980b9" if label == active_screen else "#228b22"
            fg = "white" if label == active_screen else "#cfe8cf"
            tk.Button(zone1, text=label, width=24, anchor="center", command=callback, bg=bg, fg=fg, activebackground="#2f6f2f", activeforeground="white", bd=0, font=("Helvetica", 12)).pack(anchor="center", padx=15, pady=3)
        self.build_sidebar_actions(zone2, back_command=self.show_main_menu, back_text="BACK", padx=15)
        return sidebar

    def show_ledger_entry_screen(self):
        self.show_money_workspace_screen()

    def refresh_ledger_recent_entries(self, limit=20):
        _ = limit
        return []

    def get_ledger_rows(self):
        return []

    def parse_account_id_from_option(self, option_value):
        try:
            return int(str(option_value).split("-", 1)[0].strip())
        except Exception:
            return None

    def get_ledger_running_rows(self, account_id, limit=2000):
        _ = (account_id, limit)
        return []

    def get_accounts_with_ledger_activity(self):
        return []

    def get_cash_flow_summary(self):
        return []

    def get_account_balances(self):
        return []

    def account_family_from_number(self, acct_number):
        _ = acct_number
        return ""

    def is_cash_like_account(self, acct_number, acct_name):
        _ = (acct_number, acct_name)
        return False

    def format_currency(self, value):
        try:
            return f"{Decimal(str(value or 0)):.2f}"
        except Exception:
            return "0.00"

    def show_ledger_list_screen(self):
        self.show_money_workspace_screen()

    def show_cash_flow_report_screen(self):
        self.show_money_workspace_screen()

    def show_trial_balance_screen(self):
        self.show_money_workspace_screen()

    def show_net_worth_screen(self):
        self.show_money_workspace_screen()

    def clear_ledger_form(self):
        if hasattr(self, "ledger_amount_var"):
            self.ledger_amount_var.set("")
        if hasattr(self, "ledger_memo_var"):
            self.ledger_memo_var.set("")

    def show_financial_entry_screen(self):
        self.show_money_workspace_screen()
    def show_record_maintenance(self):
        if not self.ensure_logged_in():
            return
        self.current_screen_id = "RECORD_MAINTENANCE"
        self.alamode_full_width_mode = False
        self.root.unbind('<Return>')
        for widget in self.root.winfo_children():
            widget.destroy()

        container = tk.Frame(self.root, bg="#2f6f2f")
        container.pack(expand=True, fill="both")

        table_names = self.get_record_maintenance_table_names()
        ordered_rows = self.get_record_maintenance_sidebar_rows(table_names)
        self.record_maintenance_table_rows = ordered_rows
        self.record_maintenance_listbox_tables = [actual for _display, actual in ordered_rows if actual]

        self.build_record_maintenance_right_panel(container)
        self.root.update()

    def show_record_maintenance_table_chooser(self):
        rows = list(getattr(self, "record_maintenance_table_rows", []))
        if not rows:
            table_names = self.get_record_maintenance_table_names()
            rows = self.get_record_maintenance_sidebar_rows(table_names)
            self.record_maintenance_table_rows = rows
            self.record_maintenance_listbox_tables = [actual for _display, actual in rows if actual]
        if not rows:
            messagebox.showwarning("No Tables", "No record-maintenance tables are available.")
            return

        chooser = tk.Toplevel(self.root)
        chooser.title("Select Table")
        chooser.configure(bg="#0e1726")
        chooser.resizable(False, False)
        chooser.transient(self.root)
        chooser.grab_set()

        shell = tk.Frame(chooser, bg="#0e1726", padx=14, pady=12)
        shell.pack(fill="both", expand=True)

        tk.Label(
            shell,
            text="Select a table to edit:",
            bg="#0e1726",
            fg="black",
            font=("Helvetica", 11, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 8))

        listbox = tk.Listbox(shell, height=min(12, max(6, len(rows))), font=("Helvetica", 10), bg="white", fg="black", selectbackground="#1f5f8b", selectforeground="white", activestyle='none')
        listbox.pack(fill="both", expand=True)
        mapped_tables = []
        for display_name, actual_table in rows:
            listbox.insert(tk.END, display_name)
            mapped_tables.append(actual_table)

        if mapped_tables:
            listbox.selection_set(0)

        def open_selected(_event=None):
            idx = listbox.curselection()
            if not idx:
                return
            table_name = mapped_tables[idx[0]]
            chooser.destroy()
            self.open_record_maintenance_table(table_name)

        listbox.bind('<Double-Button-1>', open_selected)

        buttons = tk.Frame(shell, bg="#0e1726")
        buttons.pack(fill="x", pady=(8, 0))
        tk.Button(buttons, text="Open", command=open_selected, bg="#1e8449", fg="white", relief="flat", padx=12, pady=5).pack(side="left")
        tk.Button(buttons, text="Cancel", command=chooser.destroy, bg="#7f8c8d", fg="white", relief="flat", padx=12, pady=5).pack(side="right")

    def build_record_maintenance_sidebar(self, container):
        sidebar, zone1, zone2 = self.create_sidebar_with_zones(container, width=280, bg="#228b22")
        tk.Label(zone1, text="1.1 Record Maintenance", fg="white", bg="#228b22", font=("Helvetica", 12, "bold")).pack(pady=20)

        self.table_listbox = tk.Listbox(zone1, font=("Times Roman", 12), bg="#e6f4e6", activestyle='none')
        self.table_listbox.pack(fill="both", expand=True, padx=12, pady=10)
        self.table_listbox.bind('<<ListboxSelect>>', self.on_table_select)

        table_names = self.get_record_maintenance_table_names()
        ordered_rows = self.get_record_maintenance_sidebar_rows(table_names)
        self.record_maintenance_listbox_tables = []
        if not ordered_rows:
            err = getattr(self, 'last_table_discovery_error', '')
            self.table_listbox.insert(tk.END, "    No tables found.")
            self.record_maintenance_listbox_tables.append(None)
            if err:
                self.table_listbox.insert(tk.END, "    SQLite database unavailable.")
                self.record_maintenance_listbox_tables.append(None)
                self.table_listbox.insert(tk.END, "    Verify pi_assistant.db exists, then reopen 1.1.")
                self.record_maintenance_listbox_tables.append(None)
        else:
            for display_name, actual_table in ordered_rows:
                self.table_listbox.insert(tk.END, f"    {display_name}")
                self.record_maintenance_listbox_tables.append(actual_table)

        tk.Button(zone2, text="BACKUP", width=20, command=self.backup_app_to_flash_drive, bg="#16a085", fg="white").pack(pady=(0, 4), padx=12)
        tk.Label(
            zone2,
            text="First backup: TASKS > Format Backup drive\nReplacement system: TASKS > Recover Data From Backup",
            bg="#e6f4e6",
            fg="#1f5f8b",
            font=("Helvetica", 9, "bold"),
            wraplength=220,
            justify="center",
        ).pack(pady=(0, 8), padx=12)
        self.build_sidebar_actions(zone2, back_command=self.show_main_menu, back_text="BACK", padx=12)

        return sidebar

    def get_flash_drive_mount_points(self):
        """Return candidate external drive mount points for the current user."""
        user_name = os.getenv("USER", "")
        candidates = []
        base_paths = [
            os.path.join("/media", user_name) if user_name else "/media",
            os.path.join("/run/media", user_name) if user_name else "/run/media",
        ]
        for base_path in base_paths:
            if not os.path.isdir(base_path):
                continue
            try:
                for child in sorted(os.listdir(base_path)):
                    mount_path = os.path.join(base_path, child)
                    if os.path.isdir(mount_path):
                        candidates.append(mount_path)
            except Exception:
                continue
        # De-duplicate while preserving order.
        seen = set()
        ordered = []
        for mount_path in candidates:
            if mount_path in seen:
                continue
            seen.add(mount_path)
            ordered.append(mount_path)
        return ordered

    def get_mount_device(self, mount_path):
        """Resolve mounted block device path for a mount point."""
        try:
            result = subprocess.run(
                ["findmnt", "-no", "SOURCE", "--target", str(mount_path)],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
            device = (result.stdout or "").strip()
            return device or None
        except Exception:
            return None

    def get_block_device_label(self, device_path):
        """Read current filesystem label for a block device."""
        if not device_path:
            return ""
        try:
            result = subprocess.run(
                ["lsblk", "-no", "LABEL", str(device_path)],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
            return (result.stdout or "").strip()
        except Exception:
            return ""

    def get_backup_layout_paths(self, mount_path):
        root_dir = os.path.join(mount_path, BACKUP_ROOT_DIR)
        archives_dir = os.path.join(root_dir, BACKUP_ARCHIVE_DIR)
        manifests_dir = os.path.join(root_dir, BACKUP_MANIFEST_DIR)
        marker_path = os.path.join(root_dir, BACKUP_DRIVE_MARKER)
        return {
            "root": root_dir,
            "archives": archives_dir,
            "manifests": manifests_dir,
            "marker": marker_path,
        }

    def has_valid_backup_layout(self, mount_path):
        paths = self.get_backup_layout_paths(mount_path)
        # Backward compatible check: older backup drives may not have manifests
        # or marker files yet, but should still be treated as prepared.
        if not os.path.isdir(paths["root"]):
            return False
        if not os.path.isdir(paths["archives"]):
            return False
        if not os.path.isdir(paths["manifests"]):
            return True
        if not os.path.isfile(paths["marker"]):
            return True
        try:
            with open(paths["marker"], "r", encoding="utf-8") as f:
                payload = json.load(f)
            if not isinstance(payload, dict):
                return True
            return bool(payload.get("backup_root") in (None, BACKUP_ROOT_DIR))
        except Exception:
            return True

    def has_backup_artifacts(self, mount_path):
        """Detect legacy backup content even when newer layout markers are missing."""
        candidate_dirs = [
            str(mount_path),
            os.path.join(str(mount_path), BACKUP_ROOT_DIR),
            os.path.join(str(mount_path), BACKUP_ROOT_DIR, BACKUP_ARCHIVE_DIR),
            os.path.join(str(mount_path), BACKUP_ROOT_DIR, BACKUP_MANIFEST_DIR),
        ]
        for folder in candidate_dirs:
            if not os.path.isdir(folder):
                continue
            try:
                for name in os.listdir(folder):
                    item = str(name or "").strip()
                    if not item:
                        continue
                    lower_name = item.lower()
                    if "_backup_" in lower_name and lower_name.endswith(".tar.gz"):
                        return True
                    if lower_name.startswith("backup_") and lower_name.endswith(".json"):
                        return True
                    if item == BACKUP_DRIVE_MARKER:
                        return True
            except Exception:
                continue
        return False

    def write_backup_layout_marker(self, mount_path):
        paths = self.get_backup_layout_paths(mount_path)
        payload = {
            "backup_root": BACKUP_ROOT_DIR,
            "label": BACKUP_DRIVE_LABEL,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "owner_user": self.session_user or OWNER_USER_ID,
            "app": COMPANY_NAME,
        }
        with open(paths["marker"], "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.write("\n")

    def ensure_backup_layout(self, mount_path):
        paths = self.get_backup_layout_paths(mount_path)
        os.makedirs(paths["archives"], exist_ok=True)
        os.makedirs(paths["manifests"], exist_ok=True)
        if not os.path.isfile(paths["marker"]):
            self.write_backup_layout_marker(mount_path)
        return paths

    def find_preferred_backup_mount(self, mount_points):
        for mount_path in mount_points:
            if self.has_valid_backup_layout(mount_path):
                return mount_path
        for mount_path in mount_points:
            if self.has_backup_artifacts(mount_path):
                return mount_path
        for mount_path in mount_points:
            if os.path.basename(str(mount_path)).strip().lower() == BACKUP_DRIVE_LABEL.lower():
                return mount_path
        return mount_points[0] if mount_points else None

    def format_backup_drive(self, device_path):
        """Attempt to format and relabel drive for dedicated backups."""
        udisksctl = shutil.which("udisksctl")
        if not udisksctl:
            return False, "udisksctl is not available on this system."
        try:
            subprocess.run([udisksctl, "unmount", "-b", str(device_path)], capture_output=True, text=True, check=False, timeout=20)
            result = subprocess.run(
                [udisksctl, "format", "-b", str(device_path), "--type", "vfat", "--label", BACKUP_DRIVE_LABEL],
                capture_output=True,
                text=True,
                check=False,
                timeout=180,
            )
            if result.returncode != 0:
                detail = (result.stderr or result.stdout or "unknown format error").strip()
                return False, detail
            return True, "Drive formatted and labeled successfully."
        except Exception as e:
            return False, str(e)

    def initialize_backup_drive(self, mount_path, force_format=False):
        """First-use setup for dedicated backup drive."""
        device_path = self.get_mount_device(mount_path)
        current_label = self.get_block_device_label(device_path)
        existing_layout = self.has_valid_backup_layout(mount_path) or self.has_backup_artifacts(mount_path)

        if force_format:
            if not device_path:
                messagebox.showerror("Drive Error", "Unable to resolve flash drive device path. Please reinsert the drive and try again.")
                return False
            ok, detail = self.format_backup_drive(device_path)
            if not ok:
                messagebox.showerror(
                    "Format Failed",
                    "Automatic format failed.\n\n"
                    "Please format the drive manually as FAT32 and label it 'Backups', then retry.\n\n"
                    f"Details: {detail}"
                )
                return False
        elif str(current_label or "").strip().lower() != BACKUP_DRIVE_LABEL.lower() and not existing_layout:
            proceed = messagebox.askyesno(
                "Format Backup Drive",
                "This looks like a first-time backup setup.\n\n"
                f"Expected drive label: {BACKUP_DRIVE_LABEL}\n"
                f"Current label: {current_label or '(none)'}\n\n"
                "The app will format this drive, label it 'Backups', and create backup folders.\n"
                "All existing files on that drive may be erased.\n\n"
                "Continue?"
            )
            if not proceed:
                return False

            if not device_path:
                messagebox.showerror("Drive Error", "Unable to resolve flash drive device path. Please reinsert the drive and try again.")
                return False

            ok, detail = self.format_backup_drive(device_path)
            if not ok:
                messagebox.showerror(
                    "Format Failed",
                    "Automatic format failed.\n\n"
                    "Please format the drive manually as FAT32 and label it 'Backups', then retry.\n\n"
                    f"Details: {detail}"
                )
                return False

        # Use freshest mount selection after potential format/remount.
        refreshed_mounts = self.get_flash_drive_mount_points()
        mount_target = self.find_preferred_backup_mount(refreshed_mounts) or mount_path
        try:
            self.ensure_backup_layout(mount_target)
            return True
        except Exception as e:
            messagebox.showerror("Backup Setup Error", f"Unable to create backup directories: {e}")
            return False

    def prepare_backup_drive_task(self):
        """Run backup-drive setup without creating an archive."""
        if not self.ensure_logged_in():
            return

        mount_points = self.get_flash_drive_mount_points()
        if not mount_points:
            messagebox.showwarning(
                "Flash Drive Required",
                "Insert a flash drive, wait for it to mount, then choose Prepare Backup Drive again."
            )
            return

        target_mount = self.find_preferred_backup_mount(mount_points)
        if not target_mount:
            messagebox.showwarning("Flash Drive Required", "No mounted flash drive was found.")
            return

        if self.has_valid_backup_layout(target_mount):
            paths = self.get_backup_layout_paths(target_mount)
            messagebox.showinfo(
                "Backup Drive Ready",
                "This drive is already prepared for backups.\n\n"
                f"Root:\n{paths['root']}"
            )
            return

        if not self.initialize_backup_drive(target_mount):
            return

        refreshed_mounts = self.get_flash_drive_mount_points()
        prepared_mount = self.find_preferred_backup_mount(refreshed_mounts) or target_mount
        paths = self.get_backup_layout_paths(prepared_mount)
        messagebox.showinfo(
            "Backup Drive Prepared",
            "Backup drive setup completed.\n\n"
            f"Root:\n{paths['root']}\n\n"
            "You can now run BACKUP."
        )

    def backup_app_to_flash_drive(self, confirm_before_backup=True):
        """Create a full app backup archive on an inserted flash drive."""
        if not self.ensure_logged_in():
            return False

        mount_points = self.get_flash_drive_mount_points()
        if not mount_points:
            retry = messagebox.askretrycancel(
                "Flash Drive Required",
                "No mounted flash drive was found.\n\n"
                "Insert/reinsert the drive, wait for it to mount, then click Retry.\n\n"
                "Expected mount path examples:\n"
                "  /media/<user>/<DriveName>\n"
                "  /run/media/<user>/<DriveName>"
            )
            if not retry:
                messagebox.showinfo("Backup Not Started", "Backup was not started.")
                return False
            mount_points = self.get_flash_drive_mount_points()
            if not mount_points:
                messagebox.showwarning("Backup Not Started", "Drive still not detected. Backup was not started.")
                return False

        target_mount = self.find_preferred_backup_mount(mount_points)
        if not target_mount:
            messagebox.showwarning("Backup Not Started", "No mounted flash drive was found. Backup was not started.")
            return False

        if not self.has_valid_backup_layout(target_mount) and self.has_backup_artifacts(target_mount):
            try:
                self.ensure_backup_layout(target_mount)
            except Exception as e:
                messagebox.showerror("Backup Layout Error", f"Unable to prepare backup directories on previously used drive: {e}")
                return False

        if not self.has_valid_backup_layout(target_mount):
            setup_ok = messagebox.askyesno(
                "Initialize Backup Drive",
                "First-time backup drive setup is required.\n\n"
                "1) Insert a new flash drive.\n"
                f"2) Dedicate it to backups only (label: {BACKUP_DRIVE_LABEL}).\n"
                "3) The app will format (if needed) and create backup directories.\n\n"
                "Proceed with setup now?"
            )
            if not setup_ok:
                messagebox.showinfo("Backup Canceled", "Backup canceled before drive initialization.")
                return False
            force_format = messagebox.askyesno(
                "Standardize Drive Format",
                "Do you want to fully format this drive now to match the backup standard?\n\n"
                "Choose Yes to erase the drive and rebuild the expected backup layout.\n"
                "Choose No to keep existing files and only create/repair backup folders."
            )
            if not self.initialize_backup_drive(target_mount, force_format=force_format):
                messagebox.showwarning("Backup Not Completed", "Backup setup did not complete.")
                return False
            mount_points = self.get_flash_drive_mount_points()
            target_mount = self.find_preferred_backup_mount(mount_points) or target_mount

        # Before every backup, verify required directory layout exists.
        try:
            layout = self.ensure_backup_layout(target_mount)
        except Exception as e:
            messagebox.showerror("Backup Layout Error", f"Required backup directories are missing or inaccessible: {e}")
            return False

        app_dir = os.path.dirname(os.path.abspath(__file__))
        app_name = os.path.basename(app_dir.rstrip(os.sep)) or "Alamode"
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = os.path.join(layout["archives"], f"{app_name}_backup_{stamp}.tar.gz")
        manifest_path = os.path.join(layout["manifests"], f"backup_{stamp}.json")

        if confirm_before_backup:
            proceed = messagebox.askyesno(
                "Create Backup",
                "Backup will write to:\n"
                f"{target_mount}\n\n"
                f"File:\n{os.path.basename(backup_path)}\n\n"
                "Continue?"
            )
            if not proceed:
                messagebox.showinfo("Backup Canceled", "Backup canceled. No backup file was created.")
                return False

        try:
            with tarfile.open(backup_path, "w:gz") as archive:
                archive.add(app_dir, arcname=app_name, recursive=True)
            size_bytes = os.path.getsize(backup_path)
            size_mb = size_bytes / (1024 * 1024)
            try:
                with open(manifest_path, "w", encoding="utf-8") as f:
                    json.dump(
                        {
                            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            "operator": self.session_user or OWNER_USER_ID,
                            "archive_path": backup_path,
                            "archive_size_bytes": int(size_bytes),
                            "source_app_dir": app_dir,
                        },
                        f,
                        indent=2,
                    )
                    f.write("\n")
            except Exception as manifest_error:
                self.log_error(f"backup manifest write failed: {manifest_error}")
            messagebox.showinfo(
                "Backup Complete",
                f"Backup created successfully.\n\n"
                f"Path:\n{backup_path}\n\n"
                f"Size: {size_mb:.1f} MB"
            )
            return True
        except Exception as e:
            messagebox.showerror("Backup Error", f"Unable to create backup: {e}")
            return False

    def export_db_to_usb_for_alamode(self):
        """Copy pi_assistant.db to a USB drive for import on an Alamode Pi system."""
        if not self.ensure_logged_in():
            return

        db_path = self.get_sqlite_db_path()
        if not os.path.isfile(db_path):
            messagebox.showerror("Export Error", f"Database file not found:\n{db_path}")
            return

        mount_points = self.get_flash_drive_mount_points()
        if not mount_points:
            retry = messagebox.askretrycancel(
                "USB Drive Required",
                "No mounted USB drive was detected.\n\n"
                "Insert a USB drive, wait for it to mount, then click Retry.\n\n"
                "Expected mount paths:\n"
                "  /media/<user>/<DriveName>\n"
                "  /run/media/<user>/<DriveName>"
            )
            if not retry:
                return
            mount_points = self.get_flash_drive_mount_points()
            if not mount_points:
                messagebox.showwarning("Export Not Started", "USB drive still not detected.")
                return

        if len(mount_points) == 1:
            target_mount = mount_points[0]
        else:
            choice = self._pick_usb_mount_popup(mount_points)
            if not choice:
                return
            target_mount = choice

        if not os.access(target_mount, os.W_OK):
            messagebox.showerror(
                "Drive Not Writable",
                f"The selected drive is not writable:\n{target_mount}\n\n"
                "Check that the drive is not write-protected."
            )
            return

        counts = self._get_transfer_record_counts()
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        transfer_dir = os.path.join(target_mount, "AISS_Transfer")
        dest_db_name = f"zero_pi_export_{stamp}.db"
        dest_db_path = os.path.join(transfer_dir, dest_db_name)
        manifest_name = f"zero_pi_export_{stamp}_manifest.json"
        manifest_path = os.path.join(transfer_dir, manifest_name)

        size_mb = os.path.getsize(db_path) / (1024 * 1024)
        count_lines = "\n".join(
            f"  {tbl}: {cnt:,} records" for tbl, cnt in counts.items()
        )
        confirm = messagebox.askyesno(
            "Export DB to USB for Alamode",
            f"This will write a copy of the Pi Zero database to USB.\n\n"
            f"Destination drive:\n  {target_mount}\n\n"
            f"Folder on drive:\n  AISS_Transfer/\n\n"
            f"File:\n  {dest_db_name}\n\n"
            f"Source DB size: {size_mb:.1f} MB\n\n"
            f"Records included:\n{count_lines}\n\n"
            "On the Alamode Pi: use RECORD MAINTENANCE > USB IMPORT to load this file.\n\n"
            "Proceed with export?"
        )
        if not confirm:
            return

        try:
            os.makedirs(transfer_dir, exist_ok=True)
            shutil.copy2(db_path, dest_db_path)

            manifest = {
                "export_type": "pi_zero_to_alamode",
                "source_app": SYSTEM_ID,
                "source_db_name": os.path.basename(db_path),
                "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "operator": self.session_user or OWNER_USER_ID,
                "record_counts": counts,
                "dest_db_file": dest_db_name,
            }
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(manifest, f, indent=2)
                f.write("\n")

            dest_size_mb = os.path.getsize(dest_db_path) / (1024 * 1024)
            messagebox.showinfo(
                "Export Complete",
                f"Database exported successfully.\n\n"
                f"Location:\n{transfer_dir}\n\n"
                f"Files written:\n"
                f"  {dest_db_name} ({dest_size_mb:.1f} MB)\n"
                f"  {manifest_name}\n\n"
                "You can safely remove the USB drive and plug it into the Alamode Pi.\n"
                "On the Alamode system: RECORD MAINTENANCE > USB IMPORT."
            )
        except Exception as e:
            messagebox.showerror("Export Error", f"Export failed:\n{e}")

    def _get_transfer_record_counts(self):
        """Return {table: row_count} for the main data tables."""
        tables = ["peo", "pla", "ite", "qualifiers", "notes_ledger",
                  "planning_items", "p_coa", "money_transactions"]
        counts = {}
        conn = None
        try:
            conn = self._connect_sqlite()
            cursor = conn.cursor()
            for tbl in tables:
                try:
                    cursor.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
                        (tbl,)
                    )
                    if cursor.fetchone():
                        cursor.execute(f"SELECT COUNT(*) FROM {tbl}")
                        row = cursor.fetchone()
                        counts[tbl] = int((row or (0,))[0] or 0)
                except Exception:
                    pass
            cursor.close()
        except Exception:
            pass
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
        return counts

    def _pick_usb_mount_popup(self, mount_points):
        """Popup for user to select one USB mount when multiple are detected."""
        result = [None]
        popup = tk.Toplevel(self.root)
        popup.title("Select USB Drive")
        popup.configure(bg="#0e1726")
        popup.resizable(False, False)
        popup.transient(self.root)
        popup.grab_set()

        shell = tk.Frame(popup, bg="#0e1726", padx=14, pady=12)
        shell.pack(fill="both", expand=True)

        tk.Label(
            shell, text="Multiple USB drives detected.\nSelect the target drive:",
            bg="#0e1726", fg="#e0eaff", font=("Helvetica", 11, "bold"),
            anchor="w", justify="left",
        ).pack(fill="x", pady=(0, 10))

        listbox = tk.Listbox(
            shell, height=min(8, max(3, len(mount_points))),
            font=("Helvetica", 10), bg="white", fg="black",
            selectbackground="#7d3c98", selectforeground="white", activestyle="none",
        )
        listbox.pack(fill="both", expand=True)
        for mp in mount_points:
            listbox.insert(tk.END, mp)
        if mount_points:
            listbox.selection_set(0)

        def on_select(_event=None):
            idx = listbox.curselection()
            if idx:
                result[0] = mount_points[idx[0]]
            popup.destroy()

        def on_cancel():
            popup.destroy()

        btns = tk.Frame(shell, bg="#0e1726")
        btns.pack(fill="x", pady=(10, 0))
        tk.Button(btns, text="Select", command=on_select, bg="#7d3c98", fg="white",
                  relief="flat", padx=12, pady=5).pack(side="left")
        tk.Button(btns, text="Cancel", command=on_cancel, bg="#7f8c8d", fg="white",
                  relief="flat", padx=12, pady=5).pack(side="right")
        listbox.bind("<Double-Button-1>", on_select)

        popup.update_idletasks()
        pw, ph = popup.winfo_width(), popup.winfo_height()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - pw) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - ph) // 3)
        popup.geometry(f"+{x}+{y}")
        popup.wait_window()
        return result[0]

    # -------------------------------------------------------------------------
    # USB IMPORT  (reverse of USB XFER — reads a .db from USB, appends to local)
    # -------------------------------------------------------------------------

    def import_db_from_usb(self):
        """Read a database file from USB and append its records into the local DB."""
        if not self.ensure_logged_in():
            return

        mount_points = self.get_flash_drive_mount_points()
        if not mount_points:
            retry = messagebox.askretrycancel(
                "USB Drive Required",
                "No mounted USB drive was detected.\n\n"
                "Insert a USB drive, wait for it to mount, then click Retry.\n\n"
                "Expected mount paths:\n"
                "  /media/<user>/<DriveName>\n"
                "  /run/media/<user>/<DriveName>"
            )
            if not retry:
                return
            mount_points = self.get_flash_drive_mount_points()
            if not mount_points:
                messagebox.showwarning("Import Canceled", "USB drive not detected.")
                return

        db_files = self._find_usb_db_files(mount_points)
        if not db_files:
            messagebox.showwarning(
                "No Database Files Found",
                "No .db files were found on the USB drive.\n\n"
                "Expected location:\n"
                "  AISS_Transfer/<filename>.db\n\n"
                "Use USB XFER on the source system to create this file."
            )
            return

        src_path = db_files[0] if len(db_files) == 1 else self._pick_usb_db_file_popup(db_files)
        if not src_path:
            return

        src_counts = self._count_db_tables(src_path)
        src_size_mb = os.path.getsize(src_path) / (1024 * 1024)

        importable_tables = ("peo", "pla", "ite", "qualifiers",
                             "notes_ledger", "planning_items", "p_coa")
        count_lines = "\n".join(
            f"  {tbl}: {src_counts[tbl]:,} records"
            for tbl in importable_tables
            if tbl in src_counts and src_counts[tbl] > 0
        ) or "  (no importable records found)"

        proceed = messagebox.askyesno(
            "Import from USB",
            f"Source file:\n  {os.path.basename(src_path)}\n"
            f"  Size: {src_size_mb:.1f} MB\n\n"
            f"Records available to import:\n{count_lines}\n\n"
            "Rules:\n"
            "  People / Places / Things — skipped if same name already exists.\n"
            "  Qualifiers — skipped if identical text already exists.\n"
            "  Notes and Appointments — always appended.\n"
            "  Chart of Accounts — skipped if same account number exists.\n\n"
            "Proceed with import?"
        )
        if not proceed:
            return

        try:
            results = self._merge_db_into_local(src_path)
        except Exception as e:
            messagebox.showerror("Import Error", f"Import failed:\n{e}")
            return

        lines = [
            f"  {tbl}: +{r['added']} added, {r['skipped']} skipped"
            for tbl, r in results.items()
        ]
        messagebox.showinfo(
            "Import Complete",
            "Records imported successfully.\n\n"
            + "\n".join(lines)
            + "\n\nPress REFRESH or re-open the table to see new records."
        )

        if hasattr(self, "current_table") and self.current_table:
            try:
                self.load_table_data(self.current_table)
            except Exception:
                pass

    def _find_usb_db_files(self, mount_points):
        """Scan USB mounts for .db files. Returns list sorted: AISS_Transfer first, newest first."""
        found = []
        seen = set()
        for mp in mount_points:
            for subdir in ("AISS_Transfer", ""):
                search_dir = os.path.join(mp, subdir) if subdir else mp
                if not os.path.isdir(search_dir):
                    continue
                try:
                    for name in sorted(os.listdir(search_dir)):
                        if not name.lower().endswith((".db", ".sqlite", ".sqlite3")):
                            continue
                        full = os.path.normpath(os.path.join(search_dir, name))
                        if full in seen or not os.path.isfile(full):
                            continue
                        seen.add(full)
                        found.append(full)
                except Exception:
                    pass

        def _sort_key(p):
            in_transfer = 0 if "AISS_Transfer" in p else 1
            try:
                mtime = -os.path.getmtime(p)
            except Exception:
                mtime = 0
            return (in_transfer, mtime)

        found.sort(key=_sort_key)
        return found

    def _count_db_tables(self, db_path):
        """Return {table: row_count} for all tables in the given DB file."""
        counts = {}
        try:
            uri = "file:///" + db_path.lstrip("/") + "?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=10)
            cur = conn.cursor()
            cur.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
            for (tbl,) in cur.fetchall():
                try:
                    cur.execute(f'SELECT COUNT(*) FROM "{tbl}"')
                    row = cur.fetchone()
                    counts[tbl] = int((row or (0,))[0] or 0)
                except Exception:
                    pass
            cur.close()
            conn.close()
        except Exception:
            pass
        return counts

    def _pick_usb_db_file_popup(self, db_files):
        """Popup for user to choose one DB file from several found on USB."""
        result = [None]
        popup = tk.Toplevel(self.root)
        popup.title("Select Database File to Import")
        popup.configure(bg="#0e1726")
        popup.resizable(False, False)
        popup.transient(self.root)
        popup.grab_set()

        shell = tk.Frame(popup, bg="#0e1726", padx=14, pady=12)
        shell.pack(fill="both", expand=True)

        tk.Label(
            shell,
            text="Multiple database files found on USB.\nSelect the file to import:",
            bg="#0e1726", fg="#e0eaff", font=("Helvetica", 11, "bold"),
            anchor="w", justify="left",
        ).pack(fill="x", pady=(0, 10))

        listbox = tk.Listbox(
            shell, height=min(10, max(3, len(db_files))),
            font=("Courier", 9), bg="white", fg="black",
            selectbackground="#7d3c98", selectforeground="white", activestyle="none",
        )
        listbox.pack(fill="both", expand=True)
        for fpath in db_files:
            label = os.path.basename(fpath)
            try:
                mtime = datetime.fromtimestamp(os.path.getmtime(fpath)).strftime("%Y-%m-%d %H:%M")
                size_mb = os.path.getsize(fpath) / (1024 * 1024)
                label = f"{label}  ({size_mb:.1f} MB  {mtime})"
            except Exception:
                pass
            listbox.insert(tk.END, label)
        if db_files:
            listbox.selection_set(0)

        def on_select(_event=None):
            idx = listbox.curselection()
            if idx:
                result[0] = db_files[idx[0]]
            popup.destroy()

        def on_cancel():
            popup.destroy()

        btns = tk.Frame(shell, bg="#0e1726")
        btns.pack(fill="x", pady=(10, 0))
        tk.Button(btns, text="Import This File", command=on_select,
                  bg="#7d3c98", fg="white", relief="flat", padx=12, pady=5).pack(side="left")
        tk.Button(btns, text="Cancel", command=on_cancel,
                  bg="#7f8c8d", fg="white", relief="flat", padx=12, pady=5).pack(side="right")
        listbox.bind("<Double-Button-1>", on_select)

        popup.update_idletasks()
        pw, ph = popup.winfo_width(), popup.winfo_height()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - pw) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - ph) // 3)
        popup.geometry(f"+{x}+{y}")
        popup.wait_window()
        return result[0]

    def _merge_db_into_local(self, src_path):
        """Merge importable tables from src_path into the local Pi Zero DB.
        Returns {table: {added: N, skipped: N}}.
        """
        results = {}
        src_conn = None
        dst_conn = None
        try:
            uri = "file:///" + src_path.lstrip("/") + "?mode=ro"
            src_conn = sqlite3.connect(uri, uri=True, timeout=15)
            src_conn.row_factory = sqlite3.Row
            dst_conn = self._connect_sqlite()
            dst_conn.execute("PRAGMA foreign_keys = OFF")
            dst_conn.execute("BEGIN")

            results["qualifiers"] = self._usb_import_qualifiers(src_conn, dst_conn)
            q_map = self._usb_build_qualifier_id_map(src_conn, dst_conn)

            for tbl, fk_cols in (
                ("peo", ("peo_type_id", "peo_cat_id")),
                ("pla", ("pla_type_id", "pla_cat_id")),
                ("ite", ("ite_type_id", "ite_cat_id")),
            ):
                results[tbl] = self._usb_import_entity_table(
                    src_conn, dst_conn, tbl, fk_cols, q_map
                )

            results["notes_ledger"] = self._usb_import_notes_ledger(src_conn, dst_conn, q_map)
            results["planning_items"] = self._usb_import_planning_items(src_conn, dst_conn)
            results["p_coa"] = self._usb_import_p_coa(src_conn, dst_conn)

            dst_conn.commit()
        except Exception:
            if dst_conn:
                try:
                    dst_conn.rollback()
                except Exception:
                    pass
            raise
        finally:
            if dst_conn:
                try:
                    dst_conn.execute("PRAGMA foreign_keys = ON")
                    dst_conn.close()
                except Exception:
                    pass
            if src_conn:
                try:
                    src_conn.close()
                except Exception:
                    pass
        return results

    def _usb_src_table_exists(self, src_conn, table_name):
        cur = src_conn.cursor()
        cur.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
            (table_name,)
        )
        exists = bool(cur.fetchone())
        cur.close()
        return exists

    def _usb_src_columns(self, src_conn, table_name):
        cur = src_conn.cursor()
        cur.execute(f'PRAGMA table_info("{table_name}")')
        cols = [row[1] for row in cur.fetchall()]
        cur.close()
        return cols

    def _usb_dst_columns(self, dst_conn, table_name):
        cur = dst_conn.cursor()
        cur.execute(f'PRAGMA table_info("{table_name}")')
        cols = [row[1] for row in cur.fetchall()]
        cur.close()
        return cols

    def _usb_import_qualifiers(self, src_conn, dst_conn):
        added = skipped = 0
        if not self._usb_src_table_exists(src_conn, "qualifiers"):
            return {"added": 0, "skipped": 0}
        try:
            src_cur = src_conn.cursor()
            src_cur.execute(
                "SELECT parent_table, qualifier_kind, qualifier_text, sort_order, is_active "
                "FROM qualifiers ORDER BY qualifier_id"
            )
            dst_cur = dst_conn.cursor()
            for row in src_cur.fetchall():
                pt, qk, qt = row[0], row[1], row[2]
                so = row[3] if row[3] is not None else 0
                ia = row[4] if row[4] is not None else 1
                dst_cur.execute(
                    "SELECT 1 FROM qualifiers WHERE parent_table=? AND qualifier_kind=? AND qualifier_text=?",
                    (pt, qk, qt)
                )
                if dst_cur.fetchone():
                    skipped += 1
                else:
                    dst_cur.execute(
                        "INSERT INTO qualifiers (parent_table, qualifier_kind, qualifier_text, sort_order, is_active) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (pt, qk, qt, so, ia)
                    )
                    added += 1
            src_cur.close()
            dst_cur.close()
        except Exception as e:
            self.log_error(f"_usb_import_qualifiers: {e}")
        return {"added": added, "skipped": skipped}

    def _usb_build_qualifier_id_map(self, src_conn, dst_conn):
        """Map source qualifier_id → target qualifier_id matched by (parent_table, kind, text)."""
        q_map = {}
        if not self._usb_src_table_exists(src_conn, "qualifiers"):
            return q_map
        try:
            src_cur = src_conn.cursor()
            src_cur.execute(
                "SELECT qualifier_id, parent_table, qualifier_kind, qualifier_text FROM qualifiers"
            )
            src_rows = src_cur.fetchall()
            src_cur.close()

            dst_cur = dst_conn.cursor()
            dst_cur.execute(
                "SELECT qualifier_id, parent_table, qualifier_kind, qualifier_text FROM qualifiers"
            )
            dst_lookup = {(r[1], r[2], r[3]): r[0] for r in dst_cur.fetchall()}
            dst_cur.close()

            for row in src_rows:
                src_id = row[0]
                key = (row[1], row[2], row[3])
                dst_id = dst_lookup.get(key)
                if dst_id is not None:
                    q_map[src_id] = dst_id
        except Exception as e:
            self.log_error(f"_usb_build_qualifier_id_map: {e}")
        return q_map

    def _usb_import_entity_table(self, src_conn, dst_conn, table_name, fk_cols, q_map):
        """Import peo / pla / ite — skip records whose name already exists in target."""
        added = skipped = 0
        if not self._usb_src_table_exists(src_conn, table_name):
            return {"added": 0, "skipped": 0}
        try:
            src_col_list = self._usb_src_columns(src_conn, table_name)
            src_col_set = set(src_col_list)
            dst_col_list = self._usb_dst_columns(dst_conn, table_name)
            if not dst_col_list:
                return {"added": 0, "skipped": 0}

            pk_col = dst_col_list[0]
            copy_cols = [c for c in dst_col_list if c != pk_col and c in src_col_set]

            dst_cur = dst_conn.cursor()
            dst_cur.execute(
                f'SELECT LOWER(TRIM(COALESCE(name, ""))) FROM "{table_name}"'
            )
            existing_names = {r[0] for r in dst_cur.fetchall() if r[0]}

            owner = self.get_active_owner_user()

            src_cur = src_conn.cursor()
            src_cur.execute(f'SELECT {", ".join(src_col_list)} FROM "{table_name}"')

            for src_row in src_cur.fetchall():
                raw_name = src_row["name"] if "name" in src_col_list else None
                name_key = str(raw_name or "").strip().lower()
                if name_key and name_key in existing_names:
                    skipped += 1
                    continue

                values = []
                for col in copy_cols:
                    val = src_row[col] if col in src_col_list else None
                    if col in fk_cols and val is not None:
                        val = q_map.get(int(val))
                    elif col == "owner_user_id":
                        val = owner
                    values.append(val)

                col_list_sql = ", ".join(f'"{c}"' for c in copy_cols)
                placeholders = ", ".join("?" * len(copy_cols))
                dst_cur.execute(
                    f'INSERT INTO "{table_name}" ({col_list_sql}) VALUES ({placeholders})',
                    values
                )
                if name_key:
                    existing_names.add(name_key)
                added += 1

            src_cur.close()
            dst_cur.close()
        except Exception as e:
            self.log_error(f"_usb_import_entity_table {table_name}: {e}")
        return {"added": added, "skipped": skipped}

    def _usb_import_notes_ledger(self, src_conn, dst_conn, q_map):
        """Append all notes from source — notes accumulate without deduplication."""
        added = skipped = 0
        if not self._usb_src_table_exists(src_conn, "notes_ledger"):
            return {"added": 0, "skipped": 0}
        try:
            src_col_list = self._usb_src_columns(src_conn, "notes_ledger")
            src_col_set = set(src_col_list)
            dst_col_list = self._usb_dst_columns(dst_conn, "notes_ledger")
            if not dst_col_list:
                return {"added": 0, "skipped": 0}

            pk_col = dst_col_list[0]
            copy_cols = [c for c in dst_col_list if c != pk_col and c in src_col_set]

            src_cur = src_conn.cursor()
            src_cur.execute(f'SELECT {", ".join(src_col_list)} FROM notes_ledger')
            dst_cur = dst_conn.cursor()

            for src_row in src_cur.fetchall():
                values = []
                for col in copy_cols:
                    val = src_row[col] if col in src_col_list else None
                    if col == "note_type_id" and val is not None:
                        val = q_map.get(int(val), val)
                    values.append(val)

                col_list_sql = ", ".join(f'"{c}"' for c in copy_cols)
                placeholders = ", ".join("?" * len(copy_cols))
                dst_cur.execute(
                    f"INSERT INTO notes_ledger ({col_list_sql}) VALUES ({placeholders})",
                    values
                )
                added += 1

            src_cur.close()
            dst_cur.close()
        except Exception as e:
            self.log_error(f"_usb_import_notes_ledger: {e}")
        return {"added": added, "skipped": skipped}

    def _usb_import_planning_items(self, src_conn, dst_conn):
        """Append planning items — skip if same title on the same date already exists."""
        added = skipped = 0
        if not self._usb_src_table_exists(src_conn, "planning_items"):
            return {"added": 0, "skipped": 0}
        try:
            src_col_list = self._usb_src_columns(src_conn, "planning_items")
            src_col_set = set(src_col_list)
            dst_col_list = self._usb_dst_columns(dst_conn, "planning_items")
            if not dst_col_list:
                return {"added": 0, "skipped": 0}

            pk_col = dst_col_list[0]
            copy_cols = [c for c in dst_col_list if c != pk_col and c in src_col_set]

            dst_cur = dst_conn.cursor()
            dst_cur.execute(
                "SELECT LOWER(TRIM(COALESCE(title,''))), DATE(due_at) "
                "FROM planning_items WHERE title IS NOT NULL"
            )
            existing = {(r[0], r[1]) for r in dst_cur.fetchall()}

            src_cur = src_conn.cursor()
            src_cur.execute(f'SELECT {", ".join(src_col_list)} FROM planning_items')

            for src_row in src_cur.fetchall():
                title_raw = src_row["title"] if "title" in src_col_list else None
                due_raw = src_row["due_at"] if "due_at" in src_col_list else None
                title_key = str(title_raw or "").strip().lower()
                date_key = str(due_raw or "")[:10]

                if title_key and (title_key, date_key) in existing:
                    skipped += 1
                    continue

                values = [src_row[col] if col in src_col_list else None for col in copy_cols]
                col_list_sql = ", ".join(f'"{c}"' for c in copy_cols)
                placeholders = ", ".join("?" * len(copy_cols))
                dst_cur.execute(
                    f"INSERT INTO planning_items ({col_list_sql}) VALUES ({placeholders})",
                    values
                )
                if title_key:
                    existing.add((title_key, date_key))
                added += 1

            src_cur.close()
            dst_cur.close()
        except Exception as e:
            self.log_error(f"_usb_import_planning_items: {e}")
        return {"added": added, "skipped": skipped}

    def _usb_import_p_coa(self, src_conn, dst_conn):
        """Import Chart of Accounts entries — skip if account number already exists."""
        added = skipped = 0
        if not self._usb_src_table_exists(src_conn, "p_coa"):
            return {"added": 0, "skipped": 0}
        try:
            src_col_list = self._usb_src_columns(src_conn, "p_coa")
            src_col_set = set(src_col_list)
            dst_col_list = self._usb_dst_columns(dst_conn, "p_coa")
            if not dst_col_list:
                return {"added": 0, "skipped": 0}

            pk_col = dst_col_list[0]
            acct_col = next(
                (c for c in ("acct_number", "account_number", "number")
                 if c in src_col_set and c in dst_col_list),
                None
            )
            if not acct_col:
                return {"added": 0, "skipped": 0}

            copy_cols = [c for c in dst_col_list if c != pk_col and c in src_col_set]

            dst_cur = dst_conn.cursor()
            dst_cur.execute(f'SELECT CAST("{acct_col}" AS TEXT) FROM p_coa')
            existing_accts = {str(r[0]) for r in dst_cur.fetchall() if r[0] is not None}

            src_cur = src_conn.cursor()
            src_cur.execute(f'SELECT {", ".join(src_col_list)} FROM p_coa')

            for src_row in src_cur.fetchall():
                acct_val = src_row[acct_col] if acct_col in src_col_list else None
                acct_str = str(acct_val) if acct_val is not None else None
                if acct_str and acct_str in existing_accts:
                    skipped += 1
                    continue

                values = [src_row[col] if col in src_col_list else None for col in copy_cols]
                col_list_sql = ", ".join(f'"{c}"' for c in copy_cols)
                placeholders = ", ".join("?" * len(copy_cols))
                dst_cur.execute(
                    f'INSERT INTO p_coa ({col_list_sql}) VALUES ({placeholders})',
                    values
                )
                if acct_str:
                    existing_accts.add(acct_str)
                added += 1

            src_cur.close()
            dst_cur.close()
        except Exception as e:
            self.log_error(f"_usb_import_p_coa: {e}")
        return {"added": added, "skipped": skipped}

    def _complete_logout(self):
        self.stop_radar_simulator()
        self.shutdown_user_timers()
        office_start = self.office_session_started_at or self.login_time
        if self.in_building and office_start:
            logout_at = datetime.now()
            elapsed_seconds = int((logout_at - office_start).total_seconds())
            hours, minutes, seconds = self.format_elapsed_hms(elapsed_seconds)
            self.login_time = office_start
            logged = self.write_office_time_log(logout_at)
            db_note = "Saved to office_time_log." if logged else "Could not save office_time_log entry."
            messagebox.showinfo("LOGOUT", f"Session ended. Time in building: {hours}h {minutes}m {seconds}s\n{db_note}")
        self.session_user = None
        self.login_time = None
        self.office_session_started_at = None
        self.in_building = False
        self.current_door = None
        self.stop_top_menu_timer()
        self.root.unbind('<Return>')
        self.show_front_door()

    def push_to_pi3b(self):
        """Push the latest source file to the Pi 3B over SCP."""
        if not self.ensure_logged_in():
            return
        src = os.path.abspath(__file__)
        dest_user = "user"
        dest_host = "192.168.4.59"
        dest_ssh_host = "pi3b"
        dest_path = "/home/user/AISS/Alamode/PI_Zero_Assistant/pi_assistant.py"
        confirmed = messagebox.askyesno(
            "Push to Pi 3B",
            f"This will copy the current source file to Pi 3B:\n\n"
            f"  {dest_user}@{dest_host}:{dest_path}\n"
            f"  (SSH alias: {dest_ssh_host})\n\n"
            "Make sure you are on the same network and SSH access is set up.\n\n"
            "Proceed?",
        )
        if not confirmed:
            return
        try:
            ping_result = subprocess.run(
                ["ping", "-c", "1", "-W", "2", dest_host],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
            if ping_result.returncode != 0:
                messagebox.showerror(
                    "Push Failed",
                    f"Pi 3B is not reachable on the network right now.\n\n"
                    f"Host: {dest_host}\n\n"
                    "Check Wi-Fi/LAN connectivity and try again.",
                )
                return

            ssh_probe = subprocess.run(
                [
                    "ssh",
                    "-o", "BatchMode=yes",
                    "-o", "ConnectTimeout=5",
                    dest_ssh_host,
                    "true",
                ],
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
            )
            if ssh_probe.returncode != 0:
                probe_error = (ssh_probe.stderr or ssh_probe.stdout or "").strip()
                if "Permission denied" in probe_error:
                    messagebox.showerror(
                        "Push Failed",
                        "Pi 3B is on the network, but SSH automatic login is not configured.\n\n"
                        "Set up SSH keys for user@192.168.4.59 or use a manual scp command in a terminal that can prompt for the password.",
                    )
                    return
                messagebox.showerror(
                    "Push Failed",
                    f"Pi 3B responded on the network, but SSH is not ready.\n\n{probe_error or 'Unknown SSH error'}",
                )
                return

            result = subprocess.run(
                [
                    "scp",
                    "-o", "BatchMode=yes",
                    "-o", "ConnectTimeout=10",
                    src,
                    f"{dest_ssh_host}:{dest_path}",
                ],
                capture_output=True, text=True, timeout=30,
            )
            if result.returncode == 0:
                messagebox.showinfo(
                    "Push Complete",
                    f"Source file successfully pushed to Pi 3B.\n\n"
                    f"  {dest_user}@{dest_host}:{dest_path}",
                )
            else:
                messagebox.showerror(
                    "Push Failed",
                    f"SCP returned an error:\n\n{result.stderr or result.stdout or 'Unknown error'}",
                )
        except subprocess.TimeoutExpired:
            messagebox.showerror("Push Failed", "Connection timed out while contacting the Pi 3B. Check network reachability and SSH responsiveness.")
        except FileNotFoundError:
            messagebox.showerror("Push Failed", "'ssh' or 'scp' command not found. Install openssh-client and try again.")
        except Exception as e:
            messagebox.showerror("Push Failed", f"Unexpected error: {e}")

    def restart_application(self):
        """Restart the current Python process so UI changes are always loaded from source."""
        confirmed = messagebox.askyesno(
            "Restart Application",
            "Restart Alamode now?\n\nAny unsaved changes on the current screen will be lost.",
        )
        if not confirmed:
            return
        try:
            self.shutdown_user_timers()
        except Exception:
            pass
        try:
            os.execl(sys.executable, sys.executable, os.path.abspath(__file__))
        except Exception as e:
            self.log_error(f"restart_application failed: {e}")
            self.show_front_door()

    def exit_application(self):
        """Close the application cleanly after stopping timers and release resources."""
        try:
            current_grab = self.root.grab_current()
            if current_grab is not None:
                current_grab.grab_release()
        except Exception:
            pass
        try:
            # Defensive cleanup: close any lingering modal dialogs/toplevels
            # so they cannot keep an X grab active after PA exits.
            for child in list(self.root.winfo_children()):
                try:
                    if isinstance(child, tk.Toplevel):
                        child.grab_release()
                except Exception:
                    pass
                try:
                    if isinstance(child, tk.Toplevel):
                        child.destroy()
                except Exception:
                    pass
        except Exception:
            pass
        try:
            self.shutdown_user_timers()
        except Exception:
            pass
        try:
            self.stop_top_menu_timer()
        except Exception:
            pass
        try:
            self.stop_front_door_twinkle()
        except Exception:
            pass
        try:
            self.stop_radar_simulator()
        except Exception:
            pass
        try:
            self.root.update_idletasks()
        except Exception:
            pass
        try:
            self.root.update()
        except Exception:
            pass
        try:
            self.root.quit()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass

    def request_system_shutdown(self):
        """Request OS shutdown using available privileged launchers."""
        attempts = [
            ["pkexec", "/usr/sbin/shutdown", "-h", "now"],
            ["pkexec", "/sbin/shutdown", "-h", "now"],
            ["sudo", "/usr/sbin/shutdown", "-h", "now"],
            ["sudo", "/sbin/shutdown", "-h", "now"],
            ["systemctl", "poweroff"],
        ]
        last_error = None
        for cmd in attempts:
            exe = cmd[0]
            resolved = shutil.which(exe)
            if not resolved:
                continue
            launch_cmd = [resolved] + cmd[1:]
            try:
                subprocess.Popen(launch_cmd, start_new_session=True)
                return True
            except Exception as exc:
                last_error = exc
        if last_error:
            self.log_error(f"request_system_shutdown: {last_error}")
        return False

    def get_record_maintenance_sidebar_rows(self, table_names):
        """Return only the user-facing maintenance tabs in plain language order."""
        all_tables = {t for t in table_names if isinstance(t, str) and t.strip()}
        ordered_labels = [
            ("People", "peo"),
            ("Places", "pla"),
            ("Things", "ite"),
            ("Jobs", "job"),
            ("Qualifiers", "qualifiers"),
        ]
        rows = []
        for display_name, table_name in ordered_labels:
            if table_name in all_tables:
                rows.append((display_name, table_name))
        return rows

    def build_record_maintenance_right_panel(self, container):
        self.rm_panel_bg = "#e6f4e6"
        self.rm_line_color = "#228b22"
        self.rm_font = ("Helvetica", 10)
        self.rm_bold_font = ("Helvetica", 10, "bold")

        main_area = tk.Frame(container, bg=self.rm_panel_bg)
        main_area.pack(side="right", expand=True, fill="both")

        self.record_maintenance_header_var = tk.StringVar(value="1.1 Record Maintenance")
        right_panel = tk.Frame(main_area, bg=self.rm_panel_bg)
        right_panel.pack(fill="both", expand=True)
        right_panel.pack_propagate(False)

        self.build_standard_action_header(
            right_panel,
            title_text="RECORD MAINTENANCE",
            show_return=True,
            show_logout=True,
        )

        top_controls = tk.Frame(right_panel, bg=self.rm_panel_bg)
        top_controls.pack(fill="x", padx=20, pady=(10, 4))
        tk.Button(top_controls, text="COA", command=self.show_record_maintenance_coa, bg="#1a5a1a", fg="white", relief="flat", font=self.rm_bold_font, padx=10, pady=4).pack(side="left", padx=(0, 6))
        self.record_advanced_toggle_var = tk.StringVar(value=("ADVANCED: ON" if self.record_show_advanced else "ADVANCED: OFF"))
        tk.Button(top_controls, text="BACKUP", command=self.backup_app_to_flash_drive, bg="#16a085", fg="white", relief="flat", font=self.rm_bold_font, padx=10, pady=4).pack(side="left", padx=(0, 6))
        tk.Button(top_controls, text="USB XFER", command=self.export_db_to_usb_for_alamode, bg="#7d3c98", fg="white", relief="flat", font=self.rm_bold_font, padx=10, pady=4).pack(side="left", padx=(0, 6))
        tk.Button(top_controls, text="USB IMPORT", command=self.import_db_from_usb, bg="#1a4a7a", fg="white", relief="flat", font=self.rm_bold_font, padx=10, pady=4).pack(side="left", padx=(0, 6))
        tk.Label(
            top_controls,
            text="First backup: TASKS > Format Backup drive | Replacement system: TASKS > Recover Data From Backup",
            bg=self.rm_panel_bg,
            fg="#1f5f8b",
            font=("Helvetica", 9, "bold"),
        ).pack(side="left", padx=(2, 10))

        # Initialize state before building zones that depend on it.
        self.record_vars = {}
        self.current_table = None
        self.current_table_columns = []
        self.current_records = []
        self.current_record_index = None
        self.crud_buttons = {}
        self.qualifier_context_parent = None
        self.record_note_type_var = None
        self.record_note_lookup_var = None
        self.record_note_lookup_widget = None
        self.record_note_type_widget = None

        # Title label shown above record zones – updated when a table is selected.
        self.table_title_var = tk.StringVar(value="")
        title_bar = tk.Frame(right_panel, bg=self.rm_panel_bg)
        title_bar.pack(fill="x", padx=20, pady=(2, 2))
        self.table_title_label = tk.Label(
            title_bar,
            textvariable=self.table_title_var,
            bg=self.rm_panel_bg,
            fg=self.rm_line_color,
            font=("Helvetica", 14, "bold"),
            anchor="center",
            justify="center"
        )
        self.table_title_label.pack(fill="x", anchor="center")

        self.build_record_table_button_strip(right_panel)
        self.build_record_zone2_and_zone3(right_panel)

        # Keep a non-visual text sink so existing status writes remain stable.
        self.detail_text = tk.Text(main_area, height=1)

    def build_record_table_button_strip(self, parent):
        """Render a horizontal, scrollable strip of table buttons under the header."""
        rows = list(getattr(self, "record_maintenance_table_rows", []))
        if not rows:
            table_names = self.get_record_maintenance_table_names()
            rows = self.get_record_maintenance_sidebar_rows(table_names)
            self.record_maintenance_table_rows = rows

        strip_wrap = tk.Frame(parent, bg=self.rm_panel_bg)
        strip_wrap.pack(fill="x", padx=20, pady=(2, 6))

        rail = tk.Frame(strip_wrap, bg=self.rm_panel_bg)
        rail.pack(side="left", fill="x", expand=True)

        canvas = tk.Canvas(rail, bg=self.rm_panel_bg, height=34, highlightthickness=1, highlightbackground=self.rm_line_color)
        canvas.pack(side="top", fill="x", expand=True)

        h_scroll = ttk.Scrollbar(rail, orient="horizontal", command=canvas.xview)
        h_scroll.pack(side="bottom", fill="x")
        canvas.configure(xscrollcommand=h_scroll.set)

        inner = tk.Frame(canvas, bg=self.rm_panel_bg)
        canvas_window = canvas.create_window((0, 0), window=inner, anchor="nw")

        for display_name, actual_table in rows:
            if not actual_table:
                continue
            tk.Button(
                inner,
                text=str(display_name),
                command=lambda t=actual_table: self.open_record_maintenance_table(t),
                bg="#1f5f8b",
                fg="white",
                relief="flat",
                font=self.rm_bold_font,
                padx=10,
                pady=2,
            ).pack(side="left", padx=(0, 6), pady=3)

        def _sync_scroll_region(_event=None):
            canvas.configure(scrollregion=canvas.bbox("all"))

        def _fit_inner_width(event):
            canvas.itemconfigure(canvas_window, height=event.height)

        inner.bind("<Configure>", _sync_scroll_region)
        canvas.bind("<Configure>", _fit_inner_width)

    def build_record_zone2_and_zone3(self, right_panel):
        # Zone 1 = editor grid + CRUD bar
        self.zone2 = tk.LabelFrame(
            right_panel,
            text="Zone 1 | Record Entry",
            bg=self.rm_panel_bg,
            fg=self.rm_line_color,
            font=self.rm_bold_font,
            height=182,
        )
        self.zone2.pack(fill="x", padx=20, pady=(0, 4))
        self.zone2.pack_propagate(False)

        form_wrap = tk.Frame(self.zone2, bg=self.rm_panel_bg, height=108)
        form_wrap.pack(fill='x', padx=8, pady=(4, 2))
        form_wrap.pack_propagate(False)

        # Zone 1 form is intentionally non-scrolling; Zone 2 is the scrolling area.
        self.form_inner = tk.Frame(
            form_wrap,
            bg=self.rm_panel_bg,
            highlightthickness=1,
            highlightbackground=self.rm_line_color,
        )
        self.form_inner.pack(fill='both', expand=True)
        self.form_inner.grid_propagate(False)

        # Forest Green separator before CRUD row.
        tk.Frame(self.zone2, bg=self.rm_line_color, height=2).pack(fill='x', padx=8, pady=(2, 2))

        # CRUD row belongs directly under Zone 1 data rows.
        self.build_record_zone4(self.zone2)

        # Zone 3 = Existing Records (vertically scrollable)
        self.zone3 = tk.LabelFrame(
            right_panel,
            text="Zone 3 | Existing Records",
            bg=self.rm_panel_bg,
            fg=self.rm_line_color,
            font=self.rm_bold_font,
            height=390,
        )
        self.zone3.pack(fill='both', expand=True, padx=20, pady=(0, 0))
        self.zone3.pack_propagate(False)

        tree_wrap = tk.Frame(self.zone3, bg=self.rm_panel_bg)
        tree_wrap.pack(fill='both', expand=True, padx=8, pady=6)

        tree_style = ttk.Style()
        tree_style.configure("Record.Treeview", font=self.rm_font, rowheight=22)
        tree_style.configure("Record.Treeview.Heading", font=self.rm_bold_font, foreground=self.rm_line_color)

        self.table_tree = ttk.Treeview(tree_wrap, columns=("record",), show='headings', selectmode='browse', style="Record.Treeview")
        self.table_tree.heading("record", text="Existing Records")
        self.table_tree.column("record", width=1200, minwidth=200, stretch=True)
        self.table_tree.pack(side='left', fill='both', expand=True)
        self.table_tree.bind('<<TreeviewSelect>>', self.on_record_select)

        tree_vscroll = ttk.Scrollbar(tree_wrap, orient='vertical', command=self.table_tree.yview)
        tree_vscroll.pack(side='right', fill='y')
        tree_hscroll = ttk.Scrollbar(self.zone3, orient='horizontal', command=self.table_tree.xview)
        tree_hscroll.pack(fill='x', padx=8, pady=(0, 6))
        self.table_tree.configure(yscrollcommand=tree_vscroll.set, xscrollcommand=tree_hscroll.set)

    def build_record_zone4(self, parent):
        # CRUD row
        self.zone4 = self.create_zone_action_panel(
            parent,
            bg=self.rm_panel_bg,
            padx=8,
            pady=(0, 4),
            height=50,
            bd=0,
            relief="flat",
        )

        _bar, buttons_left, _buttons_right, record_crud_buttons = self.build_maintenance_crud_bar(
            self.zone4,
            bg=self.rm_panel_bg,
            left_buttons=[
                {
                    "text": "SAVE",
                    "command": self.record_current_form,
                    "width": 10,
                    "bg": "#1e8449",
                },
                {
                    "text": "DELETE",
                    "command": self.delete_record,
                    "width": 10,
                    "bg": "#95a5a6",
                    "fg": "#2f6f2f",
                    "disabledforeground": "#2f6f2f",
                    "state": "disabled",
                },
                {
                    "text": "NEXT",
                    "command": self.next_record,
                    "width": 10,
                    "bg": "#1f5f8b",
                },
            ],
            right_buttons=[
                {
                    "text": "REFRESH",
                    "command": self.refresh_record_maintenance_current_table,
                    "bg": "#0ea5e9",
                    "width": 10,
                },
                {
                    "text": "RETURN TO TASK",
                    "command": self.return_to_task_selection_screen,
                    "bg": "#64748b",
                    "width": 14,
                },
            ],
            padx=6,
            pady=6,
        )
        self.crud_buttons["SAVE"] = record_crud_buttons.get("SAVE")
        self.crud_buttons["RECORD"] = record_crud_buttons.get("SAVE")
        self.crud_buttons["DELETE"] = record_crud_buttons.get("DELETE")
        self.crud_buttons["NEXT"] = record_crud_buttons.get("NEXT")
        self.rm_buttons_left = buttons_left

        for btn_cfg in self.get_record_zone4_extra_left_buttons():
            tk.Button(
                buttons_left,
                text=btn_cfg.get("text", ""),
                command=btn_cfg.get("command"),
                bg=btn_cfg.get("bg", "#1f5f8b"),
                fg=btn_cfg.get("fg", "white"),
                relief="flat",
                font=("Helvetica", 9, "bold"),
                padx=10,
                pady=4,
                cursor="hand2",
                activeforeground="white",
            ).pack(side="left", padx=(6, 0))

        self.add_screen_help_buttons(
            buttons_left,
            screen_key="record_maintenance",
            default_text=(
                "Record Maintenance Help\n\n"
                "1) Choose a configured table from the sidebar.\n"
                "2) Zone 1 starts blank for clean data entry.\n"
                "3) Press SAVE to save new or edited values.\n"
                "4) Select a row in Zone 2, edit in Zone 1, then press SAVE.\n"
                "5) Select a row in Zone 2 and press DELETE to remove it.\n"
                "6) Press NEXT to return to the control screen."
            ),
            help_title="Record Maintenance Help",
        )

    def on_table_select(self, event):
        _ = event
        idx = self.table_listbox.curselection()
        if not idx:
            return

        selected_index = idx[0]
        mapped_tables = getattr(self, 'record_maintenance_listbox_tables', None)
        if mapped_tables and selected_index < len(mapped_tables):
            table_name = mapped_tables[selected_index]
        else:
            table_name = self.table_listbox.get(selected_index).strip()

        self.open_record_maintenance_table(table_name)

    def _show_qualifier_parent_chooser(self):
        """Popup: user picks People / Places / Things before loading the Qualifiers editor."""
        popup = tk.Toplevel(self.root)
        popup.title("Qualifiers — Select Table")
        popup.configure(bg="#e6f4e6")
        popup.resizable(False, False)
        popup.transient(self.root)
        popup.grab_set()

        shell = tk.Frame(popup, bg="#e6f4e6", padx=14, pady=12)
        shell.pack(fill="both", expand=True)

        tk.Label(
            shell,
            text="Which table's qualifiers do you want to manage?",
            bg="#e6f4e6",
            fg="black",
            font=("Helvetica", 11, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))
        tk.Label(
            shell,
            text='Add or edit the "Type" and "Category" values for the selected table.',
            bg="#e6f4e6",
            fg="black",
            font=("Helvetica", 9),
            anchor="w",
            justify="left",
            wraplength=340,
        ).pack(fill="x", pady=(0, 10))

        options = [
            ("People  (peo)", "peo", "#1a5f2a"),
            ("Places  (pla)", "pla", "#1a4a7a"),
            ("Things  (ite)", "ite", "#5b3f00"),
            ("Jobs    (job)", "job", "#17618a"),
        ]

        def select_parent(parent_table):
            popup.destroy()
            self.qualifier_context_parent = parent_table
            self.open_record_maintenance_table("qualifiers")

        for label, tbl, bg_color in options:
            tk.Button(
                shell,
                text=label,
                command=lambda t=tbl: select_parent(t),
                bg=bg_color,
                fg="white",
                relief="flat",
                font=("Helvetica", 10, "bold"),
                padx=12,
                pady=6,
                cursor="hand2",
                activeforeground="white",
            ).pack(fill="x", pady=3)

        tk.Button(
            shell,
            text="Cancel",
            command=popup.destroy,
            bg="#7f8c8d",
            fg="white",
            relief="flat",
            font=("Helvetica", 10, "bold"),
            padx=12,
            pady=5,
            cursor="hand2",
        ).pack(fill="x", pady=(10, 0))

        popup.update_idletasks()
        pw = popup.winfo_width()
        ph = popup.winfo_height()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - pw) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - ph) // 3)
        popup.geometry(f"+{x}+{y}")

    def open_record_maintenance_table(self, table_name):
        # Debug: List all tables and mapping before proceeding
        self.debug_map_table_search_link()
        if not table_name:
            return

        previous_table = self.current_table
        self.current_table = table_name
        if table_name in ("peo", "pla", "ite"):
            self.qualifier_context_parent = table_name
        if table_name == "qualifiers":
            if previous_table in ("peo", "pla", "ite"):
                self.qualifier_context_parent = previous_table
            elif not getattr(self, "qualifier_context_parent", None):
                # No parent context — restore current_table and prompt the user.
                self.current_table = previous_table
                self._show_qualifier_parent_chooser()
                return
        elif table_name not in ("peo", "pla", "ite"):
            self.qualifier_context_parent = None
        if hasattr(self, 'record_maintenance_header_var'):
            if table_name == "qualifiers" and getattr(self, "qualifier_context_parent", None):
                self.record_maintenance_header_var.set(
                    f"1.1 Record Maintenance | Qualifier Table Maintenance | {self.qualifier_context_parent}"
                )
            else:
                self.record_maintenance_header_var.set(f"1.1 Record Maintenance | {table_name}")
        if hasattr(self, 'table_title_var'):
            # Use plain-English display name for People, Places, Things, Qualifiers
            display_names = {
                "peo": "People",
                "pla": "Places",
                "ite": "Things",
                "job": "Jobs",
                "qualifiers": "Qualifiers"
            }
            if table_name == "qualifiers" and getattr(self, "qualifier_context_parent", None):
                self.table_title_var.set(f"Qualifiers for {display_names.get(self.qualifier_context_parent, self.qualifier_context_parent.title())}")
            else:
                self.table_title_var.set(display_names.get(table_name, table_name.title()))
        self.detail_text.delete("1.0", tk.END)
        self.detail_text.insert(tk.END, f"{table_name}\nLoading records and form...")
        # ...table_tree is always initialized from Task Maintenance screen; guard removed
        self.load_table_data(table_name)
        self.on_record_maintenance_table_opened(table_name)

    def get_table_fields(self, table_name):
        conn = None
        cursor = None
        try:
            if table_name == "qualifiers":
                return ["qualifier_id", "parent_table", "qualifier_kind", "qualifier_text"]

            if self.is_virtual_qualifier_table(table_name):
                _parent_name, _qualifier_kind = self.parse_virtual_qualifier_table(table_name)
                return ["qualifier_id", "qualifier_text"]

            conn, backend = self.get_record_maintenance_connection()
            cursor = conn.cursor()
            quoted = self.quote_ident(table_name, backend)
            cursor.execute(f"PRAGMA table_info({quoted})")
            fields = [row[1] for row in cursor.fetchall()]
            return fields
        except Exception as e:
            messagebox.showerror("DB Error", f"Unable to load table fields: {e}")
            return []
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def get_table_records(self, table_name):
        conn = None
        cursor = None
        try:
            conn, backend = self.get_record_maintenance_connection()
            cursor = conn.cursor()

            if table_name == "qualifiers":
                parent_filter = getattr(self, "qualifier_context_parent", None)
                if parent_filter:
                    cursor.execute(
                        """
                        SELECT qualifier_id, parent_table, qualifier_kind, qualifier_text
                        FROM qualifiers
                        WHERE parent_table = ? AND qualifier_kind <> 'State'
                        ORDER BY qualifier_kind COLLATE NOCASE ASC,
                                 qualifier_text COLLATE NOCASE ASC,
                                 qualifier_id ASC
                        """,
                        (parent_filter,)
                    )
                else:
                    cursor.execute(
                        """
                        SELECT qualifier_id, parent_table, qualifier_kind, qualifier_text
                        FROM qualifiers
                        WHERE qualifier_kind <> 'State'
                        ORDER BY parent_table COLLATE NOCASE ASC,
                                 qualifier_kind COLLATE NOCASE ASC,
                                 qualifier_text COLLATE NOCASE ASC,
                                 qualifier_id ASC
                        """
                    )
                records = cursor.fetchall()
                return records if records else []

            if self.is_virtual_qualifier_table(table_name):
                parent_name, qualifier_kind = self.parse_virtual_qualifier_table(table_name)
                cursor.execute(
                    """
                    SELECT qualifier_id, qualifier_text
                    FROM qualifiers
                    WHERE parent_table = ? AND qualifier_kind = ?
                    ORDER BY qualifier_text COLLATE NOCASE ASC, qualifier_id ASC
                    """,
                    (parent_name, qualifier_kind)
                )
                records = cursor.fetchall()
                return records if records else []

            quoted_table = self.quote_ident(table_name, backend)
            fields = self.get_table_fields(table_name)
            field_lookup = {str(f).lower(): f for f in fields}
            owner = self.get_active_owner_user()
            owner_filter_sql = ""
            owner_params = ()
            if self.is_owner_scoped_table(table_name) and "owner_user_id" in field_lookup:
                owner_ident = self.quote_ident(field_lookup["owner_user_id"], backend)
                owner_filter_sql = f" WHERE COALESCE({owner_ident}, '') = ?"
                owner_params = (owner,)

            # Preferred sort is Type alpha for all tables when present.
            if 'type' in field_lookup:
                sort_field = field_lookup['type']
                quoted_sort = self.quote_ident(sort_field, backend)
                cursor.execute(f"SELECT * FROM {quoted_table}{owner_filter_sql} ORDER BY {quoted_sort} COLLATE NOCASE ASC", owner_params)
            elif table_name.startswith('q_') and len(fields) > 1:
                sort_field = fields[1]
                quoted_sort = self.quote_ident(sort_field, backend)
                cursor.execute(f"SELECT * FROM {quoted_table}{owner_filter_sql} ORDER BY {quoted_sort} COLLATE NOCASE ASC", owner_params)
            else:
                cursor.execute(f"SELECT * FROM {quoted_table}{owner_filter_sql}", owner_params)

            records = cursor.fetchall()
            return records if records else []
        except Exception as e:
            messagebox.showerror("DB Error", f"Unable to fetch records from {table_name}: {e}")
            return []
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def get_fk_reference(self, table_name, field_name):
        # Use cache to avoid repeated mapping lookups
        cache_key = (table_name, field_name)
        if cache_key in self._fk_map_cache:
            return self._fk_map_cache[cache_key]
        # Resolve mapping and cache it
        result = self.fk_field_map.get((table_name, field_name)) or self.fk_field_map.get((None, field_name))
        self._fk_map_cache[cache_key] = result
        return result

    def get_q_table_display_field(self, q_table, display_field=None):
        if self.is_virtual_qualifier_table(q_table):
            return "qualifier_text"
        if display_field:
            if str(display_field).lower() != 'id':
                return display_field
        try:
            fields = self.get_table_fields(q_table)
            if len(fields) > 1:
                return fields[1]
            if fields:
                return fields[0]
        except Exception:
            pass
        return None

    def get_table_key_field(self, table_name):
        """Return the first column (primary key convention) for a table."""
        if self.is_virtual_qualifier_table(table_name):
            return "qualifier_id"
        try:
            fields = self.get_table_fields(table_name)
            if fields:
                return fields[0]
        except Exception:
            pass
        return None

    def get_table_column_type(self, table_name, field_name):
        cache_key = (table_name, field_name)
        if cache_key in self.column_type_cache:
            return self.column_type_cache[cache_key]

        column_type = None
        try:
            if self.is_virtual_qualifier_table(table_name):
                column_type = "integer" if field_name == "qualifier_id" else "text"
                self.column_type_cache[cache_key] = column_type
                return column_type

            conn, backend = self.get_record_maintenance_connection()
            cursor = conn.cursor()
            quoted = self.quote_ident(table_name, backend)
            cursor.execute(f"PRAGMA table_info({quoted})")
            row = None
            for col in cursor.fetchall():
                if str(col[1]) == str(field_name):
                    row = col
                    break
            cursor.close()
            conn.close()
            if row:
                data_type = str(row[2] or "").lower()
                full_type = data_type
                column_type = full_type or data_type
        except Exception as e:
            self.log_debug(f"get_table_column_type: {table_name}.{field_name}: {e}")

        self.column_type_cache[cache_key] = column_type
        return column_type

    def get_record_form_field_width(self, table_name, field_name):
        """Return form widget width (characters) for Record Maintenance fields."""
        tname = str(table_name or "").strip().lower()
        fname = str(field_name or "").strip().lower()

        # Keep Type/Category selectors compact across all tables.
        if fname.endswith("_type_id") or fname == "type_id":
            return 10
        if fname.endswith("_cat_id") or fname in ("cat_id", "category_id"):
            return 10

        # Tighten common PEO fields so all boxes fit in a regular window.
        if tname == "peo":
            peo_widths = {
                "state": 4,
                "zip": 12,
                "initials": 4,
                "email": 30,
                "addr": 30,
                "address": 30,
            }
            if fname in peo_widths:
                return peo_widths[fname]

        if tname == "pla":
            pla_widths = {
                "state": 4,
                "zip": 12,
                "website": 14,
            }
            if fname in pla_widths:
                return pla_widths[fname]

        if tname == "ite":
            ite_widths = {
                "sku": 10,
                "unit": 8,
                "qty": 8,
                "cost": 10,
                "price": 10,
            }
            if fname in ite_widths:
                return ite_widths[fname]

        if fname in ("email", "addr", "address"):
            return 30
        if fname == "state":
            return 4
        if fname in ("name", "e-mail", "description"):
            return 16
        return 12

    def get_record_field_label(self, table_name, field_name):
        """Return user-facing label text for Record Maintenance fields."""
        _ = table_name
        fname = str(field_name or "").strip()
        fname_lc = fname.lower()
        if fname_lc.endswith("_type_id") or fname_lc == "type_id":
            return "Type"
        if fname_lc.endswith("_cat_id") or fname_lc in ("cat_id", "category_id"):
            return "Category"
        if fname_lc == "peo_id":
            return "Name"
        return fname

    def get_record_form_field_wraplength(self, table_name, field_name):
        width = self.get_record_form_field_width(table_name, field_name)
        return max(48, min(180, width * 9))

    def get_record_form_num_cols(self, table_name):
        """Return column count for Zone 1 record form layout."""
        table_lc = str(table_name or "").strip().lower()
        if table_lc in ("peo", "pla", "ite", "job"):
            return 6
        if table_lc == "qualifiers":
            return 3
        return 5

    def use_compact_record_layout(self, table_name):
        """Use compact non-stretch layout for all Record Maintenance tables."""
        return bool(str(table_name or "").strip())

    def get_selected_record_context(self):
        """Return (table_name, record_id, display_name) for selected peo/pla/ite record."""
        try:
            table_name = str(self.current_table or "").strip().lower()
            if table_name not in ('peo', 'pla', 'ite'):
                return None
            if self.current_record_index is None or not self.current_records:
                return None
            if self.current_record_index < 0 or self.current_record_index >= len(self.current_records):
                return None

            record = self.current_records[self.current_record_index]
            cols = {str(name).lower(): idx for idx, name in enumerate(self.current_table_columns or [])}
            id_idx = 0 if record else None
            explicit_id_idx = cols.get('id')
            if explicit_id_idx is not None:
                id_idx = explicit_id_idx
            name_idx = cols.get('name')
            record_id = None
            if id_idx is not None and id_idx < len(record):
                try:
                    record_id = int(record[id_idx])
                except Exception:
                    record_id = None

            display_name = None
            if name_idx is not None and name_idx < len(record):
                value = record[name_idx]
                if value is not None:
                    display_name = str(value).strip() or None

            if not display_name:
                if record_id is not None:
                    display_name = f"{table_name.upper()} #{record_id}"
                else:
                    display_name = table_name.upper()

            return (table_name, record_id, display_name)
        except Exception as e:
            self.log_error(f"get_selected_record_context: {e}")
            return None

    def get_record_note_type_options(self):
        try:
            conn, backend = self.get_record_maintenance_connection()
            cursor = conn.cursor()
            token = self.sql_param_token(backend)
            cursor.execute(
                f"""
                SELECT qualifier_text
                FROM qualifiers
                WHERE parent_table = {token} AND qualifier_kind = {token}
                ORDER BY qualifier_text COLLATE NOCASE ASC, qualifier_id ASC
                """,
                ("notes_ledger", "Type"),
            )
            rows = [str(r[0]).strip() for r in cursor.fetchall() if r and str(r[0] or "").strip()]
            try:
                cursor.close()
            except Exception:
                pass
            try:
                conn.close()
            except Exception:
                pass
            unique = []
            seen = set()
            for value in rows:
                k = value.casefold()
                if k in seen:
                    continue
                seen.add(k)
                unique.append(value)
            if "Instruct" not in unique:
                unique.append("Instruct")
            return ["All"] + unique
        except Exception as e:
            self.log_error(f"get_record_note_type_options: {e}")
            return ["All", "General", "Record", "Call", "Email", "Task", "Instruct"]

    def get_selected_record_note_type(self):
        try:
            if self.record_note_type_var is None:
                return None
            value = str(self.record_note_type_var.get() or "").strip()
            if not value or value.lower() == "all":
                return None
            return value
        except Exception:
            return None

    def get_note_type_label_from_note_id(self, note_id):
        try:
            if note_id is None:
                return None
            note_int = int(note_id)
            conn, backend = self.get_record_maintenance_connection()
            cursor = conn.cursor()
            token = self.sql_param_token(backend)
            cursor.execute(
                f"""
                SELECT q.qualifier_text
                FROM notes_ledger n
                LEFT JOIN qualifiers q ON q.qualifier_id = n.note_type_id
                WHERE n.id = {token}
                LIMIT 1
                """,
                (note_int,),
            )
            row = cursor.fetchone()
            try:
                cursor.close()
            except Exception:
                pass
            try:
                conn.close()
            except Exception:
                pass
            if row and row[0] is not None:
                label = str(row[0]).strip()
                return label or None
            return None
        except Exception:
            return None

    def load_selected_entity_email_notes(self, note_type_label=None):
        """Load ledger notes for the selected peo/pla/ite record, newest first, optionally filtered by type."""
        if not self.ensure_notes_ledger_schema():
            return []
        if not self.table_exists("notes_ledger"):
            return []
        context = self.get_selected_record_context()
        if not context:
            return []
        table_name, record_id, entity_name = context

        try:
            conn, _backend = self.get_record_maintenance_connection()
            cursor = conn.cursor()
            type_filter = str(note_type_label or "").strip()
            type_filter_lc = type_filter.casefold()

            if record_id is not None:
                cursor.execute(
                    """
                    SELECT id, note_title, note_type_id, COALESCE(updated_at, created_at) AS touched_at
                    FROM notes_ledger
                    WHERE note_body LIKE ?
                    ORDER BY datetime(COALESCE(updated_at, created_at)) DESC, id DESC
                    """,
                    (f"%Table: {table_name}\nRecord ID: {record_id}%",)
                )
            else:
                cursor.execute(
                    """
                    SELECT id, note_title, note_type_id, COALESCE(updated_at, created_at) AS touched_at
                    FROM notes_ledger
                    WHERE note_title IN (?, ?, ?, ?)
                    ORDER BY datetime(COALESCE(updated_at, created_at)) DESC, id DESC
                    """,
                    (
                        f"Email | {entity_name}",
                        f"Call | {entity_name}",
                        f"Outgoing Call | {entity_name}",
                        f"Interaction | {entity_name}",
                    )
                )
            rows = cursor.fetchall()

            type_map = {}
            cursor.execute(
                """
                SELECT qualifier_id, qualifier_text
                FROM qualifiers
                WHERE parent_table = 'notes_ledger' AND qualifier_kind = 'Type'
                """
            )
            for qualifier_id, qualifier_text in cursor.fetchall():
                try:
                    type_map[int(qualifier_id)] = str(qualifier_text or "").strip()
                except Exception:
                    continue

            if type_filter and type_filter_lc != "all":
                filtered = []
                for note_id, note_title, note_type_id, touched_at in rows:
                    type_label = str(type_map.get(int(note_type_id), "") if note_type_id is not None else "").strip()
                    if type_label.casefold() == type_filter_lc:
                        filtered.append((note_id, note_title, note_type_id, touched_at))
                rows = filtered

            # Always include the note currently linked on the record, even if
            # older rows were created without table/record metadata.
            linked_note_id = None
            try:
                if self.current_record_index is not None and self.current_records and 0 <= self.current_record_index < len(self.current_records):
                    cols = {str(name).lower(): idx for idx, name in enumerate(self.current_table_columns or [])}
                    notes_idx = cols.get('notes')
                    if notes_idx is not None:
                        linked_raw = self.current_records[self.current_record_index][notes_idx]
                        if linked_raw is not None and str(linked_raw).strip().isdigit():
                            linked_note_id = int(str(linked_raw).strip())
            except Exception:
                linked_note_id = None

            if linked_note_id is not None and all(int(r[0]) != linked_note_id for r in rows if r and len(r) >= 1):
                cursor.execute(
                    """
                    SELECT id, note_title, note_type_id, COALESCE(updated_at, created_at) AS touched_at
                    FROM notes_ledger
                    WHERE id = ?
                    """,
                    (linked_note_id,)
                )
                linked_row = cursor.fetchone()
                if linked_row:
                    rows.append(linked_row)

            cursor.close()
            conn.close()

            return [
                (note_id, f"{str(created_at)} | {str(type_map.get(int(note_type_id), 'Unclassified') if note_type_id is not None else 'Unclassified')} | {note_title} | #{note_id}")
                for note_id, note_title, note_type_id, created_at in rows
            ]
        except Exception as e:
            self.log_error(f"load_selected_entity_email_notes: {e}")
            return []

    def load_fk_reference_data(self):
        self.log_debug("load_fk_reference_data: start")
        self.fk_reference_data = {}
        if not hasattr(self, 'missing_fk_tables') or self.missing_fk_tables is None:
            self.missing_fk_tables = set()
        seen_tables = set()
        for (_table_name, _field_name), (q_table, display_field) in self.fk_field_map.items():
            if not q_table or q_table in seen_tables:
                continue
            if q_table in self.missing_fk_tables:
                continue
            seen_tables.add(q_table)
            display_field = self.get_q_table_display_field(q_table, display_field)
            if not display_field:
                self.log_debug(f"load_fk_reference_data: skip {q_table} (no display_field)")
                continue
            key_field = self.get_table_key_field(q_table)
            if not key_field:
                self.log_debug(f"load_fk_reference_data: skip {q_table} (no key_field)")
                continue
            try:
                if q_table == 'notes_ledger' and str(self.current_table or "").strip().lower() in ('peo', 'pla', 'ite'):
                    rows = self.load_selected_entity_email_notes(self.get_selected_record_note_type())
                elif self.is_virtual_qualifier_table(q_table):
                    parent_name, qualifier_kind = self.parse_virtual_qualifier_table(q_table)
                    conn, backend = self.get_record_maintenance_connection()
                    cursor = conn.cursor()
                    cursor.execute(
                        """
                        SELECT qualifier_id, qualifier_text
                        FROM qualifiers
                        WHERE parent_table = ? AND qualifier_kind = ?
                        ORDER BY qualifier_text COLLATE NOCASE ASC, qualifier_id ASC
                        """,
                        (parent_name, qualifier_kind)
                    )
                    rows = cursor.fetchall()
                    cursor.close()
                    conn.close()
                else:
                    conn, backend = self.get_record_maintenance_connection()
                    cursor = conn.cursor()
                    q_table_ident = self.quote_ident(q_table, backend)
                    key_ident = self.quote_ident(key_field, backend)
                    display_ident = self.quote_ident(display_field, backend)
                    if self.is_owner_scoped_table(q_table) and "owner_user_id" in {str(f).lower() for f in self.get_table_fields(q_table)}:
                        cursor.execute(
                            f"SELECT {key_ident}, {display_ident} FROM {q_table_ident} WHERE COALESCE(owner_user_id, '') = ? ORDER BY {display_ident} ASC",
                            (self.get_active_owner_user(),)
                        )
                    else:
                        cursor.execute(f"SELECT {key_ident}, {display_ident} FROM {q_table_ident} ORDER BY {display_ident} ASC")
                    rows = cursor.fetchall()
                    cursor.close()
                    conn.close()
                self.log_debug(f"load_fk_reference_data: loaded {q_table}.{display_field} rows={len(rows)}")
            except Exception as e:
                self.log_error(f"load_fk_reference_data: error loading {q_table}: {e}")
                if "1146" in str(e) or "doesn't exist" in str(e).lower():
                    self.missing_fk_tables.add(q_table)
                rows = []
            by_id = {row[0]: str(row[1]) for row in rows}
            by_value = {str(row[1]): row[0] for row in rows}
            self.fk_reference_data[q_table] = {
                'key_field': key_field,
                'display_field': display_field,
                'by_id': by_id,
                'by_value': by_value,
            }
            self.log_debug(f"load_fk_reference_data: cached {q_table} entries={len(by_id)}")
        self.log_debug(f"load_fk_reference_data: complete tables={list(self.fk_reference_data.keys())}")

    def get_qualifier_parent_table_options(self):
        return ["peo", "pla", "ite", "job"]

    def get_qualifier_kind_options(self, parent_table):
        mapping = {
            "peo": ["Type", "Category"],
            "pla": ["Type", "Category"],
            "ite": ["Type", "Category"],
            "job": ["Type", "Category"],
        }
        return mapping.get(str(parent_table).strip().lower(), ["Type", "Category"])

    def resolve_fk_display_value(self, table_name, field_name, raw_value):
        if raw_value is None:
            return ''
        lookup = self.get_fk_reference(table_name, field_name)
        if not lookup:
            return str(raw_value)
        q_table, _display_field = lookup
        if not q_table:
            return str(raw_value)
        if q_table not in self.fk_reference_data:
            self.load_fk_reference_data()
        cache = self.fk_reference_data.get(q_table, {})
        normalized = str(raw_value).strip()

        # Prefer id -> display mapping whenever the stored value is a numeric FK.
        try:
            fk_id = int(normalized)
            if fk_id in cache.get('by_id', {}):
                return cache['by_id'][fk_id]
        except Exception:
            pass

        if normalized in cache.get('by_value', {}):
            return normalized
        lower_to_original = {str(k).lower(): str(k) for k in cache.get('by_value', {}).keys()}
        return lower_to_original.get(normalized.lower(), str(raw_value))

    def resolve_fk_id(self, table_name, field_name, display_value):
        if display_value is None or display_value == '':
            return None
        lookup = self.get_fk_reference(table_name, field_name)
        if not lookup:
            return display_value
        q_table, _display_field = lookup
        if not q_table:
            return display_value
        if q_table not in self.fk_reference_data:
            self.load_fk_reference_data()
        cache = self.fk_reference_data.get(q_table, {})
        normalized = str(display_value).strip()
        column_type = self.get_table_column_type(table_name, field_name)
        is_text_column = bool(column_type) and any(token in column_type for token in ("char", "text", "enum", "set"))

        # notes_ledger must always resolve to integer id for peo/pla/ite notes FK.
        if q_table == 'notes_ledger':
            if normalized in cache.get('by_value', {}):
                return cache['by_value'][normalized]
            if normalized.isdigit():
                return int(normalized)
            lower_map = {str(k).lower(): v for k, v in cache.get('by_value', {}).items()}
            if normalized.lower() in lower_map:
                return lower_map[normalized.lower()]

            table_name_lc = str(table_name or "").strip().lower()
            field_name_lc = str(field_name or "").strip().lower()
            if table_name_lc in ('peo', 'pla', 'ite') and field_name_lc == 'notes':
                note_id = self.create_record_ledger_note(table_name_lc, normalized, self.get_selected_record_note_type())
                if note_id is not None:
                    return note_id
            return None

        # Text-keyed relationships store the q-table display label or alias.
        if is_text_column:
            if normalized in cache.get('by_value', {}):
                return normalized
            lower_to_original = {str(k).lower(): str(k) for k in cache.get('by_value', {}).keys()}
            if normalized.lower() in lower_to_original:
                return lower_to_original[normalized.lower()]
            if normalized.isdigit() and int(normalized) in cache.get('by_id', {}):
                return cache['by_id'][int(normalized)]
            return display_value

        # Numeric foreign keys should store the q-table id, even when the UI
        # shows a human-readable label from the q-table display column.
        if normalized in cache.get('by_value', {}):
            return cache['by_value'][normalized]
        lower_to_value = {str(k).lower(): v for k, v in cache.get('by_value', {}).items()}
        if normalized.lower() in lower_to_value:
            return lower_to_value[normalized.lower()]
        if normalized.isdigit():
            return int(normalized)
        
        # Direct match in by_value
        # No match found - log and return as-is
        self.log_debug(f"resolve_fk_id: no match for {table_name}.{field_name} '{normalized}'")
        return display_value

    def create_record_ledger_note(self, table_name, note_text, note_type_label=None):
        """Create a notes_ledger row linked to current selected record context."""
        try:
            if not self.ensure_notes_ledger_schema() or not self.table_exists("notes_ledger"):
                return None

            note_body_text = str(note_text or "").strip()
            if not note_body_text:
                return None

            context = self.get_selected_record_context()
            context_table = str(table_name or "").strip().lower()
            record_id = None
            display_name = context_table.upper()
            if context:
                selected_table, selected_id, selected_name = context
                if selected_table == context_table:
                    record_id = selected_id
                    display_name = selected_name or display_name

            now_local = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            note_title = f"Record Note | {display_name}"
            note_body = (
                f"Table: {context_table}\n"
                f"Record ID: {record_id if record_id is not None else 'unknown'}\n"
                f"Entity: {display_name}\n"
                f"Saved At: {now_local}\n\n"
                f"{note_body_text}"
            )

            conn, backend = self.get_record_maintenance_connection()
            cursor = conn.cursor()
            now_utc = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
            if not str(note_type_label or "").strip() or str(note_type_label).strip().lower() == "all":
                note_type_label = self.get_note_type_label_for_table(context_table)
            note_type_id = self.get_or_create_note_type_id(cursor, backend, note_type_label)
            token = self.sql_param_token(backend)
            cursor.execute(
                f"""
                INSERT INTO notes_ledger (note_title, note_type_id, note_body, created_at, updated_at)
                VALUES ({token}, {token}, {token}, {token}, {token})
                """,
                (note_title, note_type_id, note_body, now_utc, now_utc),
            )
            note_id = cursor.lastrowid
            conn.commit()
            try:
                cursor.close()
            except Exception:
                pass
            try:
                conn.close()
            except Exception:
                pass

            self.load_fk_reference_data()
            return int(note_id) if note_id is not None else None
        except Exception as e:
            self.log_error(f"create_record_ledger_note: {e}")
            return None

    def get_note_type_label_for_table(self, table_name):
        table_name_lc = str(table_name or "").strip().lower()
        mapping = {
            "peo": "Record",
            "pla": "Record",
            "ite": "Record",
        }
        return mapping.get(table_name_lc, "General")

    def get_or_create_note_type_id(self, cursor, backend, note_type_label):
        """Resolve or create qualifiers row for notes_ledger Type and return qualifier_id."""
        token = self.sql_param_token(backend)
        label = str(note_type_label or "General").strip() or "General"

        cursor.execute(
            f"""
            SELECT qualifier_id
            FROM qualifiers
            WHERE parent_table = {token} AND qualifier_kind = {token} AND lower(qualifier_text) = lower({token})
            LIMIT 1
            """,
            ("notes_ledger", "Type", label),
        )
        existing = cursor.fetchone()
        if existing and existing[0] is not None:
            return int(existing[0])

        cursor.execute(
            f"""
            INSERT INTO qualifiers (parent_table, qualifier_kind, qualifier_text, sort_order, is_active)
            VALUES ({token}, {token}, {token}, 0, 1)
            """,
            ("notes_ledger", "Type", label),
        )
        return int(cursor.lastrowid)

    def load_table_data(self, table_name):
        # ...table_tree is always initialized from Task Maintenance screen; guard removed
        try:
            if self._tree_render_after_id:
                try:
                    self.root.after_cancel(self._tree_render_after_id)
                except Exception:
                    pass
                self._tree_render_after_id = None

            self.current_table_columns = self.get_table_fields(table_name)
            if not self.current_table_columns:
                self.detail_text.delete("1.0", tk.END)
                self.detail_text.insert(tk.END, f"Error: Table `{table_name}` has no accessible columns.")
                self.current_records = []
                self.current_record_index = None
                self.clear_record_form()
                self.clear_record_summary()
                self.table_tree.delete(*self.table_tree.get_children())
                return
            
            self.current_records = self.get_table_records(table_name)
            self.current_record_index = None
            self._pending_tree_select_index = None
            self.populate_table_tree()
            self.build_record_form()
            self.clear_record_summary()
            self.clear_record_form()
            primary_rm_tables = {"peo", "pla", "ite"}
            table_lc = str(table_name or "").strip().lower()
            
            if self.current_records:
                self.current_record_index = None
                self.table_tree.selection_remove(self.table_tree.selection())
                self.set_record_action_buttons(has_selection=False, adding_new=True)
                self.detail_text.delete("1.0", tk.END)
                if table_lc in primary_rm_tables:
                    self.detail_text.insert(
                        tk.END,
                        f"Loaded {len(self.current_records)} records from {table_name}. Zone 1 is blank for new entry; select a Zone 2 row to edit/delete."
                    )
                else:
                    self.detail_text.insert(tk.END, f"Loaded {len(self.current_records)} records from {table_name}. Zone 1 is ready for a new entry.")
            else:
                self.set_record_action_buttons(has_selection=False, adding_new=True)
                self.clear_record_form()
                self.clear_record_summary()
                self.detail_text.delete("1.0", tk.END)
                self.detail_text.insert(tk.END, f"Table `{table_name}` is empty. Enter values in Zone 1 and press RECORD.")
        except Exception as e:
            messagebox.showerror("Load Error", f"Unable to load table {table_name}: {e}")
            self.current_records = []
            self.current_table_columns = []
            self.current_record_index = None
            self.set_record_action_buttons(has_selection=False, adding_new=True)
            self.clear_record_form()
            self.clear_record_summary()
            self.table_tree.delete(*self.table_tree.get_children())

    def set_record_action_buttons(self, has_selection=False, adding_new=False):
        """Set CRUD state consistently for selected-record vs add-new workflows."""
        _ = adding_new
        if "RECORD" in self.crud_buttons:
            self.crud_buttons["RECORD"].config(state='normal', bg="#1e8449", fg="white")

        if "NEXT" in self.crud_buttons:
            self.crud_buttons["NEXT"].config(state='normal', bg="#1f5f8b", fg="white")

        if "DELETE" in self.crud_buttons:
            if has_selection:
                self.crud_buttons["DELETE"].config(state='normal', bg="#c0392b", fg="white")
            else:
                self.crud_buttons["DELETE"].config(state='disabled', bg="#95a5a6", fg="#2f6f2f", disabledforeground="#2f6f2f")

    def record_current_form(self):
        """Save new or edited record, then clear Zone 2 for the next operation."""
        try:
            if not self.current_table:
                messagebox.showwarning("Action Required", "Select a table first.")
                return
            if not self.record_form_has_values():
                messagebox.showwarning("Missing Value", "Enter or change values in Zone 1 before pressing SAVE.")
                return

            if self.write_record_from_form(show_messages=False):
                self.load_table_data(self.current_table)
                self.current_record_index = None
                try:
                    self.table_tree.selection_remove(self.table_tree.selection())
                except Exception:
                    pass
                self.clear_record_form()
                self.clear_record_summary()
                self.set_record_action_buttons(has_selection=False, adding_new=True)
                self.detail_text.delete('1.0', tk.END)
                self.detail_text.insert(tk.END, "Record saved. Zone 1 cleared.")
        except Exception as e:
            messagebox.showerror("Record Error", f"Unable to save record: {e}")

    def populate_table_tree(self):
        try:
            self.table_tree.delete(*self.table_tree.get_children())
            if not self.current_table_columns:
                self.table_tree["columns"] = ()
                return

            if self._tree_render_after_id:
                try:
                    self.root.after_cancel(self._tree_render_after_id)
                except Exception:
                    pass
                self._tree_render_after_id = None

            visible_columns = self.get_visible_table_columns(self.current_table, self.current_table_columns)
            if not visible_columns:
                visible_columns = [self.current_table_columns[0]] if self.current_table_columns else ["record"]

            self._table_tree_visible_columns = list(visible_columns)
            self.table_tree["columns"] = tuple(visible_columns)

            for col_name in visible_columns:
                label = self.get_record_field_label(self.current_table, col_name)
                self.table_tree.heading(col_name, text=label)

                field_width = self.get_record_form_field_width(self.current_table, col_name)
                width_px = max(90, min(280, int(field_width * 8)))

                anchor = "center" if col_name in ("id", "status_id", "class_id", "type_id") else "w"
                self.table_tree.column(col_name, width=width_px, minwidth=80, stretch=False, anchor=anchor)

            self._tree_render_index = 0
            self._render_table_tree_batch()
        except Exception as e:
            self.log_error(f"populate_table_tree: {e}")
            self.table_tree.delete(*self.table_tree.get_children())

    def _render_table_tree_batch(self, batch_size=300):
        try:
            total = len(self.current_records)
            if total == 0:
                self._tree_render_after_id = None
                return

            if self.is_performance_mode() and int(batch_size) > 140:
                batch_size = 140

            start = self._tree_render_index
            end = min(start + batch_size, total)
            visible_columns = list(getattr(self, "_table_tree_visible_columns", []))
            if not visible_columns:
                visible_columns = self.get_visible_table_columns(self.current_table, self.current_table_columns)

            for index in range(start, end):
                record = self.current_records[index]
                if not record or len(record) != len(self.current_table_columns):
                    continue
                row_values = []
                for field in visible_columns:
                    field_index = self.current_table_columns.index(field)
                    raw_value = record[field_index] if field_index < len(record) else None
                    display = self.resolve_fk_display_value(self.current_table, field, raw_value)
                    display_text = str(display or "")
                    if len(display_text) > 80:
                        display_text = display_text[:77] + "..."
                    row_values.append(display_text)
                self.table_tree.insert('', 'end', iid=str(index), values=tuple(row_values))

            self._tree_render_index = end
            if end < total:
                self._tree_render_after_id = self.root.after(1, self._render_table_tree_batch)
            else:
                self._tree_render_after_id = None
                self._apply_pending_tree_selection()
        except Exception as e:
            self._tree_render_after_id = None
            self.log_error(f"_render_table_tree_batch: {e}")

    def _apply_pending_tree_selection(self):
        try:
            idx = getattr(self, '_pending_tree_select_index', None)
            if idx is None:
                return
            self.apply_record_selection(idx, update_detail=False, sync_tree_selection=True)
            self._pending_tree_select_index = None
        except Exception as e:
            self.log_error(f"_apply_pending_tree_selection: {e}")

    def apply_record_selection(self, idx, update_detail=True, sync_tree_selection=False):
        """Single selection path: Zone 2 row -> Zone 1 editable form."""
        if not self.current_records:
            return False
        if idx < 0 or idx >= len(self.current_records):
            return False

        item_id = str(idx)
        if sync_tree_selection and hasattr(self, 'table_tree') and self.table_tree.exists(item_id):
            self.table_tree.selection_set(item_id)
            self.table_tree.focus(item_id)

        self.current_record_index = idx
        record = self.current_records[idx]
        if not record:
            return False

        self.display_record_summary(record)
        self.load_record_into_form(record)
        self.set_record_action_buttons(has_selection=True, adding_new=False)

        if update_detail:
            self.detail_text.delete('1.0', tk.END)
            self.detail_text.insert(tk.END, f"Selected record {idx+1} of {len(self.current_records)}. Edit fields and press RECORD.")
        return True

    def build_record_form(self):
        try:
            for child in self.form_inner.winfo_children():
                child.destroy()
            self.record_vars = {}
            self.form_fields = []
            self.record_note_type_var = None
            self.record_note_lookup_var = None
            self.record_note_lookup_widget = None
            self.record_note_type_widget = None
            if not self.current_table_columns:
                tk.Label(self.form_inner, text="No fields available", bg=self.rm_panel_bg, fg=self.rm_line_color, font=self.rm_font).grid(row=0, column=0, padx=20, pady=20)
                return
            
            self.load_fk_reference_data()
            # Special case: shared qualifier maintenance uses one single row.
            if self.current_table == "qualifiers":
                self._build_qualifier_form()
                return

            # Hide the primary key (first field) for ALL tables
            form_columns = self.get_visible_table_columns(self.current_table, self.current_table_columns)
            compact_layout = self.use_compact_record_layout(self.current_table)

            # Layout: render only real table fields; no filler boxes.
            num_cols = self.get_record_form_num_cols(self.current_table)
            for idx, field in enumerate(form_columns):
                row = idx // num_cols
                col = idx % num_cols
                field_width = self.get_record_form_field_width(self.current_table, field)
                field_px_width = max(68, min(180, (field_width * 8) + 16))
                
                field_container = tk.Frame(self.form_inner, bg=self.rm_panel_bg, relief='solid', bd=1, highlightthickness=1, highlightbackground=self.rm_line_color)
                field_container.grid(row=row, column=col, padx=4, pady=2, sticky=('nw' if compact_layout else 'nsew'))
                if compact_layout:
                    field_container.configure(width=field_px_width, height=50)
                    field_container.pack_propagate(False)

                field_label = self.get_record_field_label(self.current_table, field)
                tk.Label(field_container, text=field_label, anchor='w', bg=self.rm_panel_bg, font=self.rm_bold_font, fg=self.rm_line_color).pack(fill='x', padx=4, pady=(2, 1))
                var = tk.StringVar()
                fk_target = self.get_fk_reference(self.current_table, field)
                self.log_debug(f"build_record_form: FK lookup {self.current_table}.{field} -> {fk_target}")
                if fk_target:
                    q_table, _ = fk_target
                    options = []
                    if q_table in self.fk_reference_data:
                        options = list(self.fk_reference_data[q_table]['by_id'].values())
                        field_name_lc = str(field).strip().lower()
                        if field_name_lc.endswith("_type_id") or field_name_lc == "type_id" or field_name_lc.endswith("_cat_id") or field_name_lc in ("cat_id", "category_id"):
                            options = sorted(options, key=lambda value: str(value).casefold())
                        self.log_debug(f"build_record_form: {field} uses {q_table} options={len(options)}")
                    else:
                        self.log_debug(f"build_record_form: {field} -> {q_table} not loaded")
                    field_name_lc = str(field).strip().lower()
                    if field_name_lc == "state" and str(self.current_table).strip().lower() in ("peo", "pla"):
                        merged_states = [str(v).strip().upper() for v in options if str(v).strip()]
                        for st in self.get_state_options():
                            if st not in merged_states:
                                merged_states.append(st)
                        options = merged_states
                    combo_state = 'readonly'
                    if q_table == 'notes_ledger' and field_name_lc == 'notes':
                        combo_state = 'normal'
                    combo = ttk.Combobox(field_container, textvariable=var, values=options, state=combo_state, font=self.rm_font, width=field_width, foreground="black")
                    if compact_layout:
                        combo.pack(anchor='w', padx=4, pady=(0, 2))
                    else:
                        combo.pack(fill='x', padx=4, pady=(0, 2))
                    if q_table == 'notes_ledger' and field_name_lc == 'notes':
                        self.record_note_lookup_var = var
                        self.record_note_lookup_widget = combo
                        type_frame = tk.Frame(field_container, bg=self.rm_panel_bg)
                        if compact_layout:
                            type_frame.pack(anchor='w', padx=4, pady=(0, 2))
                        else:
                            type_frame.pack(fill='x', padx=4, pady=(0, 2))
                        tk.Label(type_frame, text='Type', bg=self.rm_panel_bg, fg=self.rm_line_color, font=self.rm_font).pack(side='left', padx=(0, 4))
                        self.record_note_type_var = tk.StringVar(value=self.get_note_type_label_for_table(self.current_table))
                        note_type_options = self.get_record_note_type_options()
                        type_combo = ttk.Combobox(
                            type_frame,
                            textvariable=self.record_note_type_var,
                            values=note_type_options,
                            state='readonly',
                            font=self.rm_font,
                            width=max(10, min(18, field_width - 2)),
                            foreground="black",
                        )
                        type_combo.pack(side='left')
                        type_combo.bind("<<ComboboxSelected>>", self.on_record_note_type_changed, add="+")
                        self.record_note_type_widget = type_combo
                    if field_name_lc == "state" and str(self.current_table).strip().lower() in ("peo", "pla"):
                        combo.bind("<KeyPress>", self.handle_combobox_typeahead, add="+")
                        combo.bind("<FocusOut>", self.clear_combobox_typeahead, add="+")
                        combo.bind("<<ComboboxSelected>>", self.on_state_selected_advance, add="+")
                        combo.bind("<Return>", self.on_state_selected_advance, add="+")
                        combo.bind("<KP_Enter>", self.on_state_selected_advance, add="+")
                    self.record_vars[field] = var
                    self.form_fields.append(combo)
                else:
                    entry = tk.Entry(field_container, textvariable=var, width=field_width, font=self.rm_font, fg="black", bg="white")
                    if compact_layout:
                        entry.pack(anchor='w', padx=4, pady=(0, 2))
                    else:
                        entry.pack(fill='x', padx=4, pady=(0, 2))
                    if str(self.current_table).strip().lower() == "peo" and str(field).strip().lower() == "email":
                        entry.configure(cursor="hand2")
                        entry.bind("<Double-Button-1>", lambda e, v=var: self._send_email_to_address(v.get()))
                    self.record_vars[field] = var
                    self.form_fields.append(entry)
            
            # Configure equal column widths
            max_grid_cols = min(num_cols, max(1, len(form_columns)))
            for col in range(max_grid_cols):
                self.form_inner.grid_columnconfigure(col, weight=(0 if compact_layout else 1))
            
            # Bind Tab navigation for form fields
            if self.form_fields:
                self.bind_tab_navigation(self.form_fields)
                self.bind_enter_navigation(self.form_fields, self.submit_record_form_and_reset, self.update_record_change_preview)
            self.refresh_record_note_lookup_options()
            self.update_record_change_preview()
        except Exception as e:
            self.log_error(f"build_record_form: {e}")

    def _build_qualifier_form(self):
        try:
            for child in self.form_inner.winfo_children():
                child.destroy()
            self.record_vars = {}
            self.form_fields = []
            self.qualifier_parent_widget = None
            self.qualifier_kind_widget = None
            compact_layout = self.use_compact_record_layout(self.current_table)

            form_columns = self.current_table_columns[1:]
            num_cols = self.get_record_form_num_cols(self.current_table)

            for idx, field in enumerate(form_columns):
                field_container = tk.Frame(self.form_inner, bg=self.rm_panel_bg, relief='solid', bd=1, highlightthickness=1, highlightbackground=self.rm_line_color)
                field_width = 16 if field in ("qualifier_text", "qualifier_kind") else 12
                field_px_width = max(68, min(180, (field_width * 8) + 16))
                field_container.grid(row=0, column=idx, padx=5, pady=5, sticky=('nw' if compact_layout else 'nsew'))
                if compact_layout:
                    field_container.configure(width=field_px_width, height=50)
                    field_container.pack_propagate(False)
                label_text = {
                    "parent_table": "Type",
                    "qualifier_kind": "Qualifier Kind",
                    "qualifier_text": "Qualifier Value",
                    "sort_order": "Sort Order",
                    "is_active": "Active",
                }.get(field, field)
                tk.Label(field_container, text=label_text, anchor='w', bg=self.rm_panel_bg, font=self.rm_bold_font, fg="black").pack(fill='x', padx=5, pady=(3, 2))
                var = tk.StringVar()

                if field == "parent_table":
                    combo = ttk.Combobox(
                        field_container,
                        textvariable=var,
                        values=self.get_qualifier_parent_table_options(),
                        state='readonly',
                        font=self.rm_font,
                        width=16,
                        foreground="black",
                    )
                    if compact_layout:
                        combo.pack(anchor='w', padx=5, pady=(0, 3))
                    else:
                        combo.pack(fill='x', padx=5, pady=(0, 3))
                    combo.bind("<<ComboboxSelected>>", self._on_qualifier_parent_table_changed)
                    self.record_vars[field] = var
                    self.qualifier_parent_widget = combo
                    self.form_fields.append(combo)
                    continue

                if field == "qualifier_kind":
                    combo = ttk.Combobox(
                        field_container,
                        textvariable=var,
                        values=[],
                        state='readonly',
                        font=self.rm_font,
                        width=16,
                        foreground="black",
                    )
                    if compact_layout:
                        combo.pack(anchor='w', padx=5, pady=(0, 3))
                    else:
                        combo.pack(fill='x', padx=5, pady=(0, 3))
                    self.record_vars[field] = var
                    self.qualifier_kind_widget = combo
                    self.form_fields.append(combo)
                    continue

                if field == "is_active":
                    combo = ttk.Combobox(
                        field_container,
                        textvariable=var,
                        values=["1", "0"],
                        state='readonly',
                        font=self.rm_font,
                        width=8,
                        foreground="black",
                    )
                    if compact_layout:
                        combo.pack(anchor='w', padx=5, pady=(0, 3))
                    else:
                        combo.pack(fill='x', padx=5, pady=(0, 3))
                    var.set("1")
                    self.record_vars[field] = var
                    self.form_fields.append(combo)
                    continue

                entry = tk.Entry(field_container, textvariable=var, width=16 if field == "qualifier_text" else 12, font=self.rm_font, fg="black", bg="white")
                if compact_layout:
                    entry.pack(anchor='w', padx=5, pady=(0, 3))
                else:
                    entry.pack(fill='x', padx=5, pady=(0, 3))
                self.record_vars[field] = var
                self.form_fields.append(entry)

            max_grid_cols = min(num_cols, max(1, len(form_columns)))
            for col in range(max_grid_cols):
                self.form_inner.grid_columnconfigure(col, weight=(0 if compact_layout else 1))

            # Initialize parent/kind after both widgets exist.
            default_parent = str(getattr(self, "qualifier_context_parent", "") or "").strip().lower()
            if "parent_table" in self.record_vars:
                self.record_vars["parent_table"].set(default_parent)
                self._on_qualifier_parent_table_changed()

            if self.form_fields:
                self.bind_tab_navigation(self.form_fields)
                self.bind_enter_navigation(self.form_fields, self.submit_record_form_and_reset, self.update_record_change_preview)
            self.update_record_change_preview()
        except Exception as e:
            self.log_error(f"_build_qualifier_form: {e}")

    def _on_qualifier_parent_table_changed(self, event=None):
        _ = event
        parent_value = self.record_vars.get("parent_table").get().strip() if self.record_vars.get("parent_table") else ""
        kind_widget = getattr(self, "qualifier_kind_widget", None)
        if kind_widget is not None:
            options = self.get_qualifier_kind_options(parent_value)
            kind_widget.configure(values=options)
            current_kind = self.record_vars.get("qualifier_kind").get().strip()
            if current_kind not in options:
                if "Type" in options:
                    self.record_vars.get("qualifier_kind").set("Type")
                elif options:
                    self.record_vars.get("qualifier_kind").set(options[0])
                else:
                    self.record_vars.get("qualifier_kind").set("")
        self.qualifier_context_parent = parent_value or None

        # While editing shared qualifiers, Zone 3 should only show rows for
        # the currently selected parent table.
        if self.current_table == "qualifiers":
            self.current_records = self.get_table_records("qualifiers")
            self.current_record_index = None
            self.populate_table_tree()
            self.clear_record_summary()
            try:
                self.table_tree.selection_remove(self.table_tree.selection())
            except Exception:
                pass
            if hasattr(self, 'detail_text'):
                self.detail_text.delete("1.0", tk.END)
                if self.qualifier_context_parent:
                    self.detail_text.insert(
                        tk.END,
                        f"Showing qualifiers for parent table: {self.qualifier_context_parent}."
                    )
                else:
                    self.detail_text.insert(tk.END, "Showing qualifiers for all parent tables.")

    def submit_record_form_and_reset(self):
        """Keyboard submit path: same behavior as pressing RECORD."""
        self.record_current_form()

    def update_record_change_preview(self):
        # Mirror preview removed: no-op kept for compatibility with existing callbacks.
        return

    def _run_debounced_zone3_refresh(self):
        return

    def refresh_zone3_fields(self):
        return

    def on_record_note_type_changed(self, event=None):
        _ = event
        self.refresh_record_note_lookup_options()

    def refresh_record_note_lookup_options(self):
        try:
            if str(self.current_table or "").strip().lower() not in ("peo", "pla", "ite"):
                return
            if self.record_note_lookup_widget is None:
                return
            selected = str(self.record_note_lookup_var.get() or "").strip() if self.record_note_lookup_var else ""
            self.load_fk_reference_data()
            options = []
            if "notes_ledger" in self.fk_reference_data:
                options = list(self.fk_reference_data["notes_ledger"].get("by_id", {}).values())
            self.record_note_lookup_widget.configure(values=options)
            if selected and selected in options and self.record_note_lookup_var is not None:
                self.record_note_lookup_var.set(selected)
            elif self.record_note_lookup_var is not None and selected and selected not in options and selected.isdigit():
                # Keep direct id entries for power users.
                self.record_note_lookup_var.set(selected)
        except Exception as e:
            self.log_error(f"refresh_record_note_lookup_options: {e}")

    def clear_record_form(self):
        try:
            if self.record_vars:
                for var in self.record_vars.values():
                    if var:
                        var.set("")
            if self.record_note_type_var is not None:
                self.record_note_type_var.set(self.get_note_type_label_for_table(self.current_table))
            self.refresh_record_note_lookup_options()
            self.update_record_change_preview()
        except Exception as e:
            self.log_error(f"clear_record_form: {e}")

    def clear_record_summary(self):
        try:
            self.selected_record_snapshot = {}
        except Exception as e:
            self.log_error(f"clear_record_summary: {e}")

    def display_record_summary(self, record):
        try:
            self.log_debug(f"display_record_summary: record={record[:3] if record else None}")

            if not record or not self.current_table_columns:
                self.log_debug("display_record_summary: no record or columns")
                self.selected_record_snapshot = {}
                return
            
            # Hide the primary key (first field) for ALL tables
            display_columns = self.get_visible_table_columns(self.current_table, self.current_table_columns)
            self.log_debug(f"display_record_summary: fields={len(display_columns)}")

            self.selected_record_snapshot = {}
            for field in display_columns:
                field_index = self.current_table_columns.index(field)
                value = record[field_index] if field_index < len(record) else None
                val_str = self.resolve_fk_display_value(self.current_table, field, value)
                val_str = '' if val_str is None else str(val_str)
                self.selected_record_snapshot[field] = val_str
            self.log_debug(f"display_record_summary: rendered fields={len(display_columns)}")
        except Exception as e:
            self.log_error(f"display_record_summary: {e}")

    def load_record_into_form(self, record):
        try:
            self.log_debug(f"load_record_into_form: record={record[:3] if record else None}")
            if not record or not self.current_table_columns or not self.record_vars:
                self.log_debug("load_record_into_form: early return")
                return
            
            # Hide the primary key (first field) for ALL tables
            form_columns = self.get_visible_table_columns(self.current_table, self.current_table_columns)
            self.log_debug(f"load_record_into_form: fields={len(form_columns)}")
            
            for field in form_columns:
                field_index = self.current_table_columns.index(field)
                value = record[field_index] if field_index < len(record) else None
                if field in self.record_vars:
                    display_value = self.resolve_fk_display_value(self.current_table, field, value)
                    val_str = '' if display_value is None else str(display_value)[:50]
                    self.record_vars[field].set(val_str)
                else:
                    self.log_debug(f"load_record_into_form: missing field var {field}")
            self.log_debug(f"load_record_into_form: populated fields={len(form_columns)}")
        except Exception as e:
            self.log_error(f"load_record_into_form: {e}")
            import traceback
            traceback.print_exc()

    def on_record_select(self, event):
        _ = event
        try:
            selection = self.table_tree.selection()
            self.log_debug(f"on_record_select: selection={selection}")
            if not selection or not self.current_records:
                self.log_debug("on_record_select: no selection or no records")
                return
            idx = int(selection[0])
            if not self.apply_record_selection(idx, update_detail=True, sync_tree_selection=False):
                self.log_debug(f"on_record_select: unable to apply selection index={idx}")
        except Exception as e:
            self.log_error(f"on_record_select: {e}")
            import traceback
            traceback.print_exc()

    def record_form_has_values(self):
        """Return True when any visible form field has user-entered data."""
        if not self.record_vars:
            return False
        for var in self.record_vars.values():
            try:
                if str(var.get()).strip():
                    return True
            except Exception:
                continue
        return False

    def write_record_from_form(self, show_messages=True):
        try:
            if not self.current_table:
                messagebox.showwarning("Action Required", "Select a table first.")
                return False
            if not self.current_table_columns or not self.record_vars:
                messagebox.showerror("Edit Error", "Cannot edit: form is not ready.")
                return False

            # Dedicated save path for the shared qualifiers table (not virtual).
            if self.current_table == "qualifiers":
                parent_table = str(self.record_vars.get("parent_table", tk.StringVar()).get() or "").strip()
                qualifier_kind = str(self.record_vars.get("qualifier_kind", tk.StringVar()).get() or "").strip()
                qualifier_text = str(self.record_vars.get("qualifier_text", tk.StringVar()).get() or "").strip()

                if not parent_table or not qualifier_kind or not qualifier_text:
                    if show_messages:
                        messagebox.showwarning("Missing Value", "Parent Table, Qualifier Kind, and Qualifier Value are all required.")
                    return False

                pk_value = None
                if self.current_record_index is not None and self.current_records and self.current_record_index < len(self.current_records):
                    pk_value = self.current_records[self.current_record_index][0]

                conn = None
                cursor = None
                try:
                    conn, _ = self.get_record_maintenance_connection()
                    cursor = conn.cursor()
                    if pk_value is None:
                        cursor.execute(
                                    """INSERT INTO qualifiers (parent_table, qualifier_kind, qualifier_text, sort_order, is_active)
                                        VALUES (?, ?, ?, 0, 1)""",
                                    (parent_table, qualifier_kind, qualifier_text),
                        )
                    else:
                        cursor.execute(
                                    """UPDATE qualifiers SET parent_table=?, qualifier_kind=?, qualifier_text=?
                                        WHERE qualifier_id=?""",
                                    (parent_table, qualifier_kind, qualifier_text, pk_value),
                        )
                    conn.commit()
                finally:
                    if cursor is not None:
                        try:
                            cursor.close()
                        except Exception:
                            pass
                    if conn is not None:
                        try:
                            conn.close()
                        except Exception:
                            pass
                if show_messages:
                    messagebox.showinfo("Saved", "Qualifier saved.")
                return True

            if self.is_virtual_qualifier_table(self.current_table):
                parent_name, qualifier_kind = self.parse_virtual_qualifier_table(self.current_table)
                field_name = self.current_table_columns[1]
                qualifier_text = str(self.record_vars.get(field_name).get() or "").strip()
                if not qualifier_text:
                    messagebox.showwarning("Missing Value", f"Enter a {qualifier_kind} value before saving.")
                    return False

                pk_value = None
                if self.current_record_index is not None and self.current_records and self.current_record_index < len(self.current_records):
                    pk_value = self.current_records[self.current_record_index][0]

                conn = None
                cursor = None
                try:
                    conn, _backend = self.get_record_maintenance_connection()
                    cursor = conn.cursor()
                    if pk_value is None:
                        cursor.execute(
                            """
                            INSERT INTO qualifiers (parent_table, qualifier_kind, qualifier_text, sort_order, is_active)
                            VALUES (?, ?, ?, 0, 1)
                            """,
                            (parent_name, qualifier_kind, qualifier_text)
                        )
                    else:
                        cursor.execute(
                            "UPDATE qualifiers SET qualifier_text = ? WHERE qualifier_id = ?",
                            (qualifier_text, pk_value)
                        )
                    conn.commit()
                finally:
                    if cursor is not None:
                        try:
                            cursor.close()
                        except Exception:
                            pass
                    if conn is not None:
                        try:
                            conn.close()
                        except Exception:
                            pass
                if show_messages:
                    messagebox.showinfo("Saved", "Qualifier saved.")
                return True
            
            pk_field = self.current_table_columns[0]
            
            # Exclude primary key field from save for ALL tables
            save_fields = [
                field for field in self.current_table_columns
                if field != pk_field
                and not (self.is_owner_scoped_table(self.current_table) and str(field).lower() == 'owner_user_id')
            ]
            values = []
            for field in save_fields:
                raw_value = self.record_vars[field].get() if field in self.record_vars else ""
                if self.current_table in ('peo', 'pla'):
                    field_lc = str(field).lower()
                    if field_lc == 'state':
                        raw_value = str(raw_value or "").strip()[:3]
                    elif field_lc == 'zip':
                        raw_value = str(raw_value or "").strip()[:12]
                if self.current_table == 'peo':
                    field_lc = str(field).lower()
                    if field_lc == 'initials':
                        raw_value = str(raw_value or "").strip()[:4]

                values.append(self.resolve_fk_id(self.current_table, field, raw_value))
            
            self.log_debug(f"edit_record: save_fields={save_fields}")
            self.log_debug(f"edit_record: values={values}")
            
            pk_value = None
            if self.current_record_index is not None and self.current_records:
                if self.current_record_index < len(self.current_records):
                    pk_value = self.current_records[self.current_record_index][0]

            saved_pk_value = None
            last_lock_error = None
            for attempt in range(5):
                conn = None
                cursor = None
                try:
                    conn, backend = self.get_record_maintenance_connection()
                    cursor = conn.cursor()

                    if pk_value is None:
                        insert_columns = save_fields
                        insert_values = values
                        if self.is_owner_scoped_table(self.current_table):
                            insert_columns = list(insert_columns) + ['owner_user_id']
                            insert_values = list(insert_values) + [self.get_active_owner_user()]
                        columns_sql = ', '.join(self.quote_ident(col, backend) for col in insert_columns)
                        placeholders = ', '.join([self.sql_param_token(backend)] * len(insert_columns))
                        table_ident = self.quote_ident(self.current_table, backend)
                        self.log_debug(f"edit_record: INSERT {self.current_table} columns={insert_columns}")
                        cursor.execute(f"INSERT INTO {table_ident} ({columns_sql}) VALUES ({placeholders})", tuple(insert_values))
                        saved_pk_value = cursor.lastrowid
                    else:
                        set_columns = save_fields
                        token = self.sql_param_token(backend)
                        set_clause = ', '.join(f"{self.quote_ident(col, backend)}={token}" for col in set_columns)
                        update_values = values + [pk_value]
                        table_ident = self.quote_ident(self.current_table, backend)
                        pk_ident = self.quote_ident(pk_field, backend)
                        self.log_debug(f"edit_record: UPDATE {self.current_table} set_columns={set_columns}")
                        if self.is_owner_scoped_table(self.current_table):
                            update_values = update_values + [self.get_active_owner_user()]
                            cursor.execute(
                                f"UPDATE {table_ident} SET {set_clause} WHERE {pk_ident}={token} AND COALESCE(owner_user_id, '')={token}",
                                tuple(update_values)
                            )
                        else:
                            cursor.execute(f"UPDATE {table_ident} SET {set_clause} WHERE {pk_ident}={token}", tuple(update_values))
                        saved_pk_value = pk_value

                    conn.commit()
                    if show_messages:
                        messagebox.showinfo("Saved", "New record added." if pk_value is None else "Record updated.")
                    break
                except sqlite3.OperationalError as lock_exc:
                    msg = str(lock_exc).lower()
                    is_transient_lock = ("locked" in msg) or ("busy" in msg)
                    if conn is not None:
                        try:
                            conn.rollback()
                        except Exception:
                            pass
                    if (not is_transient_lock) or attempt >= 4:
                        raise
                    last_lock_error = lock_exc
                    try:
                        self.log_debug(f"edit_record: transient lock while saving {self.current_table} (attempt {attempt + 1}/5)")
                    except Exception:
                        pass
                    time.sleep(0.15 * (attempt + 1))
                finally:
                    if cursor is not None:
                        try:
                            cursor.close()
                        except Exception:
                            pass
                    if conn is not None:
                        try:
                            conn.close()
                        except Exception:
                            pass

            if saved_pk_value is None and pk_value is None and last_lock_error is not None:
                raise last_lock_error

            if self.current_table == 'peo' and saved_pk_value:
                type_idx = save_fields.index('peo_type_id') if 'peo_type_id' in save_fields else None
                entity_type = str(self.resolve_fk_display_value('peo', 'peo_type_id', values[type_idx])).strip() if type_idx is not None and values[type_idx] is not None else ""
                if entity_type.lower() == 'employee':
                    self.open_employee_info_form(int(saved_pk_value))

            return True
        except Exception as e:
            messagebox.showerror("DB Error", f"Unable to save record: {e}")
            return False

    def open_employee_info_form(self, entity_id):
        """Collect or update p_emp details for a peo row marked as Employee."""
        if not entity_id:
            return
        self.ensure_entity_schema()
        employee_name = "(Unknown Employee)"

        existing = {
            'hire_date': '',
            'term_date': '',
            'pay_basis': '',
            'salary': '',
            'emer_contact': '',
            'emer_phone': '',
        }
        try:
            conn = self._db()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT e.name, p.hire_date, p.term_date, p.pay_basis, p.salary, p.emer_contact, p.emer_phone
                FROM peo e
                LEFT JOIN p_emp p ON p.id = e.peo_id
                WHERE e.peo_id = ?
                """,
                (entity_id,)
            )
            row = cursor.fetchone()
            cursor.close()
            conn.close()
            if row:
                employee_name = '' if row[0] is None else str(row[0]).strip()
                if not employee_name:
                    employee_name = "(Unknown Employee)"
                existing = {
                    'hire_date': '' if row[1] is None else str(row[1]),
                    'term_date': '' if row[2] is None else str(row[2]),
                    'pay_basis': '' if row[3] is None else str(row[3]),
                    'salary': '' if row[4] is None else str(row[4]),
                    'emer_contact': '' if row[5] is None else str(row[5]),
                    'emer_phone': '' if row[6] is None else str(row[6]),
                }
        except Exception as e:
            messagebox.showerror("DB Error", f"Unable to load p_emp details: {e}")
            return

        win = tk.Toplevel(self.root)
        win.title(f"Employee Info | {employee_name} | Entity {entity_id}")
        win.transient(self.root)
        win.grab_set()
        win.configure(bg="#e6f4e6")

        frame = tk.Frame(win, bg="#e6f4e6", padx=12, pady=12)
        frame.pack(fill='both', expand=True)

        vars_map = {
            'hire_date': tk.StringVar(value=existing['hire_date']),
            'term_date': tk.StringVar(value=existing['term_date']),
            'pay_basis': tk.StringVar(value=existing['pay_basis']),
            'salary': tk.StringVar(value=existing['salary']),
            'emer_contact': tk.StringVar(value=existing['emer_contact']),
            'emer_phone': tk.StringVar(value=existing['emer_phone']),
        }

        row = 0
        tk.Label(frame, text=f"Employee: {employee_name}", bg="#e6f4e6", font=("Helvetica", 12, "bold")).grid(row=row, column=0, columnspan=2, sticky='w', pady=(0, 4))
        row += 1
        tk.Label(frame, text=f"p_emp details for peo id {entity_id}", bg="#e6f4e6", font=("Helvetica", 12)).grid(row=row, column=0, columnspan=2, sticky='w', pady=(0, 10))
        row += 1

        fields = [
            ("hire_date (YYYY-MM-DD)", 'hire_date'),
            ("term_date (YYYY-MM-DD)", 'term_date'),
            ("pay_basis", 'pay_basis'),
            ("salary", 'salary'),
            ("emer_contact", 'emer_contact'),
            ("emer_phone", 'emer_phone'),
        ]
        for label, key in fields:
            tk.Label(frame, text=label, bg="#e6f4e6", anchor='w').grid(row=row, column=0, sticky='w', padx=(0, 10), pady=4)
            tk.Entry(frame, textvariable=vars_map[key], width=30).grid(row=row, column=1, sticky='w', pady=4)
            row += 1

        def save_emp():
            salary_raw = vars_map['salary'].get().strip()
            salary_val = None
            if salary_raw:
                try:
                    salary_val = Decimal(salary_raw)
                except Exception:
                    messagebox.showwarning("Invalid Salary", "Salary must be numeric.")
                    return

            try:
                conn = self._db()
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO p_emp (id, hire_date, term_date, pay_basis, salary, emer_contact, emer_phone)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        hire_date = excluded.hire_date,
                        term_date = excluded.term_date,
                        pay_basis = excluded.pay_basis,
                        salary = excluded.salary,
                        emer_contact = excluded.emer_contact,
                        emer_phone = excluded.emer_phone
                    """,
                    (
                        entity_id,
                        vars_map['hire_date'].get().strip() or None,
                        vars_map['term_date'].get().strip() or None,
                        vars_map['pay_basis'].get().strip() or None,
                        salary_val,
                        vars_map['emer_contact'].get().strip() or None,
                        vars_map['emer_phone'].get().strip() or None,
                    )
                )
                conn.commit()
                cursor.close()
                conn.close()
                messagebox.showinfo("Saved", "Employee details saved to p_emp.")
                win.destroy()
            except Exception as e:
                messagebox.showerror("DB Error", f"Unable to save p_emp details: {e}")

        btns = tk.Frame(frame, bg="#e6f4e6")
        btns.grid(row=row, column=0, columnspan=2, sticky='w', pady=(10, 0))
        tk.Button(btns, text="Save", width=12, command=save_emp, bg="#27ae60", fg="white").pack(side='left', padx=(0, 8))
        tk.Button(btns, text="Skip", width=12, command=win.destroy, bg="#7f8c8d", fg="white").pack(side='left')

    def next_record(self):
        try:
            # NEXT returns to the control screen.
            self.show_main_menu()
        except Exception as e:
            messagebox.showerror("Navigation Error", f"Error navigating to next record: {e}")

    def _get_qualifier_reference_counts(self, qualifier_id):
        """Return [(table, column, count), ...] for owner-scoped rows referencing this qualifier."""
        refs = []
        conn = None
        cursor = None
        try:
            owner = self.get_active_owner_user()
            checks = [
                ("peo", "peo_type_id"),
                ("peo", "peo_cat_id"),
                ("pla", "pla_type_id"),
                ("pla", "pla_cat_id"),
                ("ite", "ite_type_id"),
                ("ite", "ite_cat_id"),
            ]
            conn, _backend = self.get_record_maintenance_connection()
            cursor = conn.cursor()
            for table_name, col_name in checks:
                cursor.execute(
                    f"SELECT COUNT(*) FROM {table_name} WHERE {col_name} = ? AND COALESCE(owner_user_id, '') = ?",
                    (qualifier_id, owner),
                )
                count = int(self.fetch_scalar(cursor, 0) or 0)
                if count > 0:
                    refs.append((table_name, col_name, count))
        except Exception as e:
            self.log_error(f"_get_qualifier_reference_counts: {e}")
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
        return refs

    def _clear_qualifier_references(self, qualifier_id):
        """Set dependent qualifier foreign keys to NULL for the active owner."""
        owner = self.get_active_owner_user()
        checks = [
            ("peo", "peo_type_id"),
            ("peo", "peo_cat_id"),
            ("pla", "pla_type_id"),
            ("pla", "pla_cat_id"),
            ("ite", "ite_type_id"),
            ("ite", "ite_cat_id"),
        ]
        for attempt in range(5):
            conn = None
            cursor = None
            try:
                conn, _backend = self.get_record_maintenance_connection()
                cursor = conn.cursor()
                for table_name, col_name in checks:
                    cursor.execute(
                        f"UPDATE {table_name} SET {col_name} = NULL WHERE {col_name} = ? AND COALESCE(owner_user_id, '') = ?",
                        (qualifier_id, owner),
                    )
                conn.commit()
                return True
            except sqlite3.OperationalError as lock_exc:
                msg = str(lock_exc).lower()
                is_transient_lock = ("locked" in msg) or ("busy" in msg)
                if conn is not None:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                if (not is_transient_lock) or attempt >= 4:
                    raise
                time.sleep(0.15 * (attempt + 1))
            finally:
                if cursor is not None:
                    try:
                        cursor.close()
                    except Exception:
                        pass
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
        return False

    def delete_record(self):
        try:
            if not self.current_records:
                messagebox.showwarning("Action Required", "No records are loaded to delete.")
                return

            selected_idx = self.current_record_index
            if (selected_idx is None or selected_idx < 0 or selected_idx >= len(self.current_records)) and hasattr(self, 'table_tree'):
                selection = self.table_tree.selection()
                if selection:
                    try:
                        selected_idx = int(selection[0])
                    except Exception:
                        selected_idx = None

            if selected_idx is None:
                messagebox.showwarning("Action Required", "Select a record to delete.")
                return
            if selected_idx >= len(self.current_records):
                messagebox.showerror("Delete Error", "Invalid record selection.")
                return
            if not self.current_table_columns:
                messagebox.showerror("Delete Error", "Table schema is not available.")
                return
            
            pk_field = self.current_table_columns[0]
            pk_value = self.current_records[selected_idx][0]
            if pk_value is None:
                messagebox.showerror("Delete Error", "Cannot delete record with null primary key.")
                return

            is_qualifier_row = self.is_virtual_qualifier_table(self.current_table) or str(self.current_table).strip().lower() == "qualifiers"
            if is_qualifier_row:
                refs = self._get_qualifier_reference_counts(pk_value)
                if refs:
                    lines = [f"- {table_name}.{col_name}: {count}" for table_name, col_name, count in refs]
                    proceed_clear = messagebox.askyesno(
                        "Qualifier In Use",
                        "This qualifier is referenced by existing records.\n\n"
                        "References found:\n"
                        + "\n".join(lines)
                        + "\n\nClear these dependent references now?\n"
                        "(Qualifier will NOT be deleted yet. Press DELETE again after clearing.)"
                    )
                    if not proceed_clear:
                        messagebox.showinfo(
                            "Delete Canceled",
                            "No changes were made.\n\n"
                            "To delete this qualifier, clear dependent references first or update dependent records manually."
                        )
                        return
                    try:
                        self._clear_qualifier_references(pk_value)
                    except Exception as clear_exc:
                        messagebox.showerror("Delete Error", f"Unable to clear dependent references: {clear_exc}")
                        return
                    refs = self._get_qualifier_reference_counts(pk_value)
                    if refs:
                        lines = [f"- {table_name}.{col_name}: {count}" for table_name, col_name, count in refs]
                        messagebox.showwarning(
                            "Delete Blocked",
                            "Some dependent references still remain:\n"
                            + "\n".join(lines)
                            + "\n\nPlease update those records and retry deletion."
                        )
                        return
                    messagebox.showinfo(
                        "References Cleared",
                        "Dependent references were cleared.\n\n"
                        "Press DELETE again to remove the qualifier."
                    )
                    return
            
            if messagebox.askyesno("Confirm", "Delete selected record?"):
                deleted_rows = 0
                exists_after = 1
                last_lock_error = None
                for attempt in range(5):
                    conn = None
                    cursor = None
                    try:
                        conn, backend = self.get_record_maintenance_connection()
                        cursor = conn.cursor()
                        if self.is_virtual_qualifier_table(self.current_table):
                            cursor.execute("DELETE FROM qualifiers WHERE qualifier_id = ?", (pk_value,))
                            verify_table_name = "qualifiers"
                            verify_pk_field = "qualifier_id"
                        else:
                            table_ident = self.quote_ident(self.current_table, backend)
                            pk_ident = self.quote_ident(pk_field, backend)
                            token = self.sql_param_token(backend)
                            if self.is_owner_scoped_table(self.current_table):
                                cursor.execute(
                                    f"DELETE FROM {table_ident} WHERE {pk_ident}={token} AND COALESCE(owner_user_id, '')={token}",
                                    (pk_value, self.get_active_owner_user())
                                )
                            else:
                                cursor.execute(f"DELETE FROM {table_ident} WHERE {pk_ident}={token}", (pk_value,))
                            verify_table_name = self.current_table
                            verify_pk_field = pk_field

                        deleted_rows = int(cursor.rowcount or 0)
                        conn.commit()

                        # Verify the primary key is truly gone before announcing success.
                        verify_ident = self.quote_ident(verify_table_name, backend)
                        verify_pk_ident = self.quote_ident(verify_pk_field, backend)
                        verify_token = self.sql_param_token(backend)
                        cursor.execute(
                            f"SELECT COUNT(*) FROM {verify_ident} WHERE {verify_pk_ident}={verify_token}",
                            (pk_value,)
                        )
                        exists_after = int(self.fetch_scalar(cursor, 0) or 0)
                        break
                    except sqlite3.OperationalError as lock_exc:
                        msg = str(lock_exc).lower()
                        is_transient_lock = ("locked" in msg) or ("busy" in msg)
                        if conn is not None:
                            try:
                                conn.rollback()
                            except Exception:
                                pass
                        if (not is_transient_lock) or attempt >= 4:
                            raise
                        last_lock_error = lock_exc
                        time.sleep(0.15 * (attempt + 1))
                    except sqlite3.IntegrityError as integrity_exc:
                        if conn is not None:
                            try:
                                conn.rollback()
                            except Exception:
                                pass
                        msg = str(integrity_exc).strip() or "Foreign key constraint failed."
                        if is_qualifier_row:
                            refs = self._get_qualifier_reference_counts(pk_value)
                            if refs:
                                lines = [f"- {table_name}.{col_name}: {count}" for table_name, col_name, count in refs]
                                msg = (
                                    "This qualifier is still referenced by existing records:\n\n"
                                    + "\n".join(lines)
                                    + "\n\nUse DELETE again and choose to clear dependencies, or update those records first."
                                )
                        messagebox.showwarning("Delete Blocked", msg)
                        return
                    finally:
                        if cursor is not None:
                            try:
                                cursor.close()
                            except Exception:
                                pass
                        if conn is not None:
                            try:
                                conn.close()
                            except Exception:
                                pass

                if exists_after > 0 and last_lock_error is not None:
                    raise last_lock_error
                if deleted_rows <= 0:
                    messagebox.showwarning("Not Deleted", "No rows were deleted. Reloading table view.")
                elif exists_after > 0:
                    messagebox.showwarning(
                        "Delete Incomplete",
                        f"Delete executed but record id {pk_value} still exists. Refreshing table view."
                    )
                else:
                    messagebox.showinfo("Deleted", f"Record id {pk_value} deleted.")
                self.load_table_data(self.current_table)
                self.current_record_index = None
                self.clear_record_form()
                self.clear_record_summary()
                self.set_record_action_buttons(has_selection=False, adding_new=True)
                self.detail_text.delete('1.0', tk.END)
                self.detail_text.insert(tk.END, "Record deleted. Zone 1 cleared.")
        except Exception as e:
            messagebox.showerror("DB Error", f"Unable to delete record: {e}")

    def logout(self):
        backup_first = messagebox.askyesno("LOGOUT", "Backup?")
        if backup_first:
            messagebox.showinfo(
                "Backup Before Logout",
                "Put flash drive in USB port. Once detected, backup will start."
            )
            if not self.backup_app_to_flash_drive(confirm_before_backup=False):
                messagebox.showinfo("LOGOUT", "Logout canceled because backup was not completed.")
                return
        self._complete_logout()
        close_app = messagebox.askyesno(
            "Close Application",
            "Logout is complete. Close PA now so you can shut down the system from the desktop?",
        )
        if close_app:
            shutdown_now = messagebox.askyesno(
                "Shutdown System",
                "Power off the Pi now?\n\nYes = request immediate shutdown\nNo = just close PA",
            )
            if shutdown_now:
                if self.request_system_shutdown():
                    self.exit_application()
                    return
                messagebox.showwarning(
                    "Shutdown Not Started",
                    "Unable to start shutdown from PA.\n\nRun in terminal:\n  sudo shutdown -h now",
                )
            self.exit_application()


if __name__ == "__main__":
    app_lock = SingleInstanceLock()
    if not app_lock.acquire():
        temp_root = tk.Tk()
        temp_root.withdraw()
        messagebox.showwarning("Already Running", "Only one instance of AISS Master Control can run at a time.")
        temp_root.destroy()
        raise SystemExit(0)

    root = tk.Tk()
    app = JAIE_Master_System(root)
    try:
        root.mainloop()
    except KeyboardInterrupt:
        logging.info("Shutdown requested via keyboard interrupt.")
    finally:
        app_lock.release()
