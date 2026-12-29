"""Hardware-accelerated FFmpeg H.265 video compressor with zero C:\\ temp usage."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from .deduper import SKIP_TOP_DIRS, VIDEO_EXTS


@dataclass
class CompressOptions:
    root_path: str
    min_mb: int = 100
    encoder: str = "auto"  # auto | hevc_amf | hevc_nvenc | hevc_qsv | libx265
    quality_level: int = 26  # 26 = High, 29 = Balanced, 32 = Compact
    downscale_1080p: bool = False
    min_savings_ratio: float = 0.15


@dataclass
class CompressStats:
    total_candidates: int = 0
    processed: int = 0
    replaced: int = 0
    skipped_small_gain: int = 0
    errors: int = 0
    bytes_before: int = 0
    bytes_after: int = 0
    bytes_saved: int = 0


def _no_window_kwargs() -> dict:
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        return {"startupinfo": si, "creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def detect_ffmpeg() -> Tuple[Optional[str], Optional[str]]:
    return shutil.which("ffmpeg"), shutil.which("ffprobe")


def detect_best_hevc_encoder() -> str:
    """Probe available hardware HEVC encoders in priority order, falling back to libx265."""
    ffmpeg, _ = detect_ffmpeg()
    if not ffmpeg:
        return "none"
    for enc in ("hevc_nvenc", "hevc_amf", "hevc_qsv"):
        cmd = [
            ffmpeg, "-hide_banner", "-v", "error",
            "-f", "lavfi", "-i", "testsrc=duration=0.2:size=640x360:rate=30",
            "-c:v", enc, "-f", "null", "-",
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, timeout=8, **_no_window_kwargs())
            if res.returncode == 0:
                return enc
        except Exception:
            continue
    return "libx265"


def probe_video(path: Path) -> Optional[dict]:
    _, ffprobe = detect_ffmpeg()
    if not ffprobe:
        return None
    cmd = [
        ffprobe, "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=codec_name,width,height",
        "-show_entries", "format=duration,size",
        "-of", "json",
        str(path),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=30, **_no_window_kwargs())
        if res.returncode != 0:
            return None
        info = json.loads(res.stdout)
        streams = info.get("streams") or []
        fmt = info.get("format") or {}
        if not streams:
            return None
        return {
            "codec": streams[0].get("codec_name", ""),
            "width": int(streams[0].get("width") or 0),
            "height": int(streams[0].get("height") or 0),
            "duration": float(fmt.get("duration") or 0.0),
        }
    except Exception:
        return None


def _build_ffmpeg_cmd(
    ffmpeg: str,
    src: Path,
    tmp_dst: Path,
    encoder: str,
    qp: int,
    downscale_1080p: bool,
    copy_audio: bool,
) -> List[str]:
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-v", "error",
        "-i", str(src),
        "-map", "0:v:0",
        "-map", "0:a?",
        "-map_metadata", "0",
    ]
    if downscale_1080p:
        cmd += ["-vf", "scale='min(1920,iw)':-2"]

    if encoder == "hevc_amf":
        cmd += ["-c:v", "hevc_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", str(qp), "-qp_p", str(qp)]
    elif encoder == "hevc_nvenc":
        cmd += ["-c:v", "hevc_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", str(qp), "-b:v", "0"]
    elif encoder == "hevc_qsv":
        cmd += ["-c:v", "hevc_qsv", "-global_quality", str(qp)]
    else:
        cmd += ["-c:v", "libx265", "-crf", str(qp), "-preset", "medium"]

    cmd += ["-tag:v", "hvc1", "-movflags", "+faststart"]
    if copy_audio:
        cmd += ["-c:a", "copy"]
    else:
        cmd += ["-c:a", "aac", "-b:a", "192k"]
    cmd.append(str(tmp_dst))
    return cmd


def _force_remove(path: Path) -> None:
    try:
        path.unlink()
    except PermissionError:
        os.chmod(path, stat.S_IWRITE)
        path.unlink()


def compress_videos(
    opts: CompressOptions,
    log_cb: Optional[Callable[[str], None]] = None,
    progress_cb: Optional[Callable[[str, float, CompressStats], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> CompressStats:
    """Batch-compress large videos on the target drive (largest first, 0 bytes on C:\\)."""
    stats = CompressStats()
    ffmpeg, ffprobe = detect_ffmpeg()
    if not ffmpeg or not ffprobe:
        if log_cb:
            log_cb("ERROR: ffmpeg / ffprobe not found in PATH.")
        return stats

    encoder = detect_best_hevc_encoder() if opts.encoder == "auto" else opts.encoder
    if log_cb:
        log_cb(f"Using H.265 encoder: {encoder} (QP/CRF {opts.quality_level})")

    root = Path(opts.root_path)
    min_bytes = opts.min_mb * 1024 * 1024
    vids: List[Tuple[int, Path]] = []

    for dirpath, dirnames, filenames in os.walk(root):
        if cancel_event and cancel_event.is_set():
            return stats
        if Path(dirpath) == root:
            dirnames[:] = [d for d in dirnames if d not in SKIP_TOP_DIRS]
        for fn in filenames:
            if ".tmp_hevc." in fn:
                continue
            if os.path.splitext(fn)[1].lower() in VIDEO_EXTS:
                p = Path(dirpath) / fn
                try:
                    sz = p.stat().st_size
                    if sz >= min_bytes:
                        vids.append((sz, p))
                except OSError:
                    pass

    vids.sort(key=lambda x: -x[0])
    stats.total_candidates = len(vids)
    if log_cb:
        total_gb = sum(s for s, _ in vids) / (1024**3)
        log_cb(f"Found {len(vids)} videos >= {opts.min_mb} MB ({total_gb:.2f} GB total).")

    for idx, (orig_size, src) in enumerate(vids, start=1):
        if cancel_event and cancel_event.is_set():
            if log_cb:
                log_cb("Video compression stopped by user.")
            break

        if progress_cb:
            progress_cb(f"[{idx}/{len(vids)}] {src.name}", (idx - 1) / max(1, len(vids)), stats)

        if not src.exists():
            continue

        free_bytes = shutil.disk_usage(src.parent).free
        if free_bytes < orig_size + 2 * 1024**3:
            if log_cb:
                log_cb(f"LOW SPACE ({free_bytes / 1024**3:.2f} GB free) for {src.name}. Stopping safely.")
            break

        orig_info = probe_video(src)
        if not orig_info or orig_info["duration"] <= 0:
            stats.errors += 1
            stats.processed += 1
            if log_cb:
                log_cb(f"SKIP (ffprobe failed): {src.name}")
            continue

        orig_stat = src.stat()
        tmp_dst = src.with_name(f"{src.stem}.tmp_hevc.mp4")

        t0 = time.time()
        cmd = _build_ffmpeg_cmd(ffmpeg, src, tmp_dst, encoder, opts.quality_level, opts.downscale_1080p, True)
        res = subprocess.run(cmd, capture_output=True, text=True, **_no_window_kwargs())
        if res.returncode != 0:
            if tmp_dst.exists():
                _force_remove(tmp_dst)
            cmd = _build_ffmpeg_cmd(ffmpeg, src, tmp_dst, encoder, opts.quality_level, opts.downscale_1080p, False)
            res = subprocess.run(cmd, capture_output=True, text=True, **_no_window_kwargs())

        elapsed = time.time() - t0
        if cancel_event and cancel_event.is_set():
            if tmp_dst.exists():
                _force_remove(tmp_dst)
            break

        if res.returncode != 0 or not tmp_dst.exists():
            if tmp_dst.exists():
                _force_remove(tmp_dst)
            stats.errors += 1
            stats.processed += 1
            if log_cb:
                log_cb(f"ERROR ({elapsed:.0f}s): {src.name}")
            continue

        new_size = tmp_dst.stat().st_size
        new_info = probe_video(tmp_dst)
        dur_ok = (
            new_info is not None
            and new_info["codec"] == "hevc"
            and new_info["duration"] > 0
            and abs(new_info["duration"] - orig_info["duration"]) <= max(2.5, 0.02 * orig_info["duration"])
        )

        if not dur_ok:
            _force_remove(tmp_dst)
            stats.errors += 1
            stats.processed += 1
            if log_cb:
                log_cb(f"VERIFY FAILED (kept original): {src.name}")
            continue

        savings_ratio = (orig_size - new_size) / orig_size
        if savings_ratio < opts.min_savings_ratio:
            _force_remove(tmp_dst)
            stats.skipped_small_gain += 1
            stats.processed += 1
            if log_cb:
                log_cb(f"KEPT ORIGINAL ({savings_ratio * 100:.1f}% < 15%): {src.name}")
            continue

        os.utime(tmp_dst, (orig_stat.st_atime, orig_stat.st_mtime))
        try:
            if src.suffix.lower() == ".mp4":
                try:
                    os.replace(tmp_dst, src)
                except PermissionError:
                    os.chmod(src, stat.S_IWRITE)
                    os.replace(tmp_dst, src)
            else:
                target_mp4 = src.with_suffix(".mp4")
                if target_mp4.exists():
                    target_mp4 = src.with_name(f"{src.stem}_hevc.mp4")
                os.replace(tmp_dst, target_mp4)
                _force_remove(src)
        except OSError as e:
            if tmp_dst.exists():
                _force_remove(tmp_dst)
            stats.errors += 1
            stats.processed += 1
            if log_cb:
                log_cb(f"REPLACE FAILED: {src.name} -> {e}")
            continue

        saved = orig_size - new_size
        stats.replaced += 1
        stats.processed += 1
        stats.bytes_before += orig_size
        stats.bytes_after += new_size
        stats.bytes_saved += saved
        if log_cb:
            log_cb(
                f"SHRUNK ({elapsed:.0f}s): {src.name} "
                f"{orig_size / 1024**2:.0f} MB -> {new_size / 1024**2:.0f} MB "
                f"(-{savings_ratio * 100:.1f}%, total saved: {stats.bytes_saved / 1024**3:.2f} GB)"
            )

    if progress_cb:
        progress_cb("Done", 1.0, stats)
    return stats
