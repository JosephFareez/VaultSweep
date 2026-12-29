"""VaultSweep v2.0.0 — Modern WebView2 desktop bridge powered by pywebview."""

from __future__ import annotations

import base64
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import webview

from . import __app_name__, __version__
from .core.compressor import CompressOptions, compress_videos, detect_best_hevc_encoder, detect_ffmpeg
from .core.deduper import ScanResult, delete_duplicates, scan_duplicates
from .core.disk_tools import get_drive_health, launch_elevated_defrag, list_drive_letters, run_readonly_chkdsk


def _resource_path(rel: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / rel


class VaultSweepAPI:
    def __init__(self) -> None:
        self._window: Optional[webview.Window] = None
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self._last_scan: Optional[ScanResult] = None
        self._state: Dict[str, Any] = {
            "running": False,
            "task": "",
            "status": "Ready",
            "progress": 0.0,
            "logs": [],
            "scan": None,
            "compress": None,
            "health": None,
        }

    def attach_window(self, window: webview.Window) -> None:
        self._window = window

    def _log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        with self._lock:
            self._state["logs"].append(f"[{ts}] {msg}")
            if len(self._state["logs"]) > 400:
                self._state["logs"] = self._state["logs"][-400:]

    def _set_progress(self, status: str, frac: float) -> None:
        with self._lock:
            self._state["status"] = status
            self._state["progress"] = round(max(0.0, min(100.0, frac * 100.0)), 1)

    def _start_bg(self, task_name: str, target) -> Dict[str, Any]:
        with self._lock:
            if self._worker and self._worker.is_alive():
                return {"ok": False, "error": "A task is already running."}
            self._cancel.clear()
            self._state["running"] = True
            self._state["task"] = task_name
            self._state["progress"] = 0.0

        def runner() -> None:
            try:
                target()
            except Exception as exc:
                self._log(f"ERROR: {exc}")
            finally:
                with self._lock:
                    self._state["running"] = False
                    self._state["task"] = ""

        self._worker = threading.Thread(target=runner, daemon=True)
        self._worker.start()
        return {"ok": True}

    # --- Exposed JS API methods ---

    def get_init(self) -> Dict[str, Any]:
        icon_file = _resource_path("assets/icon.png")
        icon_b64 = ""
        if icon_file.exists():
            icon_b64 = "data:image/png;base64," + base64.b64encode(icon_file.read_bytes()).decode("ascii")
        ff, fp = detect_ffmpeg()
        drives = list_drive_letters() or ["C"]
        return {
            "app": __app_name__,
            "version": __version__,
            "icon": icon_b64,
            "drives": drives,
            "default_drive": "E" if "E" in drives else drives[0],
            "ffmpeg_ok": bool(ff and fp),
        }

    def get_state(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "running": self._state["running"],
                "task": self._state["task"],
                "status": self._state["status"],
                "progress": self._state["progress"],
                "logs": list(self._state["logs"]),
                "scan": self._state["scan"],
                "compress": self._state["compress"],
                "health": self._state["health"],
            }

    def stop_task(self) -> Dict[str, Any]:
        self._cancel.set()
        self._log("Stop requested...")
        return {"ok": True}

    def browse_folder(self, current: str = "") -> str:
        if not self._window:
            return current
        start_dir = current if current and os.path.isdir(current) else "C:\\"
        res = self._window.create_file_dialog(webview.FOLDER_DIALOG, directory=start_dir)
        if res and len(res) > 0:
            return str(res[0])
        return current

    def start_scan(self, root_path: str, include_photos: bool, include_videos: bool) -> Dict[str, Any]:
        def work() -> None:
            self._log(f"Scanning {root_path} (photos={include_photos}, videos={include_videos})...")
            res = scan_duplicates(root_path, include_photos, include_videos, self._set_progress, self._cancel)
            self._last_scan = res
            samples: List[Dict[str, Any]] = []
            for g in res.groups[:12]:
                samples.append({
                    "mb": round(g.size / (1024**2), 1),
                    "copies": len(g.files),
                    "first": g.files[0],
                })
            with self._lock:
                self._state["scan"] = {
                    "root": res.root,
                    "total_scanned": res.total_scanned,
                    "groups": len(res.groups),
                    "removable": res.removable_count,
                    "removable_gb": round(res.removable_bytes / (1024**3), 2),
                    "zero_byte": len(res.zero_byte_files),
                    "errors": len(res.errors),
                    "samples": samples,
                }
            self._log(
                f"Scan done: {res.total_scanned} files | {len(res.groups)} groups | "
                f"{res.removable_count} duplicates ({res.removable_bytes / 1024**3:.2f} GB) | "
                f"{len(res.zero_byte_files)} empty 0-byte files"
            )

        return self._start_bg("scan", work)

    def start_delete(self, priority_folder: str, delete_zero: bool) -> Dict[str, Any]:
        if not self._last_scan:
            return {"ok": False, "error": "Run a scan first."}
        scan = self._last_scan

        def work() -> None:
            self._log(f"Permanently deleting duplicates (priority='{priority_folder or 'shortest path'}', zero_byte={delete_zero})...")
            res = delete_duplicates(scan, priority_folder, delete_zero, self._set_progress, self._cancel)
            self._last_scan = None
            with self._lock:
                self._state["scan"] = None
            self._log(
                f"PERMANENT DELETE DONE: {res.deleted_duplicates} duplicates + {res.deleted_zero_byte} empty files removed | "
                f"{res.bytes_freed / 1024**3:.2f} GB freed | {len(res.errors)} errors"
            )

        return self._start_bg("delete", work)

    def start_compress(
        self,
        root_path: str,
        min_mb: int,
        encoder: str,
        quality_level: int,
        downscale_1080p: bool,
    ) -> Dict[str, Any]:
        ff, fp = detect_ffmpeg()
        if not ff or not fp:
            return {"ok": False, "error": "FFmpeg / FFprobe not found in PATH."}

        opts = CompressOptions(
            root_path=root_path,
            min_mb=max(1, int(min_mb)),
            encoder=encoder,
            quality_level=int(quality_level),
            downscale_1080p=bool(downscale_1080p),
        )

        def work() -> None:
            enc = detect_best_hevc_encoder() if opts.encoder == "auto" else opts.encoder
            self._log(f"Starting GPU H.265 compression with {enc} (QP {opts.quality_level}) on {opts.root_path}...")

            def on_prog(status: str, frac: float, st) -> None:
                self._set_progress(status, frac)
                with self._lock:
                    self._state["compress"] = {
                        "total": st.total_candidates,
                        "processed": st.processed,
                        "replaced": st.replaced,
                        "skipped": st.skipped_small_gain,
                        "errors": st.errors,
                        "saved_gb": round(st.bytes_saved / (1024**3), 2),
                        "encoder": enc,
                    }

            st = compress_videos(opts, log_cb=self._log, progress_cb=on_prog, cancel_event=self._cancel)
            on_prog("Video compression complete", 1.0, st)
            self._log(
                f"COMPRESSION DONE: replaced={st.replaced}, skipped={st.skipped_small_gain}, "
                f"errors={st.errors}, saved={st.bytes_saved / 1024**3:.2f} GB"
            )

        return self._start_bg("compress", work)

    def check_health(self, drive_letter: str) -> Dict[str, Any]:
        def work() -> None:
            self._set_progress(f"Checking {drive_letter}:\\ health...", 0.35)
            info = get_drive_health(drive_letter)
            used_gb = round(max(0.0, info.total_gb - info.free_gb), 2)
            with self._lock:
                self._state["health"] = {
                    "letter": info.letter,
                    "label": info.label,
                    "filesystem": info.filesystem,
                    "health_status": info.health_status,
                    "total_gb": info.total_gb,
                    "used_gb": used_gb,
                    "free_gb": info.free_gb,
                    "model": info.model,
                    "media_type": info.media_type,
                    "bus_type": info.bus_type,
                }
            self._log(
                f"Drive {info.letter}:\\ — {info.filesystem} | Health: {info.health_status} | "
                f"Free: {info.free_gb:.2f} / {info.total_gb:.2f} GB | {info.model} ({info.bus_type})"
            )
            self._set_progress("Health check complete", 1.0)

        return self._start_bg("health", work)

    def run_chkdsk(self, drive_letter: str) -> Dict[str, Any]:
        def work() -> None:
            self._set_progress(f"Running read-only chkdsk {drive_letter}: ...", 0.25)
            self._log(f"Running read-only chkdsk {drive_letter}: ...")
            code = run_readonly_chkdsk(drive_letter, log_cb=self._log)
            self._log(f"chkdsk {drive_letter}: finished (exit code {code})")
            self._set_progress("chkdsk complete", 1.0)

        return self._start_bg("chkdsk", work)

    def launch_defrag(self, drive_letter: str) -> Dict[str, Any]:
        try:
            launch_elevated_defrag(drive_letter)
            self._log(f"Launched UAC-elevated defrag {drive_letter}: /U /V")
            return {"ok": True}
        except Exception as exc:
            self._log(f"Defrag launch failed: {exc}")
            return {"ok": False, "error": str(exc)}


def main() -> None:
    api = VaultSweepAPI()
    html_path = _resource_path("vaultsweep/web/index.html")
    icon_path = _resource_path("assets/icon.ico")
    window = webview.create_window(
        f"{__app_name__} v{__version__}",
        url=html_path.as_uri(),
        js_api=api,
        width=980,
        height=680,
        min_size=(820, 580),
        background_color="#0b1120",
    )
    api.attach_window(window)
    webview.start(icon=str(icon_path) if icon_path.exists() else None)


if __name__ == "__main__":
    main()
