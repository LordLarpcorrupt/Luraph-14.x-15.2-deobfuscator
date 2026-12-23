<div align="center">
Udim2 Deobfuscator by Nexus Obfuscation Services LLC
# STAR OR I WILL DIDDLE YOU
<img width="100%" src="https://obfuscating.lol/assets/udim2-logo-transparent.svg" />
<img width="40%" src="https://github.com/LordLarpcorrupt/Luraph-14.x-15.2-deobfuscator/blob/main/bc1pmlg6qle53envp6htkp7k8cxt8l9pn4xvapspnfy2yn8htwz4ptdq9shuhn.png?raw=true" />
<img width="100%" src="https://capsule-render.vercel.app/api?type=waving&height=180&color=gradient&text=Luraph%2014.x%20%E2%80%93%2015.2%20Deobfuscator&fontAlign=50&fontAlignY=35&fontSize=36&desc=Dynamic%20VM%20Capture%20%E2%80%A2%20Static%20Lifter%20%E2%80%A2%20Simulated%20Roblox%20Runtime&descAlign=50&descAlignY=60" />

<a href="#">
  <img src="https://readme-typing-svg.demolab.com?font=JetBrains+Mono&weight=600&size=22&duration=2500&pause=900&center=true&vCenter=true&width=760&lines=Luraph+14.x+%E2%80%93+15.2+Deobfuscator;Dynamic+VM+Capture+%26+Static+Lifter;Fake+Roblox+Environment+%E2%80%A2+Offline+CLI" alt="Typing SVG" />
</a>

<br/>

<img src="https://img.shields.io/badge/PYTHON-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+" />
<img src="https://img.shields.io/badge/RUNTIME-Luau%20VM-2C2D72?style=for-the-badge" alt="Luau VM" />
<img src="https://img.shields.io/badge/MODE-OFFLINE%20CLI-181717?style=for-the-badge" alt="Offline CLI" />
<img src="https://img.shields.io/badge/PYPY-OPTIONAL-0F766E?style=for-the-badge" alt="PyPy Optional" />
<a href="./LICENSE">
  <img src="https://img.shields.io/badge/LICENSE-MIT-BD0000?style=for-the-badge" alt="MIT License" />
</a>

</div>

---

## Overview

**Luraph 14.x – 15.2 Deobfuscator** runs a protected script offline inside a fake Roblox environment, captures the Luraph VM's functions, and statically lifts them back to readable Luau. Because it is a dynamic deobfuscator, the script must run far enough to decode itself before lifting begins.

### Outputs

| Output | When |
| :--- | :--- |
| `name.deobf.luau` | The lifted source (or the behaviour trace if nothing could be lifted) |
| `name.trace.luau` | The behaviour trace, next to the lifted source (engine API only) |
| `name.deobf-report.json` | What happened on each attempt, and the reasons behind error IDs |

### Prerequisites & Environment

| Component | Requirement | Notes |
| :--- | :--- | :--- |
| **Python** | `3.11+` | No external `pip` packages needed for the core engine |
| **Build tools** | `git`, `cmake`, C++ compiler | Required once to build Luau (`MSVC` or `gcc`). Windows without a compiler: `python -m pip install --user cmake ninja ziglang` |
| **Zstandard** | Built-in (`3.14+`) or `zstd` | Needed for some Luraph 14 inputs |
| **PyPy** | Optional (`pypy3` on `PATH`) | Speeds up large scripts (~2 GB for a 1.4 MB script; small scripts take a few hundred MB) |

---

## Quick Start

### 1. Get the code

```bash
git clone [https://github.com/LordLarpcorrupt/Luraph-14.x-15.2-deobfuscator.git](https://github.com/LordLarpcorrupt/Luraph-14.x-15.2-deobfuscator.git)
cd Luraph-14.x-15.2-deobfuscator
```

### 2. Build Luau (once)

No prebuilt executables are included. This downloads Luau, patches it, and writes `bin/luau` and `bin/luau-ast`:

```bash
python build_luau.py --narrow-cstack --narrow-ci
```

On low-memory machines, add `--low-memory --jobs 2`. Keep both `--narrow` flags—Luraph measures stack depths, and omitting them can stop some scripts early.

---

## Usage

### Window

<img src="assets/screenshot.png" alt="the deobfuscator window" width="640" />

```bash
python gui.py
```

Pick a script with **load file...** (or `python gui.py script.lua`) and press **deobfuscate** (Ctrl+Enter).
The output box has three tabs: `result` is the lifted source, `trace` is what the script did when it ran,
`log` is the engine's own log. **save file...** writes the tab you are looking at.

**settings** has the attempt count, the time limit, PyPy, and a **build luau** button that runs step 2 for you.
It needs only Tkinter, which comes with Python on Windows and macOS (Debian and Ubuntu: `sudo apt install python3-tk`).
Your settings are kept in `gui-settings.json` next to the script.

### CLI

```bash
python deob.py script.lua -o result.lua
```

| Option | Meaning |
| :--- | :--- |
| `--debug` | Keep intermediate files |
| `--no-devirt` | Behaviour trace only |
| `--no-pypy` | Stay on CPython |
| `--max-mem 3000` | Memory cap in MB |
| `--from-dump file.protos.json` | Lift again from a saved dump without running the script |

Run `python deob.py --help` for the remaining options, or run the engine CLI directly:

```bash
python app/engine.py script.lua -o out_folder
```

### Python / Bot Integration

```python
import asyncio
import sys

sys.path.insert(0, "path/to/this/repo")
from app import engine

result = engine.deobfuscate(
    "script.lua",
    "out_folder",
    opts={"max_attempts": 3, "attempt_timeout": 1200, "base_args": {"devirt_budget": 900}},
    log=print,
)
print(result["result"])   # path of the lifted file, or None
print(result["report"])   # path of the JSON report
```

`engine.deobfuscate` blocks for seconds to minutes, so run it in a thread from async bots:

```python
result = await asyncio.to_thread(engine.deobfuscate, str(input_path), str(out_dir), opts, print)
```

Run one job at a time on small machines.

---

## Limits

- **Not supported:** Scripts locked by a key system (Luarmor, JNKIE, FlowAuth, etc.). Their payload is only fetched after a key check, which this tool does not perform; no requests are sent anywhere.
- **Partial lifts:** Blocks that could not be recovered emit an error call (see below).
- **Environment checks:** Some scripts (including certain 14.8 builds) stop before decoding, leaving a behaviour trace or VM tables only.
- **Missing branches:** Code the script never creates at runtime can be absent.

## Error IDs

Unrecovered blocks are written as:

```lua
error("Larpcorrupt's Deobfuscator ErrorID please contact rnencorrupt on dc: 8c1e8869e6")
```

Send the ID to **rnencorrupt** on Discord. The failure reason is printed beside the ID in the run log and under `error_ids` in `name.deobf-report.json`.

## Running Untrusted Scripts & Virus Scan

The input script runs inside a standalone Luau interpreter with a fake Roblox environment and no file or network functions. Still, only run it on a machine where that risk is acceptable. See [SCAN.md](SCAN.md).

## License

[MIT license](LICENSE) 

<p align="center">
  <img width="100%" src="https://capsule-render.vercel.app/api?type=waving&color=gradient&height=120&section=footer" alt="Footer Wave" />
</p>
