#!/usr/bin/env python3
"""Keepable exports for Group Chat Historian, written next to leads.json.

  timeline.html  one self-contained page: search box, entries by date with type tags
                 (decision, date, promise, bet, debt, joke) and the quoted message receipt
  ledger.csv     bets, debts and promises: type, who, to_whom, what, amount, status, date, receipt

Both are built only from the user's own parsed export. Phone numbers and email addresses in chat
text are masked, and every piece of chat text in the HTML goes through html.escape.
No network, no system clock: dates come from the messages themselves.
"""
import csv
import html
import re
from pathlib import Path

EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
PHONE_CAND = re.compile(r"\+?\(?\d[\d\s().-]{6,}\d")
TYPES = ["decision", "date", "promise", "bet", "debt", "joke"]
LEDGER_FIELDS = ["type", "who", "to_whom", "what", "amount", "status", "date", "receipt", "receipt_message"]


def redact(s):
    """Mask emails and phone-like numbers (10-15 digits). Dates like 2026-12-01 (8 digits) are left alone."""
    if s is None:
        return ""
    s = EMAIL.sub("[email masked]", str(s))

    def phone(m):
        digits = re.sub(r"\D", "", m.group(0))
        return "[phone masked]" if 10 <= len(digits) <= 15 else m.group(0)
    return PHONE_CAND.sub(phone, s)


def _num(x):
    return "" if x is None else x


def ledger_rows(res, messages):
    by_id = {m["id"]: m for m in messages}

    def msg(i):
        return by_id.get(i, {})

    def date(i):
        return (msg(i).get("ts") or "")[:10]

    taken_back = {t["promise"]: t["later"] for t in res.get("take_backs", [])}
    rows = []
    for e in res.get("ledger", []):
        src = e["source"]
        if e["type"] == "split":
            what = f"share of ${e['total']:.2f} split {e['ways']} ways"
            if not e["debtors"]:
                rows.append({"type": "debt", "who": "(not clear from chat)", "to_whom": e["creditor"],
                             "what": f"${e['total']:.2f} split {e['ways']} ways", "amount": e["share"],
                             "status": e.get("note", "who's in it isn't clear"), "date": date(src), "receipt": f"#{src}",
                             "receipt_message": msg(src).get("text", "")})
            for d in e["debtors"]:
                later = " ".join(f"#{x}" for x in d["evidence"] + d.get("nudges", []))
                rows.append({"type": "debt", "who": d["name"], "to_whom": e["creditor"], "what": what,
                             "amount": e["share"], "status": d["status"] + (f" (see {later})" if later else ""),
                             "date": date(src), "receipt": f"#{src}", "receipt_message": msg(src).get("text", "")})
        else:
            rows.append({"type": "debt", "who": e["debtor"], "to_whom": e["creditor"] or "(unknown)",
                         "what": "said \"I owe you\" in chat", "amount": e["amount"],
                         "status": f"owed (creditor: {e.get('creditor_from', 'unknown')})", "date": date(src),
                         "receipt": f"#{src}", "receipt_message": msg(src).get("text", "")})
    for b in res.get("bets", []):
        status = b["status"] + (f" (#{b['settled_in']})" if b.get("settled_in") else "")
        rows.append({"type": "bet", "who": b["opened_by"], "to_whom": b["taken_by"] or "", "what": b["text"],
                     "amount": _num(b["amount"]), "status": status, "date": date(b["source"]),
                     "receipt": f"#{b['source']}" + (f" #{b['taken_in']}" if b.get("taken_in") else ""),
                     "receipt_message": b["text"]})
    for p in res.get("promises", []):
        status = f"took it back (#{taken_back[p['id']]})" if p["id"] in taken_back else "no take-back in chat"
        rows.append({"type": "promise", "who": p["author"], "to_whom": "group", "what": p["text"], "amount": "",
                     "status": status, "date": (p.get("ts") or "")[:10], "receipt": f"#{p['id']}",
                     "receipt_message": p["text"]})
    return [{k: redact(v) if isinstance(v, str) else v for k, v in r.items()} for r in rows]


def write_ledger_csv(res, messages, path):
    rows = ledger_rows(res, messages)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LEDGER_FIELDS)
        w.writeheader()
        w.writerows(rows)
    return rows


def timeline_entries(res, messages):
    """One entry per message that matters, tagged with every type that applies."""
    by_id = {m["id"]: m for m in messages}
    entries = {}

    def add(i, tag, note=None):
        if i not in by_id:
            return
        e = entries.setdefault(i, {"id": i, "tags": [], "notes": []})
        if tag not in e["tags"]:
            e["tags"].append(tag)
        if note and note not in e["notes"]:
            e["notes"].append(note)

    for d in res.get("decisions", []):
        add(d["id"], "decision")
    for d in res.get("dates", []):
        add(d["id"], "date")
    back = {t["promise"]: t["later"] for t in res.get("take_backs", [])}
    for p in res.get("promises", []):
        add(p["id"], "promise", f"taken back in #{back[p['id']]}" if p["id"] in back else None)
    for t in res.get("take_backs", []):
        add(t["later"], "promise", f"takes back #{t['promise']}")
    for b in res.get("bets", []):
        amt = f" ${b['amount']:.2f}" if b.get("amount") is not None else ""
        add(b["source"], "bet", f"{b['opened_by']} vs {b['taken_by'] or 'nobody'}{amt}: {b['status']}")
    for e in res.get("ledger", []):
        if e["type"] == "split":
            add(e["source"], "debt", f"{e['creditor']} paid ${e['total']:.2f}, {e['ways']} ways = ${e['share']:.2f} each")
            for d in e["debtors"]:
                for x in d["evidence"]:
                    add(x, "debt", f"{d['name']}: {d['status']}")
        else:
            add(e["source"], "debt", f"{e['debtor']} owes {e['creditor'] or '(unknown)'} ${e['amount']:.2f}")
    for j in res.get("running_jokes", []):
        if j["ids"]:
            add(j["ids"][0], "joke", f"running bit \"{j['phrase']}\": {j['times']} times, {j['people']} people")

    out = []
    for i, e in entries.items():
        m = by_id[i]
        e.update(ts=m.get("ts") or "", author=redact(m["author"]), text=redact(m["text"]),
                 notes=[redact(n) for n in e["notes"]])
        e["tags"].sort(key=TYPES.index)
        out.append(e)
    out.sort(key=lambda e: (e["ts"], e["id"]))
    return out


CSS = """body{font:15px/1.45 -apple-system,Segoe UI,Helvetica,Arial,sans-serif;margin:0;background:#f6f5f2;color:#222}
header{background:#22313f;color:#fff;padding:18px 20px}header h1{margin:0 0 4px;font-size:20px}header p{margin:0;opacity:.8;font-size:13px}
.bar{position:sticky;top:0;background:#f6f5f2;padding:12px 20px;border-bottom:1px solid #ddd;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
#q{flex:1 1 220px;padding:8px 10px;font-size:15px;border:1px solid #bbb;border-radius:6px}
.bar label{font-size:13px;background:#fff;border:1px solid #ccc;border-radius:14px;padding:3px 10px;cursor:pointer}
main{padding:8px 20px 40px;max-width:820px}h2{font-size:14px;color:#666;margin:22px 0 6px;text-transform:uppercase;letter-spacing:.04em}
.e{background:#fff;border:1px solid #e2e0da;border-radius:8px;padding:10px 12px;margin:6px 0}
.meta{font-size:12px;color:#777}.tag{display:inline-block;font-size:11px;font-weight:600;border-radius:10px;padding:1px 8px;margin-right:4px;color:#fff}
.decision{background:#2e7d32}.date{background:#1565c0}.promise{background:#6a1b9a}.bet{background:#ef6c00}.debt{background:#c62828}.joke{background:#00838f}
blockquote{margin:6px 0;padding:4px 10px;border-left:3px solid #ccc;white-space:pre-wrap}.note{font-size:13px;color:#444}
footer{font-size:12px;color:#666;padding:0 20px 30px;max-width:820px}#count{font-size:13px;color:#555}"""

JS = """(function(){var q=document.getElementById('q'),boxes=document.querySelectorAll('.bar input[type=checkbox]'),
items=document.querySelectorAll('.e'),days=document.querySelectorAll('section.day'),count=document.getElementById('count');
function run(){var s=q.value.toLowerCase().trim(),on={},n=0;boxes.forEach(function(b){on[b.value]=b.checked;});
items.forEach(function(e){var tags=e.getAttribute('data-tags').split(' '),okTag=tags.some(function(t){return on[t];}),
okText=!s||e.getAttribute('data-search').indexOf(s)>-1,show=okTag&&okText;e.style.display=show?'':'none';if(show)n++;});
days.forEach(function(d){var any=Array.prototype.some.call(d.querySelectorAll('.e'),function(e){return e.style.display!=='none';});
d.style.display=any?'':'none';});count.textContent=n+' of '+items.length+' entries';}
q.addEventListener('input',run);boxes.forEach(function(b){b.addEventListener('change',run);});run();})();"""


def render_timeline(res, messages, title="your group chat"):
    esc = lambda s: html.escape(str(s), quote=True)
    entries = timeline_entries(res, messages)
    span = res.get("span") or [None, None]
    days = {}
    for e in entries:
        days.setdefault(e["ts"][:10] or "No date in export", []).append(e)
    parts = ["<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             f"<title>Group memory: {esc(title)}</title><style>{CSS}</style></head><body>",
             f"<header><h1>&#128450;&#65039; Group memory: {esc(title)}</h1>",
             f"<p>{esc(res.get('message_count', len(messages)))} messages from {esc(', '.join(redact(p) for p in res.get('people', [])))}" +
             (f", {esc(span[0][:10])} to {esc((span[1] or span[0])[:10])}" if span[0] else ", no timestamps in the export") +
             ". Every entry has a receipt: #n is the message number.</p></header>",
             '<div class="bar"><input id="q" type="search" placeholder="Search (name, word, amount)..." aria-label="Search">']
    for t in TYPES:
        parts.append(f'<label><input type="checkbox" value="{t}" checked> {t}</label>')
    parts.append('<span id="count"></span></div><main>')
    if not entries:
        parts.append("<p>No decisions, dates, promises, bets, debts or running jokes found.</p>")
    for day, items in days.items():
        parts.append(f'<section class="day"><h2>{esc(day)}</h2>')
        for e in items:
            search = " ".join([e["author"], e["text"], " ".join(e["tags"]), " ".join(e["notes"]), f"#{e['id']}"]).lower()
            tags = "".join(f'<span class="tag {t}">{t}</span>' for t in e["tags"])
            time = e["ts"][11:16]
            parts.append(f'<div class="e" data-tags="{esc(" ".join(e["tags"]))}" data-search="{esc(search)}">'
                         f'<div class="meta">{tags} #{e["id"]} &middot; {esc(time)} &middot; {esc(e["author"])}</div>'
                         f'<blockquote>&ldquo;{esc(e["text"])}&rdquo; [#{e["id"]}]</blockquote>')
            for n in e["notes"]:
                parts.append(f'<div class="note">{esc(n)}</div>')
            parts.append("</div>")
        parts.append("</section>")
    parts.append("</main><footer>Made only from a chat export you gave it, on your own computer. These are leads with "
                 "receipts, not conclusions: \"says they paid\" means they said so in the chat. Phone numbers and emails are "
                 "masked. Delete it with <code>rm -r .historian</code> when you're done.</footer>")
    parts.append(f"<script>{JS}</script></body></html>")
    return "\n".join(parts) + "\n"


def write_exports(res, messages, folder, title="your group chat"):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    tl, lg = folder / "timeline.html", folder / "ledger.csv"
    tl.write_text(render_timeline(res, messages, title), encoding="utf-8")
    write_ledger_csv(res, messages, lg)
    return tl, lg
