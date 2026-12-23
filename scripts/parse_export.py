#!/usr/bin/env python3
"""Parse a group chat export the user supplied into numbered messages.

Usage:
  python3 scripts/parse_export.py chat.txt                 # writes .historian/messages.json, prints a summary
  python3 scripts/parse_export.py chat.txt --out file.json
  python3 scripts/parse_export.py --demo                   # samples/cabin-trip-whatsapp.txt

Supported (detected automatically):
  * WhatsApp iPhone:   [12/21/26, 9:14:03 PM] Name: message
  * WhatsApp Android:  12/21/26, 9:14 PM - Name: message      (also 21/12/2026, 21:14 - Name: message)
  * Telegram Desktop "Export chat history" JSON (result.json)
  * Plain "Name: message" lines (no timestamps), e.g. a copy-paste

It only reads the file it is given. It never logs in anywhere and never fetches anything.
Phone numbers used as sender names are masked (+1 •••-•••-1234).
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

IOS = re.compile(r"^\u200e?\[(\d{1,4}[./-]\d{1,2}[./-]\d{1,4}),? (\d{1,2}:\d{2}(?::\d{2})?(?:[\s\u202f]?[APap]\.?[Mm]\.?)?)\] ([^:]{1,60}): (.*)$")
ANDROID = re.compile(r"^\u200e?(\d{1,4}[./-]\d{1,2}[./-]\d{1,4}),? (\d{1,2}:\d{2}(?::\d{2})?(?:[\s\u202f]?[APap]\.?[Mm]\.?)?) [-–] ([^:]{1,60}): (.*)$")
ANDROID_SYS = re.compile(r"^\u200e?(\d{1,4}[./-]\d{1,2}[./-]\d{1,4}),? (\d{1,2}:\d{2}(?::\d{2})?(?:[\s\u202f]?[APap]\.?[Mm]\.?)?) [-–] ([^:]*)$")
PLAIN = re.compile(r"^([A-Z][\w .'-]{0,30}): (.+)$")
SYSTEM_TEXT = re.compile(
    r"(messages and calls are end-to-end encrypted|created group|added you|changed the subject|changed this group|"
    r"changed the group|joined using this group|left$|removed |changed their phone number|security code changed|"
    r"pinned a message|this message was deleted|you deleted this message|<media omitted>|image omitted|"
    r"video omitted|sticker omitted|gif omitted|audio omitted|document omitted|missed voice call|missed video call)",
    re.I)
PHONE = re.compile(r"^\+?[\d\s().-]{7,}$")


class ExportError(ValueError):
    pass


def mask_phone(name):
    name = name.strip().strip("\u202a\u202c\u200e")
    if PHONE.match(name):
        digits = re.sub(r"\D", "", name)
        return f"+{digits[:-10] or '1'} •••-•••-{digits[-4:]}" if len(digits) >= 10 else f"•••-{digits[-4:]}"
    return name


def parse_ts(d, t):
    t = t.replace("\u202f", " ").replace(".", "").upper().strip()
    for df in ("%m/%d/%y", "%m/%d/%Y", "%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d.%m.%y", "%d.%m.%Y"):
        for tf in ("%I:%M:%S %p", "%I:%M %p", "%H:%M:%S", "%H:%M", "%I:%M:%S%p", "%I:%M%p"):
            try:
                return datetime.strptime(f"{d} {t}", f"{df} {tf}")
            except ValueError:
                continue
    return None


def resolve_date_order(rows):
    """WhatsApp dates are M/D or D/M depending on the phone. If any first number is >12, it's D/M."""
    firsts = [int(re.split(r"[./-]", r["_d"])[0]) for r in rows if r.get("_d")]
    seconds = [int(re.split(r"[./-]", r["_d"])[1]) for r in rows if r.get("_d")]
    day_first = any(f > 12 for f in firsts) and not any(s > 12 for s in seconds)
    for r in rows:
        if not r.get("_d"):
            continue
        d = r["_d"]
        if day_first and not re.match(r"^\d{4}", d):
            p = re.split(r"[./-]", d)
            d = f"{p[1]}/{p[0]}/{p[2]}"
        ts = parse_ts(d, r["_t"])
        r["ts"] = ts.isoformat(timespec="minutes") if ts else None
        del r["_d"], r["_t"]


def parse_text(text):
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    sample = [l for l in lines if l.strip()][:200]
    fmt = None
    if sum(bool(IOS.match(l)) for l in sample) >= max(1, len(sample) // 5):
        fmt, rx = "whatsapp-ios", IOS
    elif sum(bool(ANDROID.match(l) or ANDROID_SYS.match(l)) for l in sample) >= max(1, len(sample) // 5):
        fmt, rx = "whatsapp-android", ANDROID
    elif sum(bool(PLAIN.match(l)) for l in sample) >= max(1, len(sample) // 3):
        fmt, rx = "plain", PLAIN
    else:
        raise ExportError("couldn't recognize this export. Supported: WhatsApp (iPhone or Android) .txt, "
                          "Telegram result.json, or plain 'Name: message' lines")
    rows, skipped = [], 0
    for line in lines:
        m = rx.match(line)
        if m:
            if fmt == "plain":
                author, body, d, t = m.group(1), m.group(2), None, None
            else:
                d, t, author, body = m.groups()
            system = body.startswith("\u200e")  # WhatsApp marks system and media lines with an invisible LRM
            body = body.strip().strip("\u200e")
            row = {"author": mask_phone(author), "text": body, "_sys": system}
            if d:
                row["_d"], row["_t"] = d, t
            rows.append(row)
        elif fmt == "whatsapp-android" and ANDROID_SYS.match(line):
            skipped += 1  # system line without a sender
        elif rows and line.strip() and not (fmt == "whatsapp-ios" and re.match(r"^\u200e?\[\d", line)):
            rows[-1]["text"] += "\n" + line.rstrip()  # continuation of a multi-line message
    resolve_date_order(rows)
    kept = []
    for r in rows:
        if r.pop("_sys", False) or (SYSTEM_TEXT.search(r["text"]) and len(r["text"]) < 160):
            skipped += 1
            continue
        kept.append(r)
    return fmt, kept, skipped


def parse_telegram(data):
    msgs = data.get("messages")
    if not isinstance(msgs, list):
        raise ExportError("this JSON isn't a Telegram export (no 'messages' list)")
    rows, skipped = [], 0
    for m in msgs:
        if m.get("type") != "message":
            skipped += 1
            continue
        t = m.get("text", "")
        if isinstance(t, list):
            t = "".join(p if isinstance(p, str) else p.get("text", "") for p in t)
        t = (t or "").strip()
        if not t:
            skipped += 1
            continue
        ts = m.get("date")
        rows.append({"author": mask_phone(str(m.get("from") or "Unknown")), "text": t,
                     "ts": ts[:16] if isinstance(ts, str) else None})
    return "telegram-json", rows, skipped


def parse_file(path):
    raw = Path(path).read_bytes()
    if len(raw) > 25 * 1024 * 1024:
        raise ExportError("export is over 25 MB: export a shorter date range or without media")
    text = raw.decode("utf-8-sig", errors="replace")
    stripped = text.lstrip()
    if stripped.startswith("{"):
        try:
            fmt, rows, skipped = parse_telegram(json.loads(stripped))
        except json.JSONDecodeError:
            raise ExportError("this looks like JSON but it's broken")
    else:
        fmt, rows, skipped = parse_text(text)
    if not rows:
        raise ExportError("no messages found in the export")
    for i, r in enumerate(rows, 1):
        r["id"] = i
    authors = {}
    for r in rows:
        authors[r["author"]] = authors.get(r["author"], 0) + 1
    ts = [r["ts"] for r in rows if r.get("ts")]
    return {"format": fmt, "messages": [{"id": r["id"], "ts": r.get("ts"), "author": r["author"], "text": r["text"]} for r in rows],
            "skipped_system_lines": skipped, "people": sorted(authors, key=lambda a: -authors[a]),
            "first": min(ts) if ts else None, "last": max(ts) if ts else None}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("export", nargs="?")
    ap.add_argument("--out", default=".historian/messages.json")
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args(argv)
    path = ROOT / "samples" / "cabin-trip-whatsapp.txt" if a.demo or not a.export else Path(a.export)
    try:
        res = parse_file(path)
    except FileNotFoundError:
        print(f"error: no file at {path}", file=sys.stderr); return 2
    except ExportError as e:
        print(f"error: {e}", file=sys.stderr); return 2
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    span = f"{res['first'][:10]} to {res['last'][:10]}" if res["first"] else "no timestamps"
    print(f"Parsed {len(res['messages'])} messages from {len(res['people'])} people ({res['format']}, {span}); "
          f"skipped {res['skipped_system_lines']} system lines. Saved to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
