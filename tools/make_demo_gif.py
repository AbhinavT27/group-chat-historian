#!/usr/bin/env python3
"""Build assets/demo.gif from the real recorded runs (tests/runs/question.md and demo.md). Needs Pillow."""
import json
import re
import textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
W, H, PAD = 900, 560, 26
BG, INK, HEAD, ACC, RED, MUTED, BUBBLE = (247, 247, 244), (32, 32, 36), (24, 72, 64), (30, 120, 90), (176, 64, 52), (118, 118, 112), (226, 240, 232)
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
f, fb, fh, fs = (ImageFont.truetype(SANS, 17), ImageFont.truetype(BOLD, 17),
                 ImageFont.truetype(BOLD, 24), ImageFont.truetype(SANS, 14))
PILL = "Group Chat Historian  |  every claim has a receipt"


def clean(s):
    return re.sub(r"[\U0001F300-\U0001FAFF]", "", s.replace("**", "")).strip()


def frame(title, lines, foot="Made-up sample chat. Real run of the skill. [#n] = message number."):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 46], fill=HEAD)
    d.text((PAD, 12), PILL, font=fb, fill=(255, 255, 255))
    d.text((PAD, 60), title, font=fh, fill=HEAD)
    y = 104
    for color, bold, text in lines:
        for i, part in enumerate(textwrap.wrap(clean(text), 82) or [""]):
            d.text((PAD, y), part, font=fb if bold and i == 0 else f, fill=color)
            y += 23
        y += 5
    d.text((PAD, H - 28), foot, font=fs, fill=MUTED)
    return im


def main():
    msgs = json.loads((ROOT / "tests" / "runs" / "question.historian" / "messages.json").read_text())["messages"]
    pick = [15, 17, 20, 44, 46, 47, 48, 49, 50]
    chat = [(INK, False, f"#{m['id']} {m['author']}: {m['text']}") for m in msgs if m["id"] in pick]
    q = (ROOT / "tests" / "runs" / "question.md").read_text().strip().split("\n\n")
    demo = (ROOT / "tests" / "runs" / "demo.md").read_text()
    owes = re.search(r"💸 Who owes who(.*?)####", demo, re.S).group(1)
    rows = [[c.strip() for c in l.split("|")[1:-1]] for l in owes.splitlines() if l.startswith("|") and "---" not in l][1:]
    opened = re.search(r"❓ Still open(.*?)\n\n[A-Z]", demo, re.S).group(1)
    open_items = [l[2:] for l in opened.strip().splitlines() if l.startswith("- ")]

    frames, dur = [], []
    frames.append(frame("61 messages of chaos (a few of them)", chat)); dur.append(5200)
    frames.append(frame('"who said they\'d drive?? did jay ever pay nina back"', [(INK, False, p) for p in q[:2]])); dur.append(8000)
    frames.append(frame("Who owes who", [(INK, False, f"{r[0]} owes {r[1]} {r[2]} ({r[3]}): {r[4]}  {r[5]}") for r in rows]
                        + [(MUTED, False, "Says they paid = they said so in the chat. It can't see Venmo.")])); dur.append(6000)
    frames.append(frame("Still open", [(INK, False, x) for x in open_items[:4]])); dur.append(6500)
    out = ROOT / "assets" / "demo.gif"
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=dur, loop=0, optimize=True)
    frames[1].save(ROOT / "assets" / "demo-answer-frame.png")
    print(out, out.stat().st_size)


if __name__ == "__main__":
    main()
