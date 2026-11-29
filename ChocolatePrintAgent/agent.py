"""Chocolate Print Agent Windows tray application."""
from contextlib import closing
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

from drive_queue import Queue, connect, session
from layout import make_pdf
from queue_core import ID, open_db


def render_preview(data):
    import pypdfium2 as pdfium

    with closing(pdfium.PdfDocument(data)) as pdf:
        with closing(pdf[0]) as page:
            with closing(page.render(scale=0.62)) as bitmap:
                return bitmap.to_pil().copy()


def application():
    import win32api
    import win32event
    import win32print
    import winerror
    import winreg
    import winsound
    import pystray
    from PIL import Image, ImageDraw, ImageTk

    instance = win32event.CreateMutex(None, False, "Local\\ChocolatePrintAgent-v03")
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        return
    root = Path(os.environ["LOCALAPPDATA"]) / "ChocolatePrintAgent"
    root.mkdir(exist_ok=True)
    token = root / "oauth.dpapi"
    settings = root / "settings.json"
    db_path = root / "jobs.sqlite3"
    log_path = root / "agent.log"
    logger = logging.getLogger("chocolate")
    logger.setLevel(logging.INFO)
    handler = RotatingFileHandler(log_path, maxBytes=512000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    logger.addHandler(handler)

    cfg = {"printer": "", "sumatra": "", "ip": "", "folder_id": "", "live": False}
    if settings.exists():
        cfg.update(json.loads(settings.read_text(encoding="utf-8")))
    for key in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
        guess = Path(os.environ.get(key, "C:/")) / "SumatraPDF" / "SumatraPDF.exe"
        if not cfg["sumatra"] and guess.is_file():
            cfg["sumatra"] = str(guess)
    cfg_lock = threading.Lock()
    stop, wake = threading.Event(), threading.Event()
    updates = queue.SimpleQueue()
    known = {}

    def save(**values):
        with cfg_lock:
            cfg.update(values)
            tmp = settings.with_suffix(".tmp")
            tmp.write_text(json.dumps(cfg), encoding="utf-8")
            tmp.replace(settings)
        wake.set()

    def printer_info(name):
        if not name:
            raise ValueError("Printer tanlanmagan")
        handle = win32print.OpenPrinter(name)
        try:
            return win32print.GetPrinter(handle, 2)
        finally:
            win32print.ClosePrinter(handle)

    def printer_ready(current):
        info = printer_info(current["printer"])
        blocked = 0x000008FF | 0x00040000 | 0x00100000 | 0x00400000 | 0x01000000
        if info["Status"] & blocked or info["Attributes"] & 0x400:
            raise ValueError("Windows printer xatosini xabar qildi")
        handle = win32print.OpenPrinter(current["printer"])
        try:
            mode = win32print.GetPrinter(handle, 9).get("pDevMode") or info.get("pDevMode")
        finally:
            win32print.ClosePrinter(handle)
        if mode is None or mode.PaperSize != 9 or mode.Orientation != 1 or mode.Color != 2:
            raise ValueError("Epson Preferences: A4, tik va rangli rejimni tanlang")
        return info

    def ready_to_submit(current):
        printer_ready(current)
        path = Path(current["sumatra"])
        if not path.is_absolute() or not path.is_file():
            raise ValueError("SumatraPDF.exe tanlanmagan")

    def submit(current, data, copies):
        ready_to_submit(current)
        with tempfile.TemporaryDirectory(prefix="print-", dir=root) as directory:
            file = Path(directory) / "Chocolate.pdf"
            file.write_bytes(data)
            subprocess.run(
                [current["sumatra"], "-print-to", current["printer"],
                 "-print-settings", f"{copies}x,noscale,color,paperkind=9,simplex,disable-auto-rotation,ignore-pdf-print-settings",
                 "-silent", str(file)],
                creationflags=subprocess.CREATE_NO_WINDOW, timeout=180, check=True)

    def report(name, status):
        if known.get(name) != status:
            known[name] = status
            logger.info("%s %s", name, status)
            updates.put(("jobs", None))

    def worker():
        client = None
        token_version = None
        with closing(open_db(db_path)) as db:
            while not stop.is_set():
                with cfg_lock:
                    current = cfg.copy()
                try:
                    info = printer_info(current["printer"])
                    updates.put(("printer", f'{info["pPrinterName"]} · {info["pPortName"]} · Windows status {info["Status"]}'))
                except Exception:
                    updates.put(("printer", "Tanlanmagan yoki Windows navbati ochilmadi"))
                if not current["folder_id"]:
                    updates.put(("drive", "Sozlamalarda Drive navbat papkasi ID sini kiriting"))
                elif not token.exists():
                    updates.put(("drive", "Google hisobiga ulaning"))
                else:
                    try:
                        live = current["live"]
                        if live:
                            try:
                                ready_to_submit(current)
                            except Exception:
                                live = False
                                updates.put(("printer", "Chop etishga tayyor emas. A4/tik/rangli va Sumatra’ni tekshiring."))
                        version = token.stat().st_mtime_ns
                        if client is None or version != token_version:
                            if client is not None:
                                client.close()
                                client = None
                            client = session(token)
                            token_version = version

                        def send(data, copies):
                            with cfg_lock:
                                if stop.is_set() or not cfg["live"] or cfg != current:
                                    raise RuntimeError("Agent to‘xtatilgan")
                            submit(current, data, copies)
                            updates.put(("ding", None))

                        Queue(client, current["folder_id"]).scan(db, live, send, report)
                        updates.put(("drive", "Ulandi"))
                    except Exception as exc:
                        status = type(exc).__name__
                        if client is not None:
                            client.close()
                            client = None
                        logger.warning("Drive: %s", status)
                        updates.put(("drive", f"Ulanish xatosi ({status}). Zarur bo‘lsa qayta kiring."))
                wake.wait(12)
                wake.clear()
        if client is not None:
            client.close()

    ui = tk.Tk()
    ui.title("Chocolate Print Agent")
    ui.geometry("780x550")
    ui.minsize(680, 490)
    style = ttk.Style(ui)
    style.theme_use("clam")
    style.configure("Title.TLabel", font=("Segoe UI", 20, "bold"))
    shell = ttk.Frame(ui, padding=22)
    shell.pack(expand=True, fill="both")
    ttk.Label(shell, text="Chocolate Print Agent", style="Title.TLabel").pack(anchor="w")
    drive_label = tk.StringVar(value="Tekshirilmoqda")
    printer_label = tk.StringVar(value="Tekshirilmoqda")
    summary = tk.StringVar()
    mode_label = tk.StringVar()
    for prefix, label in (("Google Drive", drive_label), ("Printer", printer_label),
                          ("Rejim", mode_label), ("Buyurtmalar", summary)):
        row = ttk.Frame(shell)
        row.pack(fill="x", pady=3)
        ttk.Label(row, text=prefix, width=17).pack(side="left")
        ttk.Label(row, textvariable=label, wraplength=535).pack(side="left")
    toolbar = ttk.Frame(shell)
    toolbar.pack(fill="x", pady=10)
    tools = ttk.Frame(shell)
    tools.pack(fill="x", pady=(0, 10))
    table = ttk.Treeview(shell, columns=("job", "status"), show="headings")
    table.heading("job", text="Buyruq")
    table.heading("status", text="Holat")
    table.column("job", width=390)
    table.column("status", width=200)
    table.pack(fill="both", expand=True)

    def preview(data, allow_test=False):
        picture = render_preview(data)
        win = tk.Toplevel(ui)
        win.title("A4 maket · 210 × 297 mm")
        photo = ImageTk.PhotoImage(picture, master=win)
        ttk.Label(win, image=photo).pack(padx=12, pady=12)
        win.photo = photo

        def output():
            path = filedialog.asksaveasfilename(parent=win, defaultextension=".pdf",
                                                filetypes=[("PDF", "*.pdf")])
            if path:
                Path(path).write_bytes(data)

        def test():
            if messagebox.askyesno("Tasdiqlash", "Epson printeriga bitta sinov varag‘i yuborilsinmi?", parent=win):
                button.state(["disabled"])
                current = cfg.copy()

                def perform():
                    try:
                        submit(current, data, 1)
                        updates.put(("message", "Windows sinov varag‘ini qabul qildi."))
                    except Exception as exc:
                        updates.put(("message", f"Sinov xatosi ({type(exc).__name__})."))
                threading.Thread(target=perform, daemon=True).start()

        ttk.Button(win, text="PDF saqlash", command=output).pack(pady=4)
        if allow_test:
            button = ttk.Button(win, text="1 ta sinov varag‘i", command=test)
            button.pack(pady=4)

    def make_preview(images=(), mode="contain", test=False, slot=1):
        from io import BytesIO
        data = BytesIO()
        make_pdf(data, images, mode, slot)
        preview(data.getvalue(), test)

    def template():
        selected = filedialog.askopenfilenames(filetypes=[("Rasmlar", "*.jpg *.jpeg *.png *.webp")])
        if not selected:
            return
        if len(selected) > 3:
            messagebox.showerror("Shablon", "1–3 ta rasm tanlang.")
            return
        slot = 1
        if len(selected) < 3:
            slot = simpledialog.askinteger("Varaqdagi joy", "Birinchi bo‘sh joy raqami (tepadan boshlab)",
                                           initialvalue=1, minvalue=1, maxvalue=4 - len(selected), parent=ui)
            if slot is None:
                return
        stretch = messagebox.askyesnocancel(
            "Joylashtirish", "Rasmni 175 × 90 mm gacha cho‘zish kerakmi? Yo‘q tanlansa nisbat saqlanadi.")
        if stretch is not None:
            try:
                make_preview(selected, "stretch" if stretch else "contain", slot=slot)
            except Exception:
                messagebox.showerror("Shablon", "Rasmni ochib bo‘lmadi.")

    def authenticate():
        if not messagebox.askokcancel("Google OAuth", "Yangilangan Desktop OAuth credentials JSON faylini tanlang."):
            return
        file = filedialog.askopenfilename(filetypes=[("Desktop OAuth JSON", "*.json")])
        if not file:
            return
        oauth_button.state(["disabled"])

        def authorize():
            try:
                connect(Path(file), token)
                wake.set()
            except Exception as exc:
                updates.put(("message", f"Google ulanish xatosi ({type(exc).__name__})."))
            finally:
                updates.put(("auth_done", None))
        threading.Thread(target=authorize, daemon=True).start()

    def autostart(enabled):
        command = subprocess.list2cmdline(
            [sys.executable, "--tray"] if getattr(sys, "frozen", False) else
            [str(Path(sys.executable).with_name("pythonw.exe")), str(Path(__file__).resolve()), "--tray"])
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                            0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, "ChocolatePrintAgent", 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, "ChocolatePrintAgent")
                except FileNotFoundError:
                    pass

    def preferences():
        win = tk.Toplevel(ui)
        win.title("Chop etish sozlamalari")
        names = [p[2] for p in win32print.EnumPrinters(win32print.PRINTER_ENUM_LOCAL |
                                                       win32print.PRINTER_ENUM_CONNECTIONS)]
        selected = tk.StringVar(value=cfg["printer"] or next((n for n in names if "L3250" in n), ""))
        renderer = tk.StringVar(value=cfg["sumatra"])
        ip = tk.StringVar(value=cfg["ip"])
        folder_id = tk.StringVar(value=cfg["folder_id"])
        auto = tk.BooleanVar(value=cfg.get("startup", True))
        box = ttk.Frame(win, padding=14)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text="Windows printeri").pack(anchor="w")
        ttk.Combobox(box, textvariable=selected, values=names, state="readonly", width=58).pack()
        ttk.Label(box, text="Printer IP (ko‘rsatish uchun)").pack(anchor="w")
        ttk.Entry(box, textvariable=ip, width=60).pack()
        ttk.Label(box, text="Google Drive navbat papkasi ID").pack(anchor="w")
        ttk.Entry(box, textvariable=folder_id, width=60).pack()
        ttk.Label(box, text="SumatraPDF.exe manzili").pack(anchor="w")
        ttk.Entry(box, textvariable=renderer, width=60).pack()
        def choose_renderer():
            value = filedialog.askopenfilename(parent=win, filetypes=[("Dastur", "*.exe")])
            if value:
                renderer.set(value)
        ttk.Button(box, text="SumatraPDF.exe tanlash", command=choose_renderer).pack(pady=3)
        def driver_preferences():
            if selected.get() in names:
                subprocess.Popen(["rundll32.exe", "printui.dll,PrintUIEntry", "/e", "/n", selected.get()])
        ttk.Button(box, text="Epson qog‘oz turi va sifatini tanlash", command=driver_preferences).pack(pady=3)
        ttk.Checkbutton(box, text="Windows hisobiga kirganda ishga tushirish", variable=auto).pack()
        def apply():
            folder = folder_id.get().strip()
            if not ID.fullmatch(folder):
                messagebox.showerror("Sozlamalar", "Google Drive papkasining ID sini kiriting.", parent=win)
                return
            try:
                autostart(auto.get())
                save(printer=selected.get(), sumatra=renderer.get(), ip=ip.get(), folder_id=folder, startup=auto.get(), live=False)
                win.destroy()
            except OSError:
                messagebox.showerror("Sozlamalar", "Windows avtomatik ishga tushirishni sozlab bo‘lmadi.", parent=win)
        ttk.Button(box, text="Saqlash", command=apply).pack(pady=4)

    def toggle():
        if cfg["live"]:
            save(live=False)
        elif messagebox.askyesno("Avtomatik chop etish", "Tasdiqlangan Drive buyruqlari avtomatik bajarilsinmi?"):
            try:
                ready_to_submit(cfg)
                save(live=True)
            except ValueError as exc:
                messagebox.showerror("Printer", str(exc))
            except Exception:
                messagebox.showerror("Printer", "Windows navbati yoki drayverini tekshiring.")

    def refresh():
        with closing(open_db(db_path)) as db:
            rows = db.execute("SELECT job_id,status FROM jobs ORDER BY rowid DESC LIMIT 100").fetchall()
            count = db.execute("""SELECT COALESCE(SUM(copies),0) FROM jobs
                WHERE status='WINDOWS_QABUL_QILDI' AND day=date('now','localtime')""").fetchone()[0]
        entries = {f"PRINT-{job_id}.json": status for job_id, status in rows}
        entries.update(known.copy())
        table.delete(*table.get_children())
        for name, status in entries.items():
            table.insert("", "end", values=(name, status))
        pending = sum(status == "NAVBATDA" for status in entries.values())
        errors = sum(status.startswith("XATO") or status == "TEKSHIRISH_KERAK" for status in entries.values())
        summary.set(f"Navbatda {pending} · Bugun Windowsga yuborilgan {count} varaq · Xato/tekshiruv {errors}")

    oauth_button = ttk.Button(toolbar, text="Google hisobiga ulanish", command=authenticate)
    oauth_button.pack(side="left", padx=(0, 5))
    for parent, label, action in (
        (toolbar, "Printer va sozlamalar", preferences),
        (toolbar, "Sinov sahifasi", lambda: make_preview(test=True)),
        (tools, "Avtomatik chop etish", toggle),
        (tools, "Vaqtincha to‘xtatish", lambda: save(live=False)),
        (tools, "Yangi shablon", template),
        (tools, "Tarix / jurnal", lambda: os.startfile(log_path)),
    ):
        ttk.Button(parent, text=label, command=action).pack(side="left", padx=(0, 5))

    tray_image = Image.new("RGB", (64, 64), "#94293a")
    ImageDraw.Draw(tray_image).rectangle((13, 16, 50, 47), outline="white", width=5)
    def close():
        stop.set()
        wake.set()
        tray.stop()
        ui.destroy()
    tray = pystray.Icon("ChocolatePrintAgent", tray_image, "Chocolate Print Agent",
        menu=pystray.Menu(
            pystray.MenuItem("Oynani ochish", lambda: updates.put(("show", None)), default=True),
            pystray.MenuItem("Chop etishni to‘xtatish", lambda: updates.put(("pause", None))),
            pystray.MenuItem("Chiqish", lambda: updates.put(("close", None)))))
    tray.run_detached()
    ui.protocol("WM_DELETE_WINDOW", ui.withdraw)

    def pump():
        dirty = False
        while not updates.empty():
            key, value = updates.get()
            if key == "close":
                close()
                return
            if key == "show":
                ui.deiconify()
            if key == "pause":
                save(live=False)
            if key == "drive":
                drive_label.set(value)
            if key == "printer":
                printer_label.set(f"{value} · IP {cfg['ip']}")
            if key == "jobs":
                dirty = True
            if key == "ding":
                try:
                    winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)
                except RuntimeError:
                    winsound.MessageBeep()
            if key == "message":
                messagebox.showinfo("Chocolate Print Agent", value)
            if key == "auth_done":
                oauth_button.state(["!disabled"])
        if dirty:
            refresh()
        mode_label.set("Avtomatik chop etish yoqilgan" if cfg["live"] else "Chop etish pauzada · quruq sinov ishlaydi")
        ui.after(350, pump)

    try:
        autostart(cfg.get("startup", True))
    except OSError:
        logger.warning("Windows autostart unavailable")
    refresh()
    if "--tray" in sys.argv:
        ui.withdraw()
    threading.Thread(target=worker, daemon=True).start()
    pump()
    ui.mainloop()
    win32api.CloseHandle(instance)


if __name__ == "__main__":
    application()
