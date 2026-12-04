# AGENTS.md

Guidance for coding agents working in this repository.

## Project Overview

This repository is a small Python 3.12 CLI toolkit for controlling an Android TV / Google TV over `adb` (`subprocess` calls to the `adb` binary). It currently has **no third-party dependencies**—only Python standard library modules are used.

## Repository Structure

- `controller.py` — Defines `current_app()`, which queries `adb shell dumpsys activity activities` and extracts the resumed package name. Imported by `tv_remote.py`.
- `tv_remote.py` — Interactive TV remote loop (D-pad, playback, volume control, foreground app lookup).
- `youtube_control.py` — Interactive YouTube TV (`com.google.android.youtube.tv`) controller (launch, URL search intent, navigation, playback).
- `venv/` and `.venv/` — Local virtual environments currently containing only `pip` (no extra packages). Leave these untouched unless dependencies are added.

## Key Implementation Details & Gotchas

1. **Top-level interactive loops**: Both `tv_remote.py` and `youtube_control.py` run an infinite `while True: input(...)` loop at module import time (no `if __name__ == "__main__":` guard yet). Do **not** import them from another module or test without either refactoring the loop into a `main()` function or mocking `builtins.input` first.
2. **External `adb` dependency**: All device actions shell out to `adb`. Always check or handle `subprocess.run` return codes, `stderr`, and potential `FileNotFoundError` / `subprocess.TimeoutExpired` if improving robustness.
3. **YouTube package target**: `youtube_control.py` hardcodes `PACKAGE = "com.google.android.youtube.tv"` (Android TV YouTube) and uses `monkey` to launch and `am start` with `android.intent.action.VIEW` for searches.
4. **Volume stream assumptions**: `tv_remote.py` sets volume on stream `3` (`adb shell cmd media_session volume --stream 3 --set <level>`) and clamps input to `0..100`; `volume_level()` parses the first `streamVolume:(\d+)` match from `dumpsys audio`.

## Conventions

- Keep dependencies to the Python standard library unless a new library is clearly justified and documented in `README.md`.
- Preserve simple, readable helper functions (`press(key)` / `adb(command)`) when adding new commands or keycodes.
- If converting scripts to be import-safe or adding CLI flags, place interactive loops under `if __name__ == "__main__":`.

## Verification

There is currently no automated test suite or linter configuration in the repository.

- **Syntax check** after edits:
  ```bash
  python3 -m py_compile controller.py tv_remote.py youtube_control.py
  ```
- **Avoid hanging runs**: Running `python3 tv_remote.py` or `python3 youtube_control.py` directly will block waiting for stdin (`input()`). When testing non-interactively, pipe input (including `exit`) or mock `subprocess.run` and `input`.
