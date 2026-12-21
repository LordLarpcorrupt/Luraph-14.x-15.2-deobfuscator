# Luraph 14.x – 15.2 Deobfuscator

The Luraph engine: it runs a protected script offline in a fake Roblox environment, captures the
Luraph VM's functions, and lifts them back to readable Luau.

It is a dynamic deobfuscator. The script has to run far enough to decode itself; the lifting that
follows is static.

## What you get

| Output | When |
|---|---|
| `name.deobf.luau` | the lifted source (or the behaviour trace if nothing could be lifted) |
| `name.trace.luau` | the behaviour trace, next to the lifted source (engine API only) |
| `name.deobf-report.json` | what happened on each attempt, and the reasons behind error ids |

## Limits

- **Not supported:** scripts locked by a key system (Luarmor, JNKIE, FlowAuth and similar).
  Their real code is downloaded only after a key check, which this tool does not perform.
  No request the script makes is sent anywhere.
- Some results are **partial**. A block that could not be recovered becomes an error call (see below).
- Some scripts stop on an environment check before they decode. You then get a behaviour trace,
  or output that is only the VM's own tables. This happens with some 14.8 scripts.
- Code the script never creates at run time can be missing.

## Requirements

- Python 3.11 or newer (no pip packages needed for the engine)
- To build Luau once: `git`, `cmake`, and a C++ compiler (MSVC or gcc).
  On a Windows machine without a compiler: `python -m pip install --user cmake ninja ziglang`
- Optional: [PyPy](https://pypy.org) (`pypy3` on PATH) makes big scripts much faster
- Some Luraph 14 inputs need Zstandard: Python 3.14 has it built in, otherwise install the `zstd` tool

Memory: a 1.4 MB script needed about 2 GB with PyPy. Small scripts need a few hundred MB.

## Tutorial

### 1. Get the code

```bash
git clone https://github.com/LordLarpcorrupt/Luraph-14.x-15.2-deobfuscator.git
cd Luraph-14.x-15.2-deobfuscator
```

### 2. Build Luau (once)

No executables are included. This downloads the Luau source, patches it and writes
`bin/luau` and `bin/luau-ast`:

```bash
python build_luau.py --narrow-cstack --narrow-ci
```

On a small machine add `--low-memory --jobs 2`. Keep the two `--narrow` flags: Luraph measures
stack depths, and without them some scripts stop early.

### 3. Deobfuscate from the command line

```bash
python deob.py script.lua -o result.lua
```

Useful options:

| Option | Meaning |
|---|---|
| `--debug` | keep the intermediate files |
| `--no-devirt` | behaviour trace only |
| `--no-pypy` | stay on CPython |
| `--max-mem 3000` | memory cap in MB |
| `--from-dump file.protos.json` | lift again from a saved dump without running the script |

`python deob.py --help` lists the rest.

### 4. Use it from your own program (for example a Discord bot)

```python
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

The call blocks for seconds to minutes, so a bot should run it in a thread:

```python
result = await asyncio.to_thread(engine.deobfuscate, str(input_path), str(out_dir), opts, print)
```

Run one job at a time on a small machine.

### 5. Or the engine's own command line

```bash
python app/engine.py script.lua -o out_folder
```

## Error ids

A block that could not be recovered is written as:

```lua
error("Larpcorrupt's Deobfuscator ErrorID please contact rnencorrupt on dc: 8c1e8869e6")
```

Send the id to **rnencorrupt** on Discord. The id is derived from the failure reason. The reason
is listed next to the id in the run log, and under `error_ids` in `name.deobf-report.json`.

## Running untrusted scripts

The input script runs inside a stand-alone Luau interpreter with a fake Roblox environment.
It gets no file or network functions. Still, only run this on a machine where that risk is acceptable.

## Virus scan

See [SCAN.md](SCAN.md).

## Credits

Based on [Luraph14.7-15.2Deobfuscator](https://github.com/MeneSkidButBetterThanYou/Luraph14.7-15.2Deobfuscator70-80-)
by MeneSkidButBetterThanYou, with changes by LordLarpcorrupt. Luau is by Roblox (MIT).

## License

The [MIT license](LICENSE) covers LordLarpcorrupt's own changes. The upstream project did not
include a license file when this was published, so its code remains its author's.
