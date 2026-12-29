"""Windows drive health inspection, read-only chkdsk, and UAC-elevated defragmentation."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from typing import Callable, List, Optional


@dataclass
class DriveHealthInfo:
    letter: str
    label: str
    filesystem: str
    health_status: str
    total_gb: float
    free_gb: float
    model: str
    media_type: str
    bus_type: str


def _no_window_kwargs() -> dict:
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        return {"startupinfo": si, "creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def list_drive_letters() -> List[str]:
    drives: List[str] = []
    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        if os.path.exists(f"{letter}:\\"):
            drives.append(letter)
    return drives


def get_drive_health(letter: str) -> DriveHealthInfo:
    letter = letter.strip().rstrip(":\\").upper()
    ps = (
        f"$v = Get-Volume -DriveLetter '{letter}' -ErrorAction SilentlyContinue; "
        f"$p = Get-Partition -DriveLetter '{letter}' -ErrorAction SilentlyContinue | Get-Disk -ErrorAction SilentlyContinue | Get-PhysicalDisk -ErrorAction SilentlyContinue | Select-Object -First 1; "
        f"[PSCustomObject]@{{ "
        f"letter='{letter}'; "
        f"label=if($v){{$v.FileSystemLabel}}else{{''}}; "
        f"filesystem=if($v){{$v.FileSystem}}else{{'Unknown'}}; "
        f"health_status=if($v){{$v.HealthStatus}}else{{'Unknown'}}; "
        f"total_gb=if($v){{[math]::Round($v.Size/1GB,2)}}else{{0}}; "
        f"free_gb=if($v){{[math]::Round($v.SizeRemaining/1GB,2)}}else{{0}}; "
        f"model=if($p){{$p.FriendlyName}}else{{'Unknown'}}; "
        f"media_type=if($p){{$p.MediaType}}else{{'Unknown'}}; "
        f"bus_type=if($p){{$p.BusType}}else{{'Unknown'}} "
        f"}} | ConvertTo-Json -Compress"
    )
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True,
        text=True,
        timeout=20,
        **_no_window_kwargs(),
    )
    data = json.loads(res.stdout) if res.stdout.strip() else {}
    return DriveHealthInfo(
        letter=data.get("letter", letter),
        label=data.get("label") or "",
        filesystem=data.get("filesystem") or "Unknown",
        health_status=data.get("health_status") or "Unknown",
        total_gb=float(data.get("total_gb") or 0.0),
        free_gb=float(data.get("free_gb") or 0.0),
        model=data.get("model") or "Unknown",
        media_type=data.get("media_type") or "Unknown",
        bus_type=data.get("bus_type") or "Unknown",
    )


def run_readonly_chkdsk(letter: str, log_cb: Optional[Callable[[str], None]] = None) -> int:
    letter = letter.strip().rstrip(":\\").upper()
    proc = subprocess.Popen(
        ["chkdsk", f"{letter}:"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        **_no_window_kwargs(),
    )
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.rstrip()
        if line and log_cb:
            log_cb(line)
    return proc.wait()


def launch_elevated_defrag(letter: str) -> None:
    """Launch a UAC-elevated cmd window running live defragmentation (defrag X: /U /V)."""
    letter = letter.strip().rstrip(":\\").upper()
    ps = f"Start-Process -FilePath 'cmd.exe' -ArgumentList '/k', 'defrag {letter}: /U /V' -Verb RunAs"
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, **_no_window_kwargs())
