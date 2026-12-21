"""The error text put into delivered output where a block could not be recovered.

The lifter writes  error("devirt: <reason>")  and the engine reads those to count
gaps and pick retries, so the text is only replaced on the files that are handed
out:  error("Larpcorrupt's Deobfuscator ErrorID please contact rnencorrupt on dc: <id>")
<id> is the first 10 hex digits of the SHA-1 of <reason>, so the same failure
always gets the same id.  `python errid.py FILE...` prints id -> reason for a
report or log that still has the reasons.
"""
import hashlib
import re
import sys

PREFIX = "Larpcorrupt's Deobfuscator ErrorID please contact rnencorrupt on dc: "

# error("devirt: ...")  or  error([==[devirt: ...]==])
_PATTERN = re.compile(r'error\((?:"devirt: ((?:[^"\\\n]|\\.)*)"|\[(=*)\[devirt: (.*?)\]\2\])', re.S)


def error_id(reason):
    return hashlib.sha1(reason.encode("utf-8", "surrogateescape")).hexdigest()[:10]


def stamp_text(text):
    """(text with the public error message, {id: reason})."""
    ids = {}

    def replace(match):
        reason = match.group(1) if match.group(1) is not None else match.group(3)
        key = error_id(reason)
        ids[key] = reason
        return 'error("%s%s"' % (PREFIX, key)

    return _PATTERN.sub(replace, text), ids


def stamp_file(path, log=None):
    """Rewrites path in place; returns {id: reason} (also sent to log, one line each)."""
    with open(path, "rb") as f:
        text = f.read().decode("utf-8", "surrogateescape")
    stamped, ids = stamp_text(text)
    if ids:
        with open(path, "wb") as f:
            f.write(stamped.encode("utf-8", "surrogateescape"))
        for key, reason in sorted(ids.items()):
            if log:
                log("[*] ErrorID %s = %s" % (key, reason[:300]))
    return ids


if __name__ == "__main__":
    for name in sys.argv[1:]:
        with open(name, encoding="utf-8", errors="replace") as f:
            body = f.read()
        reasons = re.findall(r'devirt: ((?:[^"\\\n]|\\.)*)', body)
        for reason in sorted(set(reasons)):
            print(error_id(reason.rstrip()), "=", reason)
