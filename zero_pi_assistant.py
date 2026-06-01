import tkinter as tk
from tkinter import messagebox

from pi_zero_assistant import JAIE_Master_System, SingleInstanceLock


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
    finally:
        app_lock.release()
