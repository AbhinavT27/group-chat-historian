#!/usr/bin/env python3
"""Check a Group Chat Historian answer: every receipt exists and every quote is real.

Usage:
  python3 scripts/validate_report.py report.md --messages .historian/messages.json [--leads .historian/leads.json] [--mode summary|question]

Checks:
  * every [#n] points at a real message
  * every "quote" [#n] is copied from message n (case and curly quotes ignored, "..." allowed at the end)
  * summary mode: header, required sections, closing line
  * money: every $ amount in the money section appears in a cited message or in the script's ledger
  * no profiling phrases (references/no-profiling.md), no unmasked phone numbers or emails
Prints PASS/FAIL per check and exits 1 if any fail.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECEIPT = re.compile(r"\[#(\d+)\]")
# a quote followed by one or more receipts: "text" [#12] or "text" [#12][#13]
QUOTED = re.compile(r"[\"“]([^\"”\n]{2,300})[\"”]\s*((?:\[#\d+\]\s*)+)")
SECTIONS = ["🗂️", "📌", "📅", "🙋", "💸", "🎲", "😂", "❓"]
PHONE = re.compile(r"(?<![\d•])\+?\d[\d\s().-]{8,}\d")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")


def norm(s):
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("…", "...")
    s = re.sub(r"\s+", " ", s.lower()).strip()
    return s


def profiling_phrases():
    t = (ROOT / "references" / "no-profiling.md").read_text(encoding="utf-8")
    return [l.strip() for l in t.split("## List", 1)[1].splitlines() if l.strip()]


def section(text, emoji):
    m = re.search(rf"^#+[^\n]*{re.escape(emoji)}[^\n]*$(.*?)(?=^#+\s|\Z)", text, re.S | re.M)
    return m.group(1) if m else None


def run_checks(text, messages, leads=None, mode="summary"):
    by_id = {m["id"]: m for m in messages}
    results = []

    def check(name, ok, detail=""):
        results.append((name, bool(ok), detail))

    ids = [int(x) for x in RECEIPT.findall(text)]
    bad = sorted({i for i in ids if i not in by_id})
    check("every receipt points at a real message", ids and not bad, f"missing: {bad}" if bad else f"{len(ids)} receipts")

    wrong = []
    quotes = QUOTED.findall(text)
    for q, recs in quotes:
        qn = norm(q).rstrip(".").rstrip()
        if qn.endswith("..."):
            qn = qn[:-3].rstrip()
        if qn.startswith("..."):
            qn = qn[3:].lstrip()
        cited = [int(x) for x in RECEIPT.findall(recs)]
        if not any(qn in norm(by_id[i]["text"]) for i in cited if i in by_id):
            wrong.append(f'"{q[:40]}" {recs.strip()}')
    check("every quote is copied from the message it cites", quotes and not wrong,
          "; ".join(wrong[:5]) if wrong else f"{len(quotes)} quotes")

    if mode == "summary":
        heads = [l for l in text.splitlines() if l.lstrip().startswith("#")]
        check("header line", any("🗂️" in h and "Group memory" in h for h in heads))
        nothing = re.search(r"Nothing found:([^\n]*)", text)
        names = {"📌": "decided", "📅": "dates", "🙋": "who said", "💸": "owes", "🎲": "bets", "😂": "jokes", "❓": "open"}
        missing = [e for e in SECTIONS[1:] if not any(e in h for h in heads)
                   and not (nothing and (e in nothing.group(1) or names[e] in nothing.group(1).lower()))]
        check("all sections present (or listed under Nothing found)", not missing, " ".join(missing))
        check("closing receipts line", "Receipts are message numbers" in text)
        money = section(text, "💸")
        if money is not None:
            allowed = set()
            for line in money.splitlines():
                for i in RECEIPT.findall(line):
                    if int(i) in by_id:
                        allowed |= {float(a.replace(",", "")) for a in re.findall(r"\$\s?(\d[\d,]*(?:\.\d\d)?)", by_id[int(i)]["text"])}
            for e in (leads or {}).get("ledger", []):
                for k in ("total", "share", "amount"):
                    if e.get(k) is not None:
                        allowed.add(float(e[k]))
            found = [float(a.replace(",", "")) for a in re.findall(r"\$\s?(\d[\d,]*(?:\.\d\d)?)", money)]
            unknown = sorted({a for a in found if a not in allowed})
            check("money amounts come from the chat or the ledger", not unknown, f"unsupported: {unknown}" if unknown else f"{len(found)} amounts")

    outside_quotes = re.sub(r"[\"“][^\"”\n]*[\"”]", "", text).lower()
    hits = [p for p in profiling_phrases() if re.search(rf"\b{re.escape(p)}\b", outside_quotes)]
    check("no profiling of people", not hits, ", ".join(hits))
    check("no unmasked phone numbers or emails", not PHONE.search(text) and not EMAIL.search(text))
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("report")
    ap.add_argument("--messages", default=".historian/messages.json")
    ap.add_argument("--leads")
    ap.add_argument("--mode", choices=["summary", "question"], default="summary")
    a = ap.parse_args()
    text = Path(a.report).read_text(encoding="utf-8")
    msgs = json.loads(Path(a.messages).read_text(encoding="utf-8"))["messages"]
    leads = json.loads(Path(a.leads).read_text(encoding="utf-8")) if a.leads else None
    res = run_checks(text, msgs, leads, a.mode)
    for n, ok, d in res:
        print(f"{'PASS' if ok else 'FAIL'}  {n}{('  — ' + d) if d else ''}")
    failed = sum(1 for _, ok, _ in res if not ok)
    print(f"\n{len(res) - failed}/{len(res)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
