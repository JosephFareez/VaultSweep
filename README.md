<p align="center">
  <img src="assets/icon.png" alt="VaultSweep Icon" width="96" />
</p>

# VaultSweep v2.0.0

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/JosephFareez/VaultSweep)](https://github.com/JosephFareez/VaultSweep/releases/latest)

**English** | **[Русский](#русский)**

---

## English

> **Direct Download (Windows 10/11):** [Download VaultSweep.exe (v2.0.0)](https://github.com/JosephFareez/VaultSweep/releases/latest/download/VaultSweep.exe) · *(also stored in [`dist/VaultSweep.exe`](dist/VaultSweep.exe))*

**VaultSweep** is a lightweight, zero-bloat Windows desktop utility for reclaiming gigabytes of storage from photo and video archives — without touching or filling your `C:\` drive.

### Key Features

- **Exact Duplicate Photo & Video Cleaner (SHA-256 Verified)**
  - Fast 3-stage pipeline: **File Size → Partial SHA-256 (64 KB head + tail) → Full SHA-256**.
  - Optional **Keep Priority Folder** so duplicates are always preserved in your preferred folder first (and shortest path within the same folder).
  - Direct permanent deletion (no Recycle Bin, zero temporary copies on `C:\`) with hardlink (`samefile`) protection and size verification before unlinking.
  - Optional cleanup of corrupted/empty **0-byte** files.
- **Hardware-Accelerated H.265 Video Compressor (FFmpeg)**
  - Auto-detects GPU H.265 encoders: **AMD AMF (`hevc_amf`)**, **NVIDIA NVENC (`hevc_nvenc`)**, **Intel QuickSync (`hevc_qsv`)**, with CPU **`libx265`** fallback.
  - Writes temporary files **only on the target drive** (0 bytes used on `C:\`), processing largest files first.
  - Verifies every encoded file with `ffprobe` (valid `hevc` stream + matching duration) and replaces the original **only if savings ≥ 15%**.
  - Preserves original file timestamps (`atime`/`mtime`), metadata, and copies audio losslessly (`-c:a copy`, AAC 192k fallback).
- **Disk Health & Defragmentation**
  - Inspects volume filesystem, capacity, `HealthStatus`, physical disk model, media type, and bus type.
  - Runs read-only `chkdsk` with live output.
  - Launches UAC-elevated live defragmentation (`defrag X: /U /V`).
- **Bilingual Dark-Theme UI (EN / RU)**
  - One-click **English / Русский** toggle directly in the app header.

### Quick Start

1. **Run the prebuilt executable:** Download and launch `dist/VaultSweep.exe` (Windows 10/11).
2. **Or run from Python source** (Python 3.10+):
   ```powershell
   python main.py
   ```
3. **FFmpeg requirement (for Video Compressor tab only):**
   ```powershell
   winget install Gyan.FFmpeg
   ```

### Build `VaultSweep.exe` Yourself

```powershell
.\build_exe.ps1
```

### Project Structure

```text
VaultSweep/
├── main.py                       # Application entry point
├── build_exe.ps1                 # PyInstaller one-file Windows .exe build script
├── dist/VaultSweep.exe           # Standalone Windows executable
└── vaultsweep/
    ├── __init__.py
    ├── gui.py                    # Dark-themed EN/RU Tkinter desktop GUI
    └── core/
        ├── deduper.py            # 3-stage SHA-256 duplicate finder & permanent cleaner
        ├── compressor.py         # GPU H.265 FFmpeg batch compressor with ffprobe verification
        └── disk_tools.py         # Drive health check, read-only chkdsk, and UAC defrag
```

### License

This project is licensed under the **MIT License** — see [LICENSE](LICENSE) for details.

---

## Русский

> **Прямая загрузка (Windows 10/11):** [Скачать VaultSweep.exe (v2.0.0)](https://github.com/JosephFareez/VaultSweep/releases/latest/download/VaultSweep.exe) · *(также доступен в [`dist/VaultSweep.exe`](dist/VaultSweep.exe))*

**VaultSweep** — лёгкая настольная утилита для Windows, которая освобождает десятки гигабайт в фото- и видеоархивах **без использования и заполнения системного диска `C:\`**.

### Основные возможности

- **Поиск и удаление точных дубликатов фото и видео (SHA-256)**
  - Быстрая 3-этапная проверка: **Размер файла → Частичный SHA-256 (64 КБ начала + конца) → Полный SHA-256**.
  - Поддержка **приоритетной папки для сохранения** — копии в выбранной папке сохраняются в первую очередь (а внутри одной папки остаётся файл с самым коротким путём).
  - Прямое удаление навсегда (без Корзины и без временных файлов на `C:\`) с защитой от жёстких ссылок (`samefile`) и проверкой размера перед удалением.
  - Опциональная очистка повреждённых пустых файлов (**0 байт**).
- **Аппаратное сжатие больших видео в H.265 (FFmpeg + GPU)**
  - Автоматический выбор аппаратного кодировщика H.265: **AMD AMF (`hevc_amf`)**, **NVIDIA NVENC (`hevc_nvenc`)**, **Intel QuickSync (`hevc_qsv`)** или программный **`libx265`**.
  - Временные файлы записываются **только на целевой диск** (0 байт на `C:\`), обработка начинается с самых больших видео.
  - Каждый сжатый файл проверяется через `ffprobe` (валидный поток `hevc` + совпадение длительности) и заменяет оригинал **только при экономии ≥ 15%**.
  - Сохраняются исходные даты файлов (`atime`/`mtime`), метаданные и оригинальная аудиодорожка (`-c:a copy`, при необходимости AAC 192k).
- **Проверка здоровья диска и дефрагментация**
  - Показывает файловую систему, объём, свободное место, статус здоровья (`HealthStatus`), модель диска и тип подключения.
  - Запуск `chkdsk` в режиме только чтения с выводом в реальном времени.
  - Запуск дефрагментации с правами администратора (`defrag X: /U /V` через UAC).
- **Двуязычный тёмный интерфейс (EN / RU)**
  - Мгновенное переключение языка **EN / RU** кнопкой в правом верхнем углу.

### Быстрый старт

1. **Готовый `.exe`:** Скачайте и запустите `dist/VaultSweep.exe` (Windows 10/11).
2. **Или запуск из исходников** (Python 3.10+):
   ```powershell
   python main.py
   ```
3. **Для вкладки «Сжатие видео» требуется FFmpeg:**
   ```powershell
   winget install Gyan.FFmpeg
   ```

### Сборка `VaultSweep.exe`

```powershell
.\build_exe.ps1
```

### Лицензия / License

MIT License — see [LICENSE](LICENSE).
