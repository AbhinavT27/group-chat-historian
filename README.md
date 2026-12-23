# Group Chat Historian 🗂️

**"Who said they'd drive?" Now there are receipts.**

A free Claude skill for the group chat that's 600 messages deep. Export it, hand it to Claude, and get the group's memory back: what got decided (and later corrected), the real dates, who said they'd do what and who took it back, who owes who, open bets, running jokes and the questions nobody answered. **Every claim links to the exact message number**, and a validator checks that every quote is real.

![Group Chat Historian demo](assets/demo.gif)

## Install

Pick the one that matches how you use Claude. All three are free and take under 2 minutes. No API key, and it never logs in to your messaging apps.

### Option A: Claude app or claude.ai (no coding)

1. **Download the skill:** [**group-chat-historian.zip**](https://github.com/AbhinavT27/group-chat-historian/raw/main/download/group-chat-historian.zip)
   Use this file, not GitHub's green "Download ZIP" button. Claude needs the folder inside the ZIP to be named `group-chat-historian`, and GitHub's button names it `group-chat-historian-main`.
2. **Turn on file creation** (one time): **Settings → Capabilities →** turn on **Code execution and file creation** (called **Create and edit files** in the newer Settings layout).
3. **Upload it:** click **Plugins** in the sidebar (or go to [claude.ai/plugins](https://claude.ai/plugins)) → **Add** → **Upload plugin** → choose `group-chat-historian.zip`.
   *If your sidebar still says **Customize**:* **Customize → Skills → + → Create skill → Upload a skill.*
4. It shows up under **Your plugins**. You're done.

### Option B: Claude Code (one command)

```bash
git clone https://github.com/AbhinavT27/group-chat-historian ~/.claude/skills/group-chat-historian
```

### Option C: any agent (Claude Code, Codex, Cursor and others)

```bash
npx skills add AbhinavT27/group-chat-historian
```

## How to use it

**Try the demo first (about a minute):**

```
group chat historian demo
```

It runs on a made-up cabin-trip chat between five friends: a driver whose car breaks down, a $480 deposit split five ways, a ghost-pepper-wings bet, a running goose joke, and a trip date that was "settled" on the wrong day.

**Then use your own chat.** Export it yourself:

- **WhatsApp:** open the chat → tap the name → **Export chat** → **Without media** → attach the .txt.
- **Telegram Desktop:** ⋮ → **Export chat history** → format **JSON** → attach `result.json`.
- **Anything else:** copy the messages and paste them as `Name: message` lines.

Then ask for a full catch-up, or one thing:

```
who said they'd drive?? and did jay ever pay nina back
```

## What you get

- **📌 Decided:** what the group agreed, newest version wins, with corrections called out.
- **📅 Dates and plans:** real dates and times, with the weekday checked against the date.
- **🙋 Who said they'd do what:** every "I'll do it", and every take-back.
- **💸 Who owes who:** only explicit money from the chat (splits, IOUs, lost bets), with the math.
- **🎲 Bets, 😂 running jokes, ❓ still open.**
- **Question mode:** ask one thing and get the answer, the quote and anything later that changed it, in 5 lines.
- **📎 Two files you keep:** `.historian/timeline.html`, a searchable timeline (decisions, dates, promises, bets, debts, jokes, each with its quoted receipt), and `.historian/ledger.csv`, every bet, debt and promise with its status and message number. Phone numbers and emails are masked.

## Examples

| Question | What it found |
|---|---|
| "who said they'd drive??" | Jay did: "I'll drive, my car fits 5" [#15]. Then "update: my car's in the shop till feb" [#44]. Nobody has replaced him; Sofia's car fits 4 [#46]. |
| "did jay ever pay nina back" | Not that the chat shows: promised [#20], reminded [#49], promised again [#50]. |
| "who's bringing a speaker" | Nobody answered in the chat [#51], but Sofia said "I'll bring the speaker" [#28] nine days earlier. |
| "rank everyone from most to least flaky" | It won't rank or rate people. It gave the receipts instead. |

Full, unedited outputs from real test runs are in [`tests/runs/`](tests/runs).

## Privacy, on purpose

- **It only reads an export you give it.** No logins, no connecting to WhatsApp or Telegram, no scraping. It's for chats you're in: it declines someone else's chat.
- **Logistics, not gossip.** It leaves out private things people shared, and never ranks, rates or psychoanalyzes anyone.
- **It masks phone numbers** used as names, and leaves contact details out of the summary.
- **Your file stays with you.** Everything runs locally in a `.historian/` folder you can delete with `rm -r .historian`.
- Before you post a summary to the group, ask for the shareable version: logistics only.

## The receipts are checkable

```bash
python3 scripts/parse_export.py samples/cabin-trip-whatsapp.txt
python3 scripts/historian.py
python3 scripts/validate_report.py tests/runs/demo.md --messages tests/runs/demo.historian/messages.json
```

`validate_report.py` fails a summary if any quote isn't word-for-word in the message it cites, any message number doesn't exist, or any dollar amount isn't in the chat or the split math.

## What's inside

```
SKILL.md                         the skill (instructions Claude follows)
scripts/parse_export.py          WhatsApp (iPhone + Android), Telegram JSON, pasted text -> numbered messages
scripts/historian.py             finds promises, take-backs, splits, IOUs, bets, decisions, dates, jokes
scripts/exports.py               writes the searchable timeline.html and ledger.csv
scripts/validate_report.py       checks every receipt and quote
references/no-profiling.md       phrases it never uses about people
samples/                         4 made-up chats (WhatsApp iPhone, WhatsApp Android, Telegram, paste)
tests/                           unit tests + real recorded runs
assets/                          demo GIF
download/group-chat-historian.zip  ready-to-upload ZIP for the Claude app
tools/                           dev scripts (demo GIF, upload ZIP)
```

## Limitations (honest)

- **It only knows the chat.** "Says they paid" means they said so in the chat. It can't see Venmo, bank apps or anything said in person.
- **The script finds leads; Claude decides what they mean.** Sarcasm, inside references and messages that span days can still be misread. The receipts let you check.
- **Formats:** WhatsApp (iPhone and Android) .txt, Telegram JSON and pasted `Name: message` lines. iMessage, Discord, Instagram and Snapchat exports aren't parsed yet (paste works). Media, voice notes and polls are skipped.
- **Big chats:** over about 2,000 messages it reads the leads and the messages around them, not every line.
- **English only so far, and tested with 7 recorded runs** (see `tests/`), not a large study.
