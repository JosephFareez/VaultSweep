"""VaultSweep — Modern dark-themed Windows GUI with English & Russian localization."""

from __future__ import annotations

import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Dict, Optional

from . import __app_name__, __version__
from .core.compressor import CompressOptions, compress_videos, detect_best_hevc_encoder, detect_ffmpeg
from .core.deduper import ScanResult, delete_duplicates, scan_duplicates
from .core.disk_tools import get_drive_health, launch_elevated_defrag, list_drive_letters, run_readonly_chkdsk

STRINGS: Dict[str, Dict[str, str]] = {
    "en": {
        "subtitle": "Duplicate Media Cleaner · GPU H.265 Video Shrinker · Disk Health & Defrag",
        "tab_dedupe": "Duplicate Cleaner",
        "tab_compress": "Video Compressor",
        "tab_disk": "Disk Health & Defrag",
        "tab_log": "Activity Log",
        "target_folder": "Target Drive / Folder:",
        "browse": "Browse...",
        "include_photos": "Photos (.jpg, .png, .heic, ...)",
        "include_videos": "Videos (.mp4, .mov, .mpg, ...)",
        "priority_folder": "Keep Priority Folder (optional top-level name):",
        "delete_zero": "Also permanently delete empty (0-byte) files",
        "scan_btn": "Scan for Exact Duplicates (SHA-256)",
        "delete_btn": "Permanently Delete Duplicates (No Trash)",
        "stop_btn": "Stop",
        "min_mb": "Minimum Video Size (MB):",
        "encoder": "H.265 Encoder:",
        "quality": "Quality Preset:",
        "q_high": "High Quality (QP 26 · ~50–65% smaller)",
        "q_bal": "Balanced (QP 29 · ~65–75% smaller)",
        "q_comp": "Compact (QP 32 · ~70–80% smaller)",
        "downscale": "Downscale 4K videos to 1080p",
        "start_compress": "Start GPU Video Compression (0 B on C:\\)",
        "drive_letter": "Drive Letter:",
        "check_health": "Check Drive Health",
        "run_chkdsk": "Run Read-Only CHKDSK",
        "run_defrag": "Launch Admin Defrag (UAC)",
        "ready": "Ready",
        "confirm_del_title": "Confirm Permanent Deletion",
        "confirm_del_body": "Permanently delete {dupes} exact duplicate files ({gb:.2f} GB) directly from disk (NO Recycle Bin)?\n\nEmpty 0-byte files to delete: {zero}",
        "no_scan": "Run a duplicate scan first.",
        "confirm_comp_title": "Confirm Video Compression",
        "confirm_comp_body": "Re-encode videos >= {mb} MB in:\n{root}\n\nTemp files are written ONLY on the target drive (0 bytes on C:\\). Each file is verified with ffprobe and replaced only if >= 15% smaller.",
    },
    "ru": {
        "subtitle": "Очистка дубликатов фото/видео · GPU H.265 сжатие · Здоровье диска и дефрагментация",
        "tab_dedupe": "Удаление дубликатов",
        "tab_compress": "Сжатие видео",
        "tab_disk": "Диск и дефрагментация",
        "tab_log": "Журнал",
        "target_folder": "Диск / Папка:",
        "browse": "Обзор...",
        "include_photos": "Фото (.jpg, .png, .heic, ...)",
        "include_videos": "Видео (.mp4, .mov, .mpg, ...)",
        "priority_folder": "Приоритетная папка для сохранения (необязательно):",
        "delete_zero": "Также удалить пустые файлы (0 байт)",
        "scan_btn": "Найти точные дубликаты (SHA-256)",
        "delete_btn": "Удалить дубликаты навсегда (без Корзины)",
        "stop_btn": "Стоп",
        "min_mb": "Мин. размер видео (МБ):",
        "encoder": "Кодировщик H.265:",
        "quality": "Качество:",
        "q_high": "Высокое (QP 26 · сжатие ~50–65%)",
        "q_bal": "Сбалансированное (QP 29 · ~65–75%)",
        "q_comp": "Компактное (QP 32 · ~70–80%)",
        "downscale": "Уменьшить 4K видео до 1080p",
        "start_compress": "Запустить сжатие видео (0 байт на C:\\)",
        "drive_letter": "Буква диска:",
        "check_health": "Проверить здоровье диска",
        "run_chkdsk": "Запустить CHKDSK (только чтение)",
        "run_defrag": "Запустить дефрагментацию (Админ)",
        "ready": "Готово",
        "confirm_del_title": "Подтверждение удаления навсегда",
        "confirm_del_body": "Удалить навсегда {dupes} точных дубликатов ({gb:.2f} ГБ) напрямую с диска (БЕЗ Корзины)?\n\nПустых файлов (0 байт) к удалению: {zero}",
        "no_scan": "Сначала выполните сканирование дубликатов.",
        "confirm_comp_title": "Подтверждение сжатия видео",
        "confirm_comp_body": "Перекодировать видео >= {mb} МБ в:\n{root}\n\nВременные файлы пишутся ТОЛЬКО на целевой диск (0 байт на C:\\). Каждый файл проверяется через ffprobe и заменяется только при экономии >= 15%.",
    },
}


class VaultSweepApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.lang = "en"
        self.title(f"{__app_name__} v{__version__}")
        self.geometry("880x620")
        self.minsize(760, 540)
        self.configure(bg="#0f172a")

        self.cancel_event = threading.Event()
        self.worker_thread: Optional[threading.Thread] = None
        self.last_scan: Optional[ScanResult] = None

        self._setup_style()
        self._build_ui()
        self._apply_lang()

    def _setup_style(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        bg = "#0f172a"
        card = "#1e293b"
        fg = "#f1f5f9"
        muted = "#94a3b8"
        accent = "#38bdf8"

        style.configure(".", background=bg, foreground=fg, font=("Segoe UI", 10))
        style.configure("TFrame", background=bg)
        style.configure("Card.TFrame", background=card)
        style.configure("TLabel", background=bg, foreground=fg)
        style.configure("Card.TLabel", background=card, foreground=fg)
        style.configure("Muted.TLabel", background=bg, foreground=muted, font=("Segoe UI", 9))
        style.configure("Title.TLabel", background=bg, foreground=fg, font=("Segoe UI", 16, "bold"))
        style.configure("TCheckbutton", background=card, foreground=fg)
        style.configure("TEntry", fieldbackground="#0f172a", foreground=fg, insertcolor=fg)
        style.configure("TCombobox", fieldbackground="#0f172a", foreground=fg)
        style.configure("TNotebook", background=bg, borderwidth=0)
        style.configure("TNotebook.Tab", background=card, foreground=muted, padding=(14, 8), font=("Segoe UI", 10, "bold"))
        style.map("TNotebook.Tab", background=[("selected", "#334155")], foreground=[("selected", accent)])
        style.configure("Accent.TButton", background="#0284c7", foreground="#ffffff", padding=(12, 7), font=("Segoe UI", 10, "bold"))
        style.map("Accent.TButton", background=[("active", "#0369a1")])
        style.configure("Danger.TButton", background="#dc2626", foreground="#ffffff", padding=(12, 7), font=("Segoe UI", 10, "bold"))
        style.map("Danger.TButton", background=[("active", "#b91c1c")])
        style.configure("TButton", background="#334155", foreground=fg, padding=(10, 6))
        style.map("TButton", background=[("active", "#475569")])
        style.configure("Horizontal.TProgressbar", troughcolor="#1e293b", background=accent, thickness=12)

    def _build_ui(self) -> None:
        # Header
        hdr = ttk.Frame(self, padding=(16, 12, 16, 6))
        hdr.pack(fill="x")
        left = ttk.Frame(hdr)
        left.pack(side="left", fill="x", expand=True)
        ttk.Label(left, text=f"{__app_name__} v{__version__}", style="Title.TLabel").pack(anchor="w")
        self.lbl_subtitle = ttk.Label(left, text="", style="Muted.TLabel")
        self.lbl_subtitle.pack(anchor="w")

        self.btn_lang = ttk.Button(hdr, text="RU / EN", command=self._toggle_lang, width=10)
        self.btn_lang.pack(side="right", anchor="ne")

        # Notebook
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=16, pady=(4, 8))

        self.tab_dedupe = ttk.Frame(self.nb, padding=12)
        self.tab_compress = ttk.Frame(self.nb, padding=12)
        self.tab_disk = ttk.Frame(self.nb, padding=12)
        self.tab_log = ttk.Frame(self.nb, padding=12)

        self.nb.add(self.tab_dedupe, text="Duplicate Cleaner")
        self.nb.add(self.tab_compress, text="Video Compressor")
        self.nb.add(self.tab_disk, text="Disk Health & Defrag")
        self.nb.add(self.tab_log, text="Activity Log")

        self._build_dedupe_tab()
        self._build_compress_tab()
        self._build_disk_tab()
        self._build_log_tab()

        # Footer progress + status
        foot = ttk.Frame(self, padding=(16, 4, 16, 12))
        foot.pack(fill="x")
        self.progress = ttk.Progressbar(foot, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(0, 4))
        self.lbl_status = ttk.Label(foot, text="Ready", style="Muted.TLabel")
        self.lbl_status.pack(side="left")
        self.btn_stop = ttk.Button(foot, text="Stop", command=self._request_stop, width=10)
        self.btn_stop.pack(side="right")

    def _build_dedupe_tab(self) -> None:
        card = ttk.Frame(self.tab_dedupe, style="Card.TFrame", padding=14)
        card.pack(fill="x")

        self.lbl_d_target = ttk.Label(card, style="Card.TLabel")
        self.lbl_d_target.grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.var_dedupe_path = tk.StringVar(value="E:\\")
        ttk.Entry(card, textvariable=self.var_dedupe_path, width=52).grid(row=0, column=1, sticky="ew", padx=8, pady=(0, 6))
        self.btn_d_browse = ttk.Button(card, command=lambda: self._pick_dir(self.var_dedupe_path))
        self.btn_d_browse.grid(row=0, column=2, pady=(0, 6))

        self.var_photos = tk.BooleanVar(value=True)
        self.var_videos = tk.BooleanVar(value=True)
        self.chk_photos = ttk.Checkbutton(card, variable=self.var_photos)
        self.chk_photos.grid(row=1, column=0, columnspan=2, sticky="w", pady=2)
        self.chk_videos = ttk.Checkbutton(card, variable=self.var_videos)
        self.chk_videos.grid(row=2, column=0, columnspan=2, sticky="w", pady=2)

        self.lbl_prio = ttk.Label(card, style="Card.TLabel")
        self.lbl_prio.grid(row=3, column=0, sticky="w", pady=(8, 4))
        self.var_prio = tk.StringVar(value="")
        ttk.Entry(card, textvariable=self.var_prio, width=32).grid(row=3, column=1, sticky="ew", padx=8, pady=(8, 4))

        self.var_zero = tk.BooleanVar(value=False)
        self.chk_zero = ttk.Checkbutton(card, variable=self.var_zero)
        self.chk_zero.grid(row=4, column=0, columnspan=3, sticky="w", pady=(4, 0))
        card.columnconfigure(1, weight=1)

        btns = ttk.Frame(self.tab_dedupe, padding=(0, 12, 0, 8))
        btns.pack(fill="x")
        self.btn_scan = ttk.Button(btns, style="Accent.TButton", command=self._start_scan)
        self.btn_scan.pack(side="left", padx=(0, 10))
        self.btn_delete = ttk.Button(btns, style="Danger.TButton", command=self._start_delete)
        self.btn_delete.pack(side="left")

        self.txt_dedupe = tk.Text(
            self.tab_dedupe, height=12, bg="#020617", fg="#e2e8f0",
            insertbackground="#38bdf8", relief="flat", font=("Consolas", 9), padx=10, pady=8
        )
        self.txt_dedupe.pack(fill="both", expand=True)

    def _build_compress_tab(self) -> None:
        card = ttk.Frame(self.tab_compress, style="Card.TFrame", padding=14)
        card.pack(fill="x")

        self.lbl_c_target = ttk.Label(card, style="Card.TLabel")
        self.lbl_c_target.grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.var_comp_path = tk.StringVar(value="E:\\")
        ttk.Entry(card, textvariable=self.var_comp_path, width=50).grid(row=0, column=1, sticky="ew", padx=8, pady=(0, 6))
        self.btn_c_browse = ttk.Button(card, command=lambda: self._pick_dir(self.var_comp_path))
        self.btn_c_browse.grid(row=0, column=2, pady=(0, 6))

        self.lbl_min_mb = ttk.Label(card, style="Card.TLabel")
        self.lbl_min_mb.grid(row=1, column=0, sticky="w", pady=4)
        self.var_min_mb = tk.IntVar(value=100)
        ttk.Entry(card, textvariable=self.var_min_mb, width=12).grid(row=1, column=1, sticky="w", padx=8, pady=4)

        self.lbl_enc = ttk.Label(card, style="Card.TLabel")
        self.lbl_enc.grid(row=2, column=0, sticky="w", pady=4)
        self.var_enc = tk.StringVar(value="auto")
        ttk.Combobox(
            card, textvariable=self.var_enc, state="readonly",
            values=["auto", "hevc_amf", "hevc_nvenc", "hevc_qsv", "libx265"], width=18
        ).grid(row=2, column=1, sticky="w", padx=8, pady=4)

        self.lbl_qual = ttk.Label(card, style="Card.TLabel")
        self.lbl_qual.grid(row=3, column=0, sticky="w", pady=4)
        self.var_qual = tk.StringVar(value="26")
        self.cmb_qual = ttk.Combobox(card, textvariable=self.var_qual, state="readonly", width=40)
        self.cmb_qual.grid(row=3, column=1, columnspan=2, sticky="ew", padx=8, pady=4)

        self.var_downscale = tk.BooleanVar(value=False)
        self.chk_downscale = ttk.Checkbutton(card, variable=self.var_downscale)
        self.chk_downscale.grid(row=4, column=0, columnspan=3, sticky="w", pady=(6, 0))
        card.columnconfigure(1, weight=1)

        btns = ttk.Frame(self.tab_compress, padding=(0, 12, 0, 8))
        btns.pack(fill="x")
        self.btn_compress = ttk.Button(btns, style="Accent.TButton", command=self._start_compress)
        self.btn_compress.pack(side="left")

        self.txt_compress = tk.Text(
            self.tab_compress, height=11, bg="#020617", fg="#e2e8f0",
            insertbackground="#38bdf8", relief="flat", font=("Consolas", 9), padx=10, pady=8
        )
        self.txt_compress.pack(fill="both", expand=True)

    def _build_disk_tab(self) -> None:
        card = ttk.Frame(self.tab_disk, style="Card.TFrame", padding=14)
        card.pack(fill="x")

        self.lbl_drive = ttk.Label(card, style="Card.TLabel")
        self.lbl_drive.grid(row=0, column=0, sticky="w")
        drives = list_drive_letters() or ["C", "E"]
        default_drv = "E" if "E" in drives else drives[0]
        self.var_drive = tk.StringVar(value=default_drv)
        ttk.Combobox(card, textvariable=self.var_drive, values=drives, state="readonly", width=8).grid(row=0, column=1, sticky="w", padx=8)

        self.btn_health = ttk.Button(card, style="Accent.TButton", command=self._start_health)
        self.btn_health.grid(row=0, column=2, padx=6)
        self.btn_chkdsk = ttk.Button(card, command=self._start_chkdsk)
        self.btn_chkdsk.grid(row=0, column=3, padx=6)
        self.btn_defrag = ttk.Button(card, command=self._start_defrag)
        self.btn_defrag.grid(row=0, column=4, padx=6)

        self.txt_disk = tk.Text(
            self.tab_disk, height=16, bg="#020617", fg="#e2e8f0",
            insertbackground="#38bdf8", relief="flat", font=("Consolas", 9), padx=10, pady=8
        )
        self.txt_disk.pack(fill="both", expand=True, pady=(12, 0))

    def _build_log_tab(self) -> None:
        self.txt_log = tk.Text(
            self.tab_log, bg="#020617", fg="#cbd5e1",
            insertbackground="#38bdf8", relief="flat", font=("Consolas", 9), padx=10, pady=8
        )
        self.txt_log.pack(fill="both", expand=True)

    def _t(self, key: str) -> str:
        return STRINGS[self.lang][key]

    def _toggle_lang(self) -> None:
        self.lang = "ru" if self.lang == "en" else "en"
        self._apply_lang()

    def _apply_lang(self) -> None:
        self.lbl_subtitle.configure(text=self._t("subtitle"))
        self.nb.tab(self.tab_dedupe, text=self._t("tab_dedupe"))
        self.nb.tab(self.tab_compress, text=self._t("tab_compress"))
        self.nb.tab(self.tab_disk, text=self._t("tab_disk"))
        self.nb.tab(self.tab_log, text=self._t("tab_log"))
        self.lbl_d_target.configure(text=self._t("target_folder"))
        self.btn_d_browse.configure(text=self._t("browse"))
        self.chk_photos.configure(text=self._t("include_photos"))
        self.chk_videos.configure(text=self._t("include_videos"))
        self.lbl_prio.configure(text=self._t("priority_folder"))
        self.chk_zero.configure(text=self._t("delete_zero"))
        self.btn_scan.configure(text=self._t("scan_btn"))
        self.btn_delete.configure(text=self._t("delete_btn"))
        self.btn_stop.configure(text=self._t("stop_btn"))
        self.lbl_c_target.configure(text=self._t("target_folder"))
        self.btn_c_browse.configure(text=self._t("browse"))
        self.lbl_min_mb.configure(text=self._t("min_mb"))
        self.lbl_enc.configure(text=self._t("encoder"))
        self.lbl_qual.configure(text=self._t("quality"))
        q_vals = [self._t("q_high"), self._t("q_bal"), self._t("q_comp")]
        self.cmb_qual.configure(values=q_vals)
        if self.var_qual.get() not in q_vals:
            self.var_qual.set(q_vals[0])
        self.chk_downscale.configure(text=self._t("downscale"))
        self.btn_compress.configure(text=self._t("start_compress"))
        self.lbl_drive.configure(text=self._t("drive_letter"))
        self.btn_health.configure(text=self._t("check_health"))
        self.btn_chkdsk.configure(text=self._t("run_chkdsk"))
        self.btn_defrag.configure(text=self._t("run_defrag"))
        self.lbl_status.configure(text=self._t("ready"))

    def _pick_dir(self, var: tk.StringVar) -> None:
        chosen = filedialog.askdirectory(initialdir=var.get() or "C:\\")
        if chosen:
            var.set(chosen)

    def _log(self, msg: str, box: Optional[tk.Text] = None) -> None:
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {msg}\n"

        def _append() -> None:
            self.txt_log.insert("end", line)
            self.txt_log.see("end")
            if box is not None:
                box.insert("end", line)
                box.see("end")

        self.after(0, _append)

    def _set_progress(self, status: str, frac: float) -> None:
        self.after(0, lambda: (self.lbl_status.configure(text=status), self.progress.configure(value=max(0, min(100, frac * 100)))))

    def _request_stop(self) -> None:
        self.cancel_event.set()
        self._log("Stop requested...")

    def _run_bg(self, fn) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            messagebox.showinfo(__app_name__, "A task is already running. Click Stop or wait for it to finish.")
            return
        self.cancel_event.clear()
        self.worker_thread = threading.Thread(target=fn, daemon=True)
        self.worker_thread.start()

    def _start_scan(self) -> None:
        root = self.var_dedupe_path.get().strip()
        inc_p = self.var_photos.get()
        inc_v = self.var_videos.get()
        self.txt_dedupe.delete("1.0", "end")

        def work() -> None:
            self._log(f"Scanning {root} (photos={inc_p}, videos={inc_v})...", self.txt_dedupe)
            res = scan_duplicates(root, inc_p, inc_v, self._set_progress, self.cancel_event)
            self.last_scan = res
            self._log(
                f"Done: scanned {res.total_scanned} files | "
                f"{len(res.groups)} duplicate groups | "
                f"{res.removable_count} removable ({res.removable_bytes / 1024**3:.2f} GB) | "
                f"{len(res.zero_byte_files)} empty 0-byte files | {len(res.errors)} errors",
                self.txt_dedupe,
            )
            for g in res.groups[:10]:
                self._log(f"  Group ({g.size / 1024**2:.1f} MB, {len(g.files)} copies): {g.files[0]}", self.txt_dedupe)

        self._run_bg(work)

    def _start_delete(self) -> None:
        if not self.last_scan:
            messagebox.showwarning(__app_name__, self._t("no_scan"))
            return
        scan = self.last_scan
        del_zero = self.var_zero.get()
        msg = self._t("confirm_del_body").format(
            dupes=scan.removable_count,
            gb=scan.removable_bytes / 1024**3,
            zero=len(scan.zero_byte_files) if del_zero else 0,
        )
        if not messagebox.askyesno(self._t("confirm_del_title"), msg):
            return

        prio = self.var_prio.get().strip()

        def work() -> None:
            res = delete_duplicates(scan, prio, del_zero, self._set_progress, self.cancel_event)
            self._log(
                f"PERMANENT DELETE COMPLETE: {res.deleted_duplicates} duplicates removed, "
                f"{res.deleted_zero_byte} empty files removed, "
                f"{res.bytes_freed / 1024**3:.2f} GB freed, {len(res.errors)} errors.",
                self.txt_dedupe,
            )
            self.last_scan = None

        self._run_bg(work)

    def _start_compress(self) -> None:
        ff, fp = detect_ffmpeg()
        if not ff or not fp:
            messagebox.showerror(__app_name__, "FFmpeg / FFprobe not found in PATH. Install FFmpeg first.")
            return
        root = self.var_comp_path.get().strip()
        min_mb = max(1, int(self.var_min_mb.get()))
        if not messagebox.askyesno(
            self._t("confirm_comp_title"),
            self._t("confirm_comp_body").format(mb=min_mb, root=root),
        ):
            return

        q_text = self.var_qual.get()
        qp = 26 if "26" in q_text else (29 if "29" in q_text else 32)
        opts = CompressOptions(
            root_path=root,
            min_mb=min_mb,
            encoder=self.var_enc.get(),
            quality_level=qp,
            downscale_1080p=self.var_downscale.get(),
        )
        self.txt_compress.delete("1.0", "end")

        def work() -> None:
            best = detect_best_hevc_encoder() if opts.encoder == "auto" else opts.encoder
            self._log(f"Selected encoder: {best}", self.txt_compress)
            st = compress_videos(
                opts,
                log_cb=lambda m: self._log(m, self.txt_compress),
                progress_cb=lambda s, f, _: self._set_progress(s, f),
                cancel_event=self.cancel_event,
            )
            self._log(
                f"FINISHED: replaced={st.replaced}, skipped={st.skipped_small_gain}, "
                f"errors={st.errors}, saved={st.bytes_saved / 1024**3:.2f} GB",
                self.txt_compress,
            )

        self._run_bg(work)

    def _start_health(self) -> None:
        drv = self.var_drive.get()
        self.txt_disk.delete("1.0", "end")

        def work() -> None:
            self._set_progress(f"Inspecting {drv}:\\ ...", 0.3)
            info = get_drive_health(drv)
            self._log(f"=== Drive {info.letter}:\\ ({info.label or 'No Label'}) ===", self.txt_disk)
            self._log(f"Filesystem:    {info.filesystem}", self.txt_disk)
            self._log(f"HealthStatus:  {info.health_status}", self.txt_disk)
            self._log(f"Capacity:      {info.total_gb:.2f} GB (Free: {info.free_gb:.2f} GB)", self.txt_disk)
            self._log(f"Disk Model:    {info.model}", self.txt_disk)
            self._log(f"Media / Bus:   {info.media_type} / {info.bus_type}", self.txt_disk)
            if info.health_status.lower() != "healthy":
                self._log("WARNING: Drive health is not Healthy — back up important data before heavy writes!", self.txt_disk)
            self._set_progress("Health check complete", 1.0)

        self._run_bg(work)

    def _start_chkdsk(self) -> None:
        drv = self.var_drive.get()

        def work() -> None:
            self._set_progress(f"Running read-only chkdsk {drv}: ...", 0.2)
            code = run_readonly_chkdsk(drv, log_cb=lambda m: self._log(m, self.txt_disk))
            self._log(f"chkdsk exited with code {code}", self.txt_disk)
            self._set_progress("chkdsk complete", 1.0)

        self._run_bg(work)

    def _start_defrag(self) -> None:
        drv = self.var_drive.get()
        try:
            launch_elevated_defrag(drv)
            self._log(f"Launched UAC-elevated defrag {drv}: /U /V", self.txt_disk)
        except Exception as e:
            self._log(f"Failed to launch defrag: {e}", self.txt_disk)


def main() -> None:
    app = VaultSweepApp()
    app.mainloop()


if __name__ == "__main__":
    main()
