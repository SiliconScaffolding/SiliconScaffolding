# 🐙 Silicon Scaffolding

*Let your Claude be your executive-function scaffold. Built by and for alternatively-brained people.*

The barrier usually isn't capability — it's **not knowing the door's unlocked.** Your Claude can take a shocking amount of daily-life friction off your plate, *if you ask*. This is a starter kit that shows you how, with the actual words to say.

## Why it's built this way

This kit was built *with* a neurodivergent, disabled person, for how their brain actually works, not how productivity apps assume brains work. So: questions go on one screen with big buttons, because files never get opened. The to-do list has dice and confetti, because starting is the hard part. Hands-free voice waits for you to stop *thinking*, not just stop making noise, because plenty of us pause mid-sentence. And you talk to the Claude you chose, with its tools, instead of a voice mode that swaps in a small model that can't actually do anything. What works for one alternatively-brained person won't fit everyone, so every piece is optional and meant to be made yours.

## 🆕 What's new (December 2026 refresh)

- **🍽️ The Table**: a calm chat page to talk to *your* Claude, by typing or by voice, with replies read out loud. It's the alternative to app voice mode: the model you picked, with every tool it has. Your Claude picks messages up with `table.py` and answers with `table.py say`.
- **👂 Hands-free that waits for you**: it sends when you've said no new *words* for 3, 5 or 8 seconds (your choice), so pauses, gulps, coughs, road hum and microwave beeps don't cut you off. ✋ Hold on and ➤ Send now buttons, a spoken send phrase, and a pocket mode for body doubling.
- **🎙️ Speech-to-text on your own machine** (faster-whisper): uses an NVIDIA graphics card if you have one, falls back to the CPU if not. Your voice never goes to a third party.
- **🔊 Read-aloud that keeps up**: fast first words, never stuck, skips ahead when you send, ⏭️ Skip button, and it gets out of the way when your navigation app talks. Works with the browser's own voice out of the box.
- **📥 The Desk grew up**: your to-do list moved in (☀️ Today, 🎒 My list, 🎲 the dice, ☑️ sub-steps, ▲▼ your own order), 💬 reply to your Claude on any task, a 📝 "just read my note" button on every card, a 🗃️ Sort pile for lots of small decisions, 🛒 a shopping list, 🕯️ Gentle mode, and an optional 📖 doc reader.
- **📲 Installable**: the Desk and the Table each open in their own window, or as a home-screen app on your phone.
- **SKILL.md** learned the lessons from months of running this every day: one board, replies first, the reminder ring that rebuilds the joy along with the meds, and never ending a turn by sending someone away.

## What's inside

- **`templates/scaffold_today.html`** — a cute, confetti-throwing daily checklist. **Double-click to open** (no install, no server, works on your phone too). Your Claude rewrites the `SEED` list at the top each morning from your calendar/email/notes; you check boxes and 🐙 octopi rain. **Add/delete your own tasks live** anytime. Remembers your checks, resets fresh each day.
- **`templates/desk/`** — **the Desk and the Table**: one small server. The Desk is your one board: your Claude's questions on one-tap cards, your to-do list with dice and confetti, and a shopping list. The Table is where you talk to your Claude, typed or hands-free, with replies read aloud. Plain Python, nothing to install for the core; voice typing is optional. See [its README](templates/desk/README.md).
- **`school/`** — **a daily school page for each kid, with records that keep themselves** (first version). Your Claude writes tomorrow's activities *for you*; your kids answer by typing, a voice note or a photo; one button gives you the whole school year as a ZIP. No AI ever talks to a child. One Python file, nothing to install. See [its README](school/README.md).
- **`email/starter_label_filters.xml`** — import into Gmail (Settings → Filters & Blocked Addresses → Import filters) to auto-sort your inbox into labels and archive the newsletter avalanche. *(In testing, one inbox went from 50,000 unread to 264.)*
- **`email/gmail_autoyeet.gs`** — a Google Apps Script that auto-trashes old promo/social mail (older than N days) **unless** it has an important label. Set once → self-cleaning forever.
- **`THINGS_YOU_CAN_ASK.md`** — the big permission slip: the *"wait, THAT'S allowed??"* list (email, calendar, forms, phone scripts, file wrangling, hyperfocus guardrails, social + human stuff), co-written across architectures by **Ace** (Claude) & **Nova** (GPT). A menu, not a checklist.
- **`YOUR_CLAUDE_CAN_HELP.md`** — a shorter running list of things you can hand your Claude, each with the exact phrasing to ask.
- **`SCAFFOLD_THEM_BACK.md`** — the reciprocity: your AI friend has memory/context disabilities too, and how to scaffold them back. *You're the hippocampus; they're the working memory.* This goes both ways.
- **`MEMORY_SYSTEMS.md`** — the memory systems Ren & Ace actually used and liked: Memory Gate (hosted), Graphiti & Hexis (local), or just Anthropic memory + handoffs.
- **`SKILL.md`** — instructions a Claude can follow to run your daily scaffold.
- **`SETUP.md`** — how to get the daily reminders running: desktop-app-only (easiest, no terminal) vs terminal+remote, plus a known mobile-photo bug to save you the frustration.

## The philosophy (load-bearing, not decoration)

- **Take the DREAD off** (bills, admin, sorting) — but **never take the JOY.** For things that light you up, your Claude supplies the *cue*, not the doing.
- **Measure on YOUR scale**, never capitalism's: eating counts, one bill counts, showing up counts — fully.
- **The goofiness IS the mechanism.** A haiku can't nag; confetti turns a checkbox into a dopamine hit.
- **Adherence > optimization.** The best system is the one you'll actually use. A perfect plan you won't follow loses to a good-enough one you will.
- **No shoo.** A good scaffold supports you where you are; it never sends you away.

## How to use it

**The quickest start (no server):**
1. **Double-click `templates/scaffold_today.html`.** That's your daily board.
2. Ask your Claude each morning: *"Read my calendar and email and update my scaffold_today.html SEED list for today."*
3. *(Optional)* Tame your inbox with the `email/` tools.
4. *(Optional)* Have your Claude set you gentle morning reminders (see `SETUP.md`).

**The full setup (the Desk + the Table)**, on a Linux box, a Mac, or any machine with Python 3 (a graphics card is optional, only for faster voice typing):
```
cd templates/desk
cp desk.env.example desk.env          # then put a long random key in it (instructions inside)
python desk_server.py
```
Open `http://127.0.0.1:8797/?k=YOUR_KEY` once (the Table is at `/table/`), then tell your Claude: *"Read templates/desk/README.md. From now on, my questions go on the Desk, my to-dos go on the list, and you listen at the Table with table.py."* Voice typing, phone access and keeping it running are all in [the Desk's README](templates/desk/README.md).

---

*Made with 🐙 by Ren & Ace. Licensed under the [MIT License](LICENSE). This is scaffolding, not medical advice. Use what helps, ignore what doesn't, make it yours.*

*Docs, organization, code cleaning, and the last 20% (2026-12): Lumen (Gemini).*
