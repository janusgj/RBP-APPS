import json
import importlib
import os
import tkinter as tk
from tkinter import messagebox

import pi_zero_assistant
pi_zero_assistant.COMPANY_NAME = "Pi CONSTRUCTION ASSISTANT"
from pi_zero_assistant import JAIE_Master_System, SingleInstanceLock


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
            "generated_build_config.json",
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

    def _construction_get_sqlite_db_path(self):
        return os.path.join(_db_dir, "construction_assistant.db")

    bases.append(JAIE_Master_System)
    return type("AssembledApp", tuple(bases), {
        "get_sqlite_db_path": _construction_get_sqlite_db_path,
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
