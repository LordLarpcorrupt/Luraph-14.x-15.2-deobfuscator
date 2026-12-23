# Scan report (2026-12-23)

## Antivirus

| | |
|---|---|
| Scanner | Microsoft Defender Antivirus, custom scan of all files |
| Engine | 1.1.26110.10 |
| Signatures | 1.467.136.0 |
| Result | **no threats found** |

This is one scanner. No multi-engine service such as VirusTotal was used. You can scan your own
copy the same way, or upload the repository zip to VirusTotal.

The result covers the files in this repository. It does not cover what you build or install
yourself (Luau, PyPy, Python, compilers).

## Contents

- Text source only: Python, Luau, Markdown, one options file and the license, plus three
  small PNG images (the logo twice and a screenshot) for the window.
  No `.exe`, `.dll`, `.so`, `.pyc`, archives or other binaries.
- A pattern search found no Discord webhooks or tokens, GitHub or API keys, private keys,
  e-mail addresses or public IP addresses.

## What the code does on your machine

- **Starts programs:** `bin/luau` and `bin/luau-ast` (which you build), Python or PyPy workers,
  optionally the `zstd` tool, and `git`, `cmake` and the compiler in `build_luau.py`.
- **`gui.py`:** a Tkinter window around the same engine. It starts nothing the command line doesn't,
  and its "build luau" button runs `build_luau.py`. It writes `gui-settings.json` next to itself.
- **Writes files:** results and reports in the output folder, and temporary work folders.
- **Network:**
  - `build_luau.py` clones `github.com/luau-lang/luau`.
  - `gen_roblox.py`, only if you run it yourself, downloads the Roblox API dump from
    `raw.githubusercontent.com`.
  - `--studio` opens a server on `127.0.0.1` only.
  - Requests made by the script being analysed are not sent. The request code in `harness.py`
    is switched off (`live_allowed` always returns `False`).
