"""Exact duplicate photo & video scanner and permanent cleaner (SHA-256 verified)."""

from __future__ import annotations

import hashlib
import os
import stat
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

SKIP_TOP_DIRS = {"$RECYCLE.BIN", "System Volume Information", "Recovery", "Config.Msi"}

PHOTO_EXTS: Set[str] = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp",
    ".heic", ".heif", ".tif", ".tiff", ".raw", ".cr2",
    ".nef", ".arw", ".dng",
}

VIDEO_EXTS: Set[str] = {
    ".mp4", ".mov", ".mpg", ".mpeg", ".avi", ".mkv", ".wmv",
    ".3gp", ".vob", ".m4v", ".mts", ".m2ts", ".flv", ".webm", ".ts",
}


@dataclass
class DuplicateGroup:
    size: int
    sha256: str
    files: List[str]


@dataclass
class ScanResult:
    root: str
    total_scanned: int = 0
    zero_byte_files: List[str] = field(default_factory=list)
    groups: List[DuplicateGroup] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    @property
    def removable_count(self) -> int:
        return sum(len(g.files) - 1 for g in self.groups)

    @property
    def removable_bytes(self) -> int:
        return sum(g.size * (len(g.files) - 1) for g in self.groups)


@dataclass
class DeleteResult:
    groups_processed: int = 0
    deleted_duplicates: int = 0
    deleted_zero_byte: int = 0
    bytes_freed: int = 0
    skipped_samefile: int = 0
    errors: List[str] = field(default_factory=list)


def _partial_hash(path: Path, size: int) -> str:
    h = hashlib.sha256()
    chunk = 65536
    with path.open("rb") as f:
        if size <= chunk * 2:
            h.update(f.read())
        else:
            h.update(f.read(chunk))
            f.seek(size - chunk)
            h.update(f.read(chunk))
    return h.hexdigest()


def _full_hash(path: Path, cancel_event: Optional[threading.Event] = None) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            if cancel_event and cancel_event.is_set():
                raise InterruptedError("Cancelled by user")
            data = f.read(4 * 1024 * 1024)
            if not data:
                break
            h.update(data)
    return h.hexdigest()


def _force_remove(path_str: str) -> None:
    try:
        os.remove(path_str)
    except PermissionError:
        os.chmod(path_str, stat.S_IWRITE)
        os.remove(path_str)


def _rel_top_folder(root: Path, path_str: str) -> str:
    try:
        rel = Path(path_str).relative_to(root)
        return rel.parts[0] if len(rel.parts) > 1 else ""
    except ValueError:
        return ""


def scan_duplicates(
    root_path: str,
    include_photos: bool = True,
    include_videos: bool = True,
    progress_cb: Optional[Callable[[str, float], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> ScanResult:
    """Three-stage exact duplicate scan: Size -> Partial SHA-256 -> Full SHA-256."""
    exts: Set[str] = set()
    if include_photos:
        exts |= PHOTO_EXTS
    if include_videos:
        exts |= VIDEO_EXTS

    root = Path(root_path)
    result = ScanResult(root=str(root))
    by_size: Dict[int, List[str]] = defaultdict(list)

    if progress_cb:
        progress_cb("Walking folders...", 0.05)

    for dirpath, dirnames, filenames in os.walk(root):
        if cancel_event and cancel_event.is_set():
            return result
        # Prune Windows system directories at root level
        if Path(dirpath) == root:
            dirnames[:] = [d for d in dirnames if d not in SKIP_TOP_DIRS]
        for fn in filenames:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in exts:
                continue
            result.total_scanned += 1
            full_path = os.path.join(dirpath, fn)
            try:
                sz = os.path.getsize(full_path)
                if sz == 0:
                    result.zero_byte_files.append(full_path)
                else:
                    by_size[sz].append(full_path)
            except OSError as e:
                result.errors.append(f"{full_path}: {e}")

    size_candidates = {sz: paths for sz, paths in by_size.items() if len(paths) > 1}
    total_partial = sum(len(v) for v in size_candidates.values())

    by_partial: Dict[Tuple[int, str], List[str]] = defaultdict(list)
    done_partial = 0
    for sz, paths in size_candidates.items():
        for p in paths:
            if cancel_event and cancel_event.is_set():
                return result
            try:
                ph = _partial_hash(Path(p), sz)
                by_partial[(sz, ph)].append(p)
            except OSError as e:
                result.errors.append(f"{p}: {e}")
            done_partial += 1
            if progress_cb and total_partial and (done_partial % 25 == 0 or done_partial == total_partial):
                progress_cb(
                    f"Partial hash: {done_partial}/{total_partial}",
                    0.15 + 0.30 * (done_partial / total_partial),
                )

    partial_candidates = {k: v for k, v in by_partial.items() if len(v) > 1}
    total_full = sum(len(v) for v in partial_candidates.values())

    by_full: Dict[Tuple[int, str], List[str]] = defaultdict(list)
    done_full = 0
    for (sz, _), paths in partial_candidates.items():
        for p in paths:
            if cancel_event and cancel_event.is_set():
                return result
            try:
                fh = _full_hash(Path(p), cancel_event)
                by_full[(sz, fh)].append(p)
            except InterruptedError:
                return result
            except OSError as e:
                result.errors.append(f"{p}: {e}")
            done_full += 1
            if progress_cb and total_full:
                progress_cb(
                    f"SHA-256 verify: {done_full}/{total_full}",
                    0.45 + 0.55 * (done_full / total_full),
                )

    for (sz, fh), paths in by_full.items():
        if len(paths) > 1:
            result.groups.append(DuplicateGroup(size=sz, sha256=fh, files=sorted(paths)))

    result.groups.sort(key=lambda g: g.size * (len(g.files) - 1), reverse=True)
    if progress_cb:
        progress_cb("Scan complete", 1.0)
    return result


def delete_duplicates(
    scan_result: ScanResult,
    priority_folder: str = "",
    also_delete_zero_byte: bool = False,
    progress_cb: Optional[Callable[[str, float], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> DeleteResult:
    """Permanently delete verified duplicates directly on disk (no Recycle Bin, zero C:\\ temp)."""
    root = Path(scan_result.root)
    priority_norm = priority_folder.strip().lower()
    res = DeleteResult()

    def keep_sort_key(path_str: str):
        tf = _rel_top_folder(root, path_str).lower()
        prio = 0 if (priority_norm and tf == priority_norm) else 1
        return (prio, len(path_str), path_str.lower())

    total_ops = len(scan_result.groups) + (len(scan_result.zero_byte_files) if also_delete_zero_byte else 0)
    done = 0

    for g in scan_result.groups:
        if cancel_event and cancel_event.is_set():
            break
        existing = [f for f in g.files if os.path.exists(f)]
        if len(existing) < 2:
            done += 1
            continue

        existing.sort(key=keep_sort_key)
        keep = existing[0]
        to_delete = existing[1:]

        try:
            if os.path.getsize(keep) != g.size:
                res.errors.append(f"Size mismatch on kept file, skipped group: {keep}")
                done += 1
                continue
        except OSError as e:
            res.errors.append(f"Cannot stat kept file {keep}: {e}")
            done += 1
            continue

        res.groups_processed += 1
        for f in to_delete:
            try:
                if os.path.samefile(keep, f):
                    res.skipped_samefile += 1
                    continue
                if os.path.getsize(f) != g.size:
                    res.errors.append(f"Size mismatch on target, skipped: {f}")
                    continue
                _force_remove(f)
                res.deleted_duplicates += 1
                res.bytes_freed += g.size
            except OSError as e:
                res.errors.append(f"Failed to delete {f}: {e}")

        done += 1
        if progress_cb and total_ops and (done % 10 == 0 or done == total_ops):
            progress_cb(f"Deleted {res.deleted_duplicates} duplicates...", done / total_ops)

    if also_delete_zero_byte:
        for p in scan_result.zero_byte_files:
            if cancel_event and cancel_event.is_set():
                break
            try:
                if os.path.exists(p) and os.path.getsize(p) == 0:
                    _force_remove(p)
                    res.deleted_zero_byte += 1
            except OSError as e:
                res.errors.append(f"Failed to delete 0-byte file {p}: {e}")
            done += 1

    if progress_cb:
        progress_cb("Permanent deletion complete", 1.0)
    return res
