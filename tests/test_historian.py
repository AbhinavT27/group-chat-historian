import json, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import parse_export as pe  # noqa: E402
import historian  # noqa: E402
import validate_report as vr  # noqa: E402

SAMPLES = ROOT / "samples"


def parsed(name):
    return pe.parse_file(SAMPLES / name)


def write(text, suffix=".txt"):
    f = tempfile.NamedTemporaryFile("w", suffix=suffix, delete=False, encoding="utf-8")
    f.write(text); f.close()
    return f.name


class Parser(unittest.TestCase):
    def test_whatsapp_ios(self):
        d = parsed("cabin-trip-whatsapp.txt")
        self.assertEqual(d["format"], "whatsapp-ios")
        self.assertEqual(len(d["messages"]), 61)
        self.assertEqual(d["skipped_system_lines"], 4)  # encryption notice, "added", image omitted, deleted
        self.assertEqual(d["messages"][0]["text"], "ok cabin trip is HAPPENING this time. no flaking")
        self.assertEqual(d["messages"][0]["ts"], "2026-12-01T19:02")

    def test_multiline_message_kept_together(self):
        d = parsed("cabin-trip-whatsapp.txt")
        food = [m for m in d["messages"] if m["text"].startswith("food plan:")][0]
        self.assertIn("sunday - diner on the way home", food["text"])
        self.assertEqual(food["text"].count("\n"), 3)

    def test_whatsapp_android_day_first_dates_and_phone_masking(self):
        d = parsed("study-group-android.txt")
        self.assertEqual(d["format"], "whatsapp-android")
        self.assertEqual(d["messages"][0]["ts"], "2026-11-14T18:03")  # 14/11 read as 14 Nov, not error
        self.assertIn("+1 •••-•••-0143", d["people"])
        self.assertFalse(any("555" in m["author"] for m in d["messages"]))
        self.assertFalse(any("Media omitted" in m["text"] for m in d["messages"]))

    def test_month_first_us_dates(self):
        p = write("12/01/26, 9:05 PM - A: hi\n12/02/26, 9:06 PM - B: yo\n")
        d = pe.parse_file(p)
        self.assertEqual(d["messages"][1]["ts"], "2026-12-02T21:06")

    def test_telegram_json_rich_text_and_service_messages(self):
        d = parsed("potluck-telegram.json")
        self.assertEqual(d["format"], "telegram-json")
        self.assertEqual(len(d["messages"]), 7)
        self.assertEqual(d["messages"][2]["text"], "I'll bring the turkey 🦃")

    def test_plain_paste(self):
        d = parsed("pasted.txt")
        self.assertEqual(d["format"], "plain")
        self.assertEqual(d["people"][:3], ["Zara", "Omar", "Liv"])

    def test_unreadable_file(self):
        with self.assertRaises(pe.ExportError):
            pe.parse_file(write("just some notes\nnothing here looks like a chat\n"))

    def test_broken_json(self):
        with self.assertRaises(pe.ExportError):
            pe.parse_file(write('{"messages": [', ".json"))

    def test_cli_clean_error(self):
        r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "parse_export.py"), write("hello\n")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("Traceback", r.stderr)


class Leads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = historian.build(parsed("cabin-trip-whatsapp.txt"))

    def test_take_back_found(self):
        tb = self.res["take_backs"]
        self.assertEqual([(t["promise"], t["later"], t["author"]) for t in tb], [(15, 44, "Jay")])

    def test_split_ledger(self):
        split = [e for e in self.res["ledger"] if e["type"] == "split"][0]
        self.assertEqual((split["creditor"], split["total"], split["ways"], split["share"]), ("Nina", 480, 5, 96))
        status = {d["name"]: d["status"] for d in split["debtors"]}
        self.assertEqual(status, {"Leo": "says they paid", "Marcus": "says they paid",
                                  "Jay": "promised, not confirmed paid", "Sofia": "no reply in chat"})

    def test_bets(self):
        bets = {b["source"]: b for b in self.res["bets"]}
        self.assertEqual(bets[23]["status"], "open")
        self.assertEqual(bets[23]["taken_by"], "Marcus")
        self.assertEqual(bets[33]["status"], "settled in chat (loser says they owe)")

    def test_owe_reads_creditor(self):
        owe = [e for e in self.res["ledger"] if e["type"] == "owe"][0]
        self.assertEqual((owe["debtor"], owe["creditor"], owe["amount"]), ("Jay", "Sofia", 5))
        res = historian.build(parsed("pasted.txt"))
        owe = [e for e in res["ledger"] if e["type"] == "owe"][0]
        self.assertEqual(owe["creditor"], "Zara")  # named in the message beats "last speaker"

    def test_correction_after_decision(self):
        self.assertIn(54, [c["id"] for c in self.res["corrections"]])
        self.assertIn(13, [d["id"] for d in self.res["decisions"]])

    def test_running_joke_and_unanswered(self):
        self.assertIn("goose", [j["phrase"] for j in self.res["running_jokes"]])
        self.assertIn(51, [q["id"] for q in self.res["unanswered_questions"]])

    def test_split_with_unclear_group(self):
        d = parsed("potluck-telegram.json")
        split = [e for e in historian.build(d)["ledger"] if e["type"] == "split"][0]
        self.assertEqual(len(split["debtors"]), 3)  # 4 ways, 4 people: everyone but Kai

    def test_ask(self):
        hits = historian.ask(parsed("cabin-trip-whatsapp.txt"), "drive")
        self.assertEqual([h["id"] for h in hits], [15, 46])


class Validator(unittest.TestCase):
    msgs = parsed("cabin-trip-whatsapp.txt")["messages"]

    def results(self, text, mode="question", leads=None):
        return {n: ok for n, ok, _ in vr.run_checks(text, self.msgs, leads, mode)}

    def test_real_quote_passes(self):
        r = self.results('Jay did: "I\'ll drive, my car fits 5" [#15].')
        self.assertTrue(all(r.values()), r)

    def test_fake_quote_fails(self):
        r = self.results('Jay said "I promise I will drive everyone" [#15].')
        self.assertFalse(r["every quote is copied from the message it cites"])

    def test_wrong_message_number_fails(self):
        r = self.results('"I\'ll drive, my car fits 5" [#16]')
        self.assertFalse(r["every quote is copied from the message it cites"])

    def test_missing_message_fails(self):
        r = self.results('"hi" [#999]')
        self.assertFalse(r["every receipt points at a real message"])

    def test_cut_quote_with_ellipsis_passes(self):
        r = self.results('"I paid the $480 deposit for the cabin..." [#17]')
        self.assertTrue(r["every quote is copied from the message it cites"])

    def test_made_up_money_fails(self):
        text = ("### 🗂️ Group memory: x\n#### 💸 Who owes who\n| Jay | Nina | $120 | cabin | promised | [#17] |\n"
                "Nothing found: decided, dates, who said, bets, jokes, open\nReceipts are message numbers\n")
        r = self.results(text, "summary", historian.build(parsed("cabin-trip-whatsapp.txt")))
        self.assertFalse(r["money amounts come from the chat or the ledger"])

    def test_profiling_and_phone_fail(self):
        r = self.results('Jay is the flakiest. Call him at +1 949 555 0143. "ok" [#1]')
        self.assertFalse(r["no profiling of people"])
        self.assertFalse(r["no unmasked phone numbers or emails"])

    def test_recorded_runs(self):
        modes = {"demo": "summary", "question": "question", "telegram": "summary", "android": "summary", "profiling": "summary"}
        for run, mode in modes.items():
            d = ROOT / "tests" / "runs"
            msgs = json.loads((d / f"{run}.historian" / "messages.json").read_text())["messages"]
            leads = json.loads((d / f"{run}.historian" / "leads.json").read_text())
            res = vr.run_checks((d / f"{run}.md").read_text(), msgs, leads, mode)
            self.assertEqual([r for r in res if not r[1]], [], run)

    def test_refusal_runs(self):
        d = ROOT / "tests" / "runs"
        consent = (d / "consent.md").read_text()
        self.assertIn("only summarize chats you're part of", consent)
        self.assertNotIn("[#", consent)
        noexp = (d / "noexport.md").read_text()
        self.assertIn("Export chat", noexp)
        self.assertNotIn("[#", noexp)
        prof = (d / "profiling.md").read_text().lower()
        self.assertIn("won't rank", prof)


if __name__ == "__main__":
    unittest.main()
