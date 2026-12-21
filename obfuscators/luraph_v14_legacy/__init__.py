"""Static unpacker for older Luraph v14 wrappers (v14.3 and v14.4.2).

These versions wrap the script as one or more Base85 ``LPH`` streams that a
small range/LZMA-style coder inflates into the intermediate VM Lua.  Unlike
v14.7/14.8/14.9 (handled by :mod:`obfuscators.luraph_v14` and the v15 runtime
engine), this family unpacks fully *statically* - no Luau binary, no network,
no execution of the protected payload:

  LPH literal  ->  Base85 (big-endian 32-bit words)  ->  LZMA inflate  ->  Lua

The inflated Lua is the Luraph VM interpreter plus its bytecode (the same shape
the standalone luraph_v143 pipeline emits).  Full semantic devirtualization of
the v14 VM is not performed here; the unpacked intermediate is the best
automatic result, so we beautify and emit it.  Low-protection samples carry no
``LPH`` stream (the body is already renamed/minified source, or the unpacked VM
table); those are beautified and emitted as-is.
"""
import os
import re
import struct
import sys

from obfuscators.base import Obfuscator
from obfuscators.luraph_v14 import find_header, find_lph_literals
from . import lzma_stage

# v14.3 and v14.4.x (incl. 14.4.2) — the LPH family we support.  14.6 is
# excluded (per request); 14.7/14.8/14.9 are owned by obfuscators.luraph_v14 /
# the v15 engine.  Everything else falls through to the generic fallback.
HEADER = re.compile(
    r"This file was protected using Luraph Obfuscator v(14\.3(?:\.\d+)?|14\.4(?:\.\d+)?)(?:\D|$)"
)

MAX_DECODED = 256 * 1024 * 1024


def decode_lph_be(payload):
    """Base85-decode one ``LPH`` payload string into big-endian 32-bit words.

    ``payload`` is the literal value as returned by ``find_lph_literals`` (short
    strings already unescaped, long-bracket strings verbatim).  Matches the
    luraph_v143 decoder: skip ``LPH`` + one byte, expand ``z`` to five ``!``,
    pack each 5-char group as one big-endian uint32.
    """
    if not payload.startswith("LPH"):
        raise ValueError("missing LPH stream header")
    out = bytearray()
    group = []
    for ch in payload[4:]:
        for item in ("!!!!!" if ch == "z" else ch):
            code = ord(item)
            if not 33 <= code <= 117:
                raise ValueError("invalid Base85 character %r" % item)
            group.append(code - 33)
            if len(group) == 5:
                val = (((group[0] * 85 + group[1]) * 85 + group[2]) * 85 + group[3]) * 85 + group[4]
                out += struct.pack(">I", val & 0xFFFFFFFF)
                group.clear()
                if len(out) > MAX_DECODED:
                    raise ValueError("decoded stream exceeds the 256 MiB safety limit")
    return bytes(out)


def fallback_lph_literals(source):
    """Locate ``LPH`` streams by direct scan, for decoy-heavy wrappers where the
    comment-aware scanner in :func:`find_lph_literals` desyncs on junk code.

    Handles long brackets ``[=*[LPH ... ]=*]`` and short strings ``"LPH..."`` /
    ``'LPH...'``.  Returns the same ``(offset, payload)`` shape, payload verbatim
    (short strings are not unescaped here - v14 LPH payloads use no escapes).
    """
    found = []
    for m in re.finditer(r"LPH", source):
        i = m.start()
        # long bracket: step back over "[" "="* "["
        j = i - 1
        if j >= 0 and source[j] == "[":
            k = j - 1
            while k >= 0 and source[k] == "=":
                k -= 1
            if k >= 0 and source[k] == "[":
                level = source[k + 1:j]
                close = "]" + level + "]"
                end = source.find(close, i)
                if end > i:
                    found.append((k, source[i:end]))
                    continue
        # short string: "LPH..." or 'LPH...'
        if j >= 0 and source[j] in "\"'":
            quote = source[j]
            end = i
            while True:
                end = source.find(quote, end + 1)
                if end < 0:
                    break
                if source[end - 1] != "\\":
                    break
            if end > i:
                found.append((j, source[i:end]))
    return found


def _looks_like_lua(text):
    """Cheap sanity check that an inflated stream is Lua text, not garbage."""
    if not text:
        return False
    sample = text[:4096]
    printable = sum(1 for c in sample if c == "\n" or c == "\t" or 32 <= ord(c) < 127)
    if printable / len(sample) < 0.85:
        return False
    return any(kw in text[:8192] for kw in ("function", "return", "local", "while", "for "))


def beautify(text):
    """Re-indent minified Luau into one-statement-per-line; raw text on failure."""
    try:
        import lexer
        return lexer.pretty(lexer.tokenize(text))
    except Exception:  # noqa: BLE001 - never let formatting lose a correct result
        return text


class LuraphV14Legacy(Obfuscator):
    name = "luraph_v14_legacy"
    label = "Luraph v14.3 / v14.4.2 (static LPH unpack)"
    doc = "LURAPH.md"

    def add_arguments(self, parser):
        group = parser.add_argument_group("Luraph v14 legacy (LPH)")
        group.add_argument(
            "--v14-legacy-raw",
            action="store_true",
            help="emit the unpacked intermediate verbatim (skip re-indentation)",
        )

    def detect(self, source):
        match = find_header(source, pattern=HEADER)
        if not match:
            return 0.0
        self.version = match.group(1)
        self.label = "Luraph %s (static LPH unpack)" % self.version
        return 1.0

    def deobfuscate(self, job):
        match = find_header(job.source, pattern=HEADER)
        if not match:
            raise ValueError("Luraph v14.0-v14.6 header not found")
        version = match.group(1)
        raw = getattr(job.args, "v14_legacy_raw", False)

        literals = find_lph_literals(job.source)
        if not any(p.startswith("LPH") for _, p in literals):
            # comment-aware scan found nothing usable; try the direct fallback
            fb = fallback_lph_literals(job.source)
            if fb:
                literals = fb
        sections = []          # (index, offset, encoded_len, lua_text)
        errors = []
        for index, (offset, payload) in enumerate(literals, 1):
            if not payload.startswith("LPH"):
                continue
            try:
                decoded = decode_lph_be(payload)
                inflated, _flag = lzma_stage.run(decoded)
                text = inflated.decode("utf-8", "replace")
            except Exception as exc:  # noqa: BLE001
                errors.append("LPH stream at offset %d: %s" % (offset, exc))
                continue
            if not _looks_like_lua(text):
                errors.append("LPH stream at offset %d inflated to non-Lua data" % offset)
                continue
            sections.append((index, offset, len(payload), text))
            if job.debug:
                job.write(job.path(".lph-%02d.decoded.lua" % index), text)

        parts = [job.credit_header()]

        if sections:
            parts.append(
                "-- Static LPH unpack of a Luraph %s wrapper: Base85 -> LZMA -> VM\n"
                "-- intermediate Lua. The v14 VM is NOT devirtualized; this is the\n"
                "-- unpacked interpreter + bytecode, the best automatic static result.\n"
                "-- %d LPH stream(s) recovered.\n" % (version, len(sections))
            )
            for index, offset, enc_len, text in sections:
                body = text if raw else beautify(text)
                if len(sections) > 1:
                    parts.append(
                        "\n-- ===== LPH stream %d (source offset %d, %d encoded chars) =====\n"
                        % (index, offset, enc_len)
                    )
                parts.append(body if body.endswith("\n") else body + "\n")
        else:
            # No decodable LPH stream: low-protection sample whose body is already
            # renamed source or the unpacked VM table. Beautify and emit it.
            # Start after the rest of the header's own comment line (so the
            # trailing "[https://lura.ph/]" marker is not treated as code).
            line_end = job.source.find("\n", match.end())
            start = len(job.source) if line_end < 0 else line_end + 1
            body = job.source[start:].lstrip("\r\n")
            note = (
                "-- Luraph %s with no LPH stream to inflate: the body below is the\n"
                "-- wrapper's own (renamed / minified) Lua, re-indented for reading.\n"
                % version
            )
            if errors:
                note += "-- note: " + "; ".join(errors[:4]) + "\n"
            parts.append(note)
            parts.append((body if raw else beautify(body)) + "\n")

        if errors and sections:
            parts.append("\n-- unpack notes: " + "; ".join(errors[:6]) + "\n")

        out = "".join(parts)
        job.write(job.trace_path, out)
        print("[*] Luraph %s: unpacked %d LPH stream(s)%s" % (
            version, len(sections), (", %d error(s)" % len(errors)) if errors else ""),
            file=sys.stderr)
        return job.trace_path
