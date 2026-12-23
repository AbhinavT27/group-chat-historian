#!/usr/bin/env python3
"""Find the receipts in a parsed group chat: promises, take-backs, money, bets, decisions, dates, running jokes.

Usage:
  python3 scripts/historian.py .historian/messages.json            # writes .historian/leads.json, prints a digest
                                                                   # + .historian/timeline.html and .historian/ledger.csv
  python3 scripts/historian.py .historian/messages.json --ask "drive"   # every message about a word, with ids
  python3 scripts/historian.py --demo

These are LEADS, not conclusions. Every lead carries the message id (#n) it came from, so the
person reading the summary can check it. Claude decides what each lead means and writes the
summary; the validator then checks every quote against the real message.
"""
import argparse
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

COMMIT = re.compile(r"\b(i'?ll|i will|i can|i'?m bringing|im bringing|i got (it|this)|i'?m on it|leave it to me|i'?m driving|i'?ll handle|count me in for)\b", re.I)
TAKEBACK = re.compile(r"\b(can'?t|cannot|won'?t be able|nvm|never ?mind|actually|bail|bailing|in the shop|not anymore|fell through|cancel|sorry guys|update)\b", re.I)
MONEY = re.compile(r"(\$\s?\d[\d,]*(\.\d\d)?|\b\d+\s?(dollars|bucks)\b|\bvenmo|\bzelle|\bcash ?app|\bpaypal|\bowe\b|\bpay (you|u) back|\bpaid\b|\bsplit\b|💸)", re.I)
AMOUNT = re.compile(r"\$\s?(\d[\d,]*(?:\.\d\d)?)")
PAID_SAY = re.compile(r"\b(sent|venmo'?d|paid( you| u)?|zelle'?d|done)\b|💸", re.I)
PROMISE_PAY = re.compile(r"\b(i'?ll pay|will pay|pay you (back )?(on |by )?\w+|paying you)\b", re.I)
SPLIT = re.compile(r"\bsplit\s+(\d+|two|three|four|five|six|seven|eight)\s+ways\b", re.I)
WORDNUM = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}
OWE_YOU = re.compile(r"\bi owe (you|u)\s*\$?\s?(\d[\d,]*(?:\.\d\d)?)", re.I)
BET_OPEN = re.compile(r"(\bbet\b.*\$\s?\d+|\$\s?\d+\s+says\b|\bloser (buys|pays)\b|\bwager\b)", re.I)
BET_TAKE = re.compile(r"\b(you'?re on|taking that bet|deal|bet\.?$|it'?s on)\b", re.I)
DECIDE = re.compile(r"\b(settled|decided|it'?s official|final answer|we'?re doing|let'?s do|confirmed|agreed|locked in|booked|booking)\b", re.I)
CORRECT = re.compile(r"\b(wrong|actually|changed|correction|update|wait|hold on|scratch that)\b", re.I)
DATEISH = re.compile(r"\b(mon|tues?|wed|thur?s?|fri|sat|sun)(day)?\b|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b|"
                     r"\b\d{1,2}\s?-\s?\d{1,2}\b|\b\d{1,2}/\d{1,2}\b|\b\d{1,2}(:\d\d)?\s?(am|pm)\b|\btomorrow\b|\btonight\b|\bnext week\b|\bcheck-?(in|out)\b", re.I)
STOP = set("""a an the and or but so to of in on at for with is are was were be been it its it's this that i im i'm you u we they he she
me my our your their them us do did does not no yes ok okay lol lmao haha just like what who when where why how can will ill i'll
if then there here all any some one two get got go going have has had about from up out too also really very still yeah ya
wait oh omg pls please thanks thank as by am pm s t don't dont can't cant didn't won't more much good
split venmo pay paid owe sent bet says you're your work works bringing bring make made know think want need
monday tuesday wednesday thursday friday saturday sunday jan feb mar apr may jun jul aug sep sept oct nov dec
january february march april june july august september october november december week weekend""".split())
QUESTION_START = re.compile(r"^(who|what|when|where|why|how|did|didn'?t|does|do|is|are|can|could|should|has|have|anyone|any)\b", re.I)


def load(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if "messages" not in data:
        raise SystemExit("error: run scripts/parse_export.py first; this file has no messages")
    return data


def lead(m, **extra):
    d = {"id": m["id"], "author": m["author"], "ts": m.get("ts"), "text": m["text"]}
    d.update(extra)
    return d


def amount(s):
    m = AMOUNT.search(s)
    return float(m.group(1).replace(",", "")) if m else None


def find_ledger(msgs, people):
    """Explicit money only: '$X split N ways', 'I owe you $X'. Replies decide status. Nothing is guessed."""
    rows = []
    for i, m in enumerate(msgs):
        sp = SPLIT.search(m["text"])
        amt = amount(m["text"])
        if sp and amt and re.search(r"\b(i paid|i put down|i covered|i booked)\b", m["text"], re.I):
            n = sp.group(1).lower()
            n = WORDNUM.get(n, None) or int(n)
            share = round(amt / n, 2)
            debtors = [p for p in people if p != m["author"]] if n == len(people) else None
            entry = {"type": "split", "creditor": m["author"], "total": amt, "ways": n, "share": share,
                     "source": m["id"], "debtors": []}
            if debtors is None:
                entry["note"] = f"split {n} ways but {len(people)} people are in the chat: who's in it isn't clear"
            for p in debtors or []:
                status, ev = "no reply in chat", []
                for later in msgs[i + 1:]:
                    if later["author"] != p:
                        continue
                    if PROMISE_PAY.search(later["text"]):
                        status, ev = "promised, not confirmed paid", ev + [later["id"]]
                    elif PAID_SAY.search(later["text"]) and len(later["text"]) < 60:
                        status, ev = "says they paid", ev + [later["id"]]
                        break
                # later nudges from the creditor keep the debt open
                nudges = [l["id"] for l in msgs[i + 1:] if l["author"] == m["author"] and re.search(rf"\b{re.escape(p)}\b", l["text"], re.I)
                          and re.search(r"\bowe|still|reminder|venmo\b", l["text"], re.I)]
                entry["debtors"].append({"name": p, "status": status, "evidence": ev, "nudges": nudges})
            rows.append(entry)
        ow = OWE_YOU.search(m["text"])
        if ow:
            named = [p for p in people if p != m["author"] and re.search(rf"\b{re.escape(p)}\b", m["text"], re.I)]
            if len(named) == 1:
                cred, how = named[0], "named in the message"
            else:
                prev = next((x for x in reversed(msgs[max(0, i - 10):i]) if x["author"] != m["author"]), None)
                cred, how = (prev["author"], f"last other speaker, #{prev['id']}") if prev else (None, "unknown")
            rows.append({"type": "owe", "debtor": m["author"], "creditor": cred,
                         "amount": float(ow.group(2).replace(",", "")), "source": m["id"], "creditor_from": how})
    return rows


def find_bets(msgs):
    bets = []
    for i, m in enumerate(msgs):
        if not BET_OPEN.search(m["text"]):
            continue
        taker = next((x for x in msgs[i + 1:i + 5] if x["author"] != m["author"] and BET_TAKE.search(x["text"])), None)
        bet = {"opened_by": m["author"], "source": m["id"], "text": m["text"], "amount": amount(m["text"]),
               "taken_by": taker["author"] if taker else None, "taken_in": taker["id"] if taker else None,
               "status": "open" if taker else "offered, nobody took it"}
        if taker:
            for later in msgs[i + 1:]:
                if later["author"] in (m["author"], taker["author"]) and OWE_YOU.search(later["text"]):
                    bet["status"] = "settled in chat (loser says they owe)"
                    bet["settled_in"] = later["id"]
                    break
        bets.append(bet)
    return bets


def find_takebacks(msgs, commits):
    out = []
    for c in commits:
        topic = set(re.findall(r"[a-z]{4,}", c["text"].lower())) - STOP
        for later in msgs:
            if later["id"] <= c["id"] or later["author"] != c["author"]:
                continue
            if TAKEBACK.search(later["text"]):
                words = set(re.findall(r"[a-z]{3,}", later["text"].lower()))
                related = bool(topic & words) or (("drive" in c["text"].lower() or "car" in c["text"].lower()) and ("car" in words or "drive" in words))
                if related:
                    out.append({"promise": c["id"], "later": later["id"], "author": c["author"], "text": later["text"]})
    return out


def running_jokes(msgs):
    by_word = defaultdict(lambda: {"authors": set(), "ids": [], "days": set()})
    for m in msgs:
        toks = set(re.findall(r"[a-z][a-z']{2,}|[\U0001F300-\U0001FAFF]", m["text"].lower()))
        for t in toks - STOP:
            w = by_word[t.rstrip("s") if len(t) > 4 and t.endswith("s") and not t.endswith("ss") else t]
            w["authors"].add(m["author"]); w["ids"].append(m["id"]); w["days"].add((m.get("ts") or "")[:10])
    out = []
    for w, v in by_word.items():
        if len(v["authors"]) >= 2 and len(v["ids"]) >= 3 and len(v["days"]) >= 2:
            out.append({"phrase": w, "people": len(v["authors"]), "times": len(v["ids"]), "ids": v["ids"][:8]})
    out.sort(key=lambda x: (-x["people"], -x["times"], x["phrase"]))
    return out[:12]


def unanswered(msgs):
    out = []
    for i, m in enumerate(msgs):
        def is_q(t):
            t = t.strip()
            return t.endswith("?") or bool(QUESTION_START.match(t))
        if not is_q(m["text"]):
            continue
        def soon(x):
            if not (m.get("ts") and x.get("ts")):
                return True
            from datetime import datetime
            a, b = datetime.fromisoformat(m["ts"]), datetime.fromisoformat(x["ts"])
            return (b - a).total_seconds() <= 6 * 3600
        replies = [x for x in msgs[i + 1:i + 4] if x["author"] != m["author"] and soon(x)]
        if not replies or all(is_q(x["text"]) for x in replies):
            out.append(lead(m))
    return out


def build(data):
    msgs, people = data["messages"], data["people"]
    commits = [lead(m) for m in msgs if COMMIT.search(m["text"])]
    return {
        "people": people,
        "message_count": len(msgs),
        "span": [data.get("first"), data.get("last")],
        "promises": commits,
        "take_backs": find_takebacks(msgs, commits),
        "money_mentions": [lead(m) for m in msgs if MONEY.search(m["text"])],
        "ledger": find_ledger(msgs, people),
        "bets": find_bets(msgs),
        "decisions": [lead(m) for m in msgs if DECIDE.search(m["text"])],
        "corrections": [lead(m) for m in msgs if CORRECT.search(m["text"]) and DATEISH.search(m["text"])],
        "dates": [lead(m) for m in msgs if DATEISH.search(m["text"])],
        "running_jokes": running_jokes(msgs),
        "unanswered_questions": unanswered(msgs),
    }


def ask(data, word):
    w = word.lower()
    return [lead(m) for m in data["messages"] if w in m["text"].lower()]


def digest(res):
    L = [f"{res['message_count']} messages, {len(res['people'])} people: {', '.join(res['people'])}"]
    L.append(f"promises {len(res['promises'])} | take-backs {len(res['take_backs'])} | money {len(res['money_mentions'])} | "
             f"bets {len(res['bets'])} | decisions {len(res['decisions'])} | date mentions {len(res['dates'])} | "
             f"running phrases {len(res['running_jokes'])} | unanswered {len(res['unanswered_questions'])}")
    for e in res["ledger"]:
        if e["type"] == "split":
            L.append(f"  split #{e['source']}: {e['creditor']} paid ${e['total']:.2f}, {e['ways']} ways = ${e['share']:.2f} each")
            for d in e["debtors"]:
                L.append(f"    {d['name']}: {d['status']} {['#%d' % x for x in d['evidence']]}")
        else:
            L.append(f"  owe #{e['source']}: {e['debtor']} owes {e['creditor']} ${e['amount']:.2f} (creditor: {e['creditor_from']})")
    for b in res["bets"]:
        L.append(f"  bet #{b['source']}: {b['opened_by']} vs {b['taken_by']} ${b['amount']}: {b['status']}")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("messages", nargs="?", default=".historian/messages.json")
    ap.add_argument("--out", default=".historian/leads.json")
    ap.add_argument("--ask")
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args(argv)
    if a.demo:
        tmp = Path(".historian/messages.json")
        subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "parse_export.py"), "--demo", "--out", str(tmp)], check=True)
        a.messages = str(tmp)
    if not Path(a.messages).exists():
        print(f"error: no parsed chat at {a.messages}. Run scripts/parse_export.py <export> first.", file=sys.stderr)
        return 2
    data = load(a.messages)
    if a.ask:
        for m in ask(data, a.ask):
            print(f"#{m['id']} {m['ts'] or ''} {m['author']}: {m['text']}")
        return 0
    res = build(data)
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(digest(res))
    print(f"Leads saved to {out}")
    sys.path.insert(0, str(ROOT / "scripts"))
    from exports import write_exports
    tl, lg = write_exports(res, data["messages"], out.parent, data.get("chat_name") or "your group chat")
    print(f"Export: {tl} (searchable timeline) + {lg} (bets, debts, promises)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
