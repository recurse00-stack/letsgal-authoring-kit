"""Compare matching, complete JSON scopes. No Studio calls, writes or payload values in output."""
import argparse
from collections import Counter
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import stat
import sys

# Import only the helper next to this script, including with Python's -I switch.
sys.dont_write_bytecode = True
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_project import MAX_BYTES, no_constant, pairs, safe_path

INDEX = r"(?:0|[1-9][0-9]*)"
TEXT = re.compile(rf"(?:(?:/fragments/{INDEX})?/blocks/{INDEX})?/content/{INDEX}/text")
MISSING = object()


def load(path):
    path = safe_path(path)
    if not stat.S_ISREG(path.stat().st_mode) or path.stat().st_size > MAX_BYTES:
        raise ValueError("expected regular JSON file up to 16 MiB")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("input grew past size limit")
    obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=pairs,
                     parse_constant=no_constant, parse_float=Decimal)
    if not isinstance(obj, (dict, list)):
        raise ValueError("expected object or array")
    return obj


def text_slot(doc, pointer):
    if not TEXT.fullmatch(pointer):
        raise ValueError("expected a single inline text pointer")
    try:
        obj = doc
        for part in pointer.split("/")[1:-1]:
            if part.isdecimal():
                if not isinstance(obj, list):
                    raise ValueError("expected array")
                obj = obj[int(part)]
            else:
                obj = obj[part]
        if obj["type"] == "text" and isinstance(obj["text"], str):
            return obj["text"]
    except (KeyError, IndexError, TypeError):
        pass
    raise ValueError("pointer must identify existing text content")


def equal(a, b):
    # JSON booleans must not match 0/1. Do not silently round long decimals.
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(equal(x, y) for x, y in zip(a, b))
    return a == b


def differences(base, goal, actual, pointer=""):
    triple = (base, goal, actual)
    if all(isinstance(v, dict) for v in triple):
        for key in sorted(set().union(*triple)):
            child = key.replace("~", "~0").replace("/", "~1")
            yield from differences(*(v.get(key, MISSING) for v in triple), pointer+"/"+child)
    elif all(isinstance(v, list) for v in triple) and len(base) == len(goal) == len(actual):
        for n, values in enumerate(zip(*triple)):
            yield from differences(*values, pointer+"/"+str(n))
    elif not equal(base, goal) or not equal(base, actual):
        # Treat resized arrays as a whole. Offsets no longer identify the same records.
        yield pointer, base, goal, actual


def compare(base, actual, planned=None, targets=()):
    targets = set(targets)
    if planned is None and not targets:
        raise ValueError("provide --plan or at least one --text")
    for pointer in targets:
        old = text_slot(base, pointer)
        if planned is not None and text_slot(planned, pointer) == old:
            raise ValueError("declared text is unchanged in plan")
    counts, examples, seen = Counter(), [], set()
    for path, old, goal, now in differences(base, planned if planned is not None else actual, actual):
        if targets and path not in targets:
            state = "out_of_scope"
        elif planned is None:
            if not isinstance(now, str):
                state = "invalid_text"
            else:
                state = "changed"
        elif equal(old, goal):
            state = "unplanned"
        elif equal(goal, now):
            state = "applied"
        elif equal(old, now):
            state = "not_applied"
        else:
            state = "diverged"
        if path in targets:
            seen.add(path)
        counts[state] += 1
        if len(examples) < 32:
            examples.append({"pointer": path, "state": state})
    if targets - seen:
        counts["unverified_target"] += len(targets - seen)
        for path in sorted(targets - seen)[:32-len(examples)]:
            examples.append({"pointer": path, "state": "unverified_target"})
    good = bool(counts) and not (set(counts) - {"applied", "changed"})
    return {
        "status": ("matches_plan" if planned is not None else "text_scope_only") if good else "review",
        "compared_plan": planned is not None,
        "counts": dict(counts), "examples": examples, "truncated": sum(counts.values()) > len(examples),
        "runtime_verified": False,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("before", type=Path)
    ap.add_argument("readback", type=Path)
    ap.add_argument("--plan", type=Path, help="Complete expected result, same scope as before and readback")
    ap.add_argument("--text", action="append", default=[], metavar="POINTER",
                    help="Restrict changes to these inline text fields, one JSON pointer per flag")
    args = ap.parse_args()
    try:
        data = compare(load(args.before), load(args.readback), load(args.plan) if args.plan else None, args.text)
    except (OSError, ValueError, OverflowError, RecursionError, InvalidOperation):
        print(json.dumps({"status": "invalid_input", "runtime_verified": False,
                          "hint": "Check input paths, strict JSON, text pointers and intended changes."}))
        return 2
    print(json.dumps(data, sort_keys=True))
    return int(data["status"] == "review")


if __name__ == "__main__":
    sys.exit(main())
