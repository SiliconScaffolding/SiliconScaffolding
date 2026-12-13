# 🏫 Chaos Classes: a daily page for each kid, and records that keep themselves

*A tiny private school site for one family. Your Claude writes tomorrow's activities for you. Your kids answer on their own page. Everything they did is already in the record when the year ends.*

It came from our own homeschooling household. Ren, the human half of this repo and a disabled, neurodivergent parent, said, more or less, *"then I don't have to try and maintain records I don't maintain."* This is that, with the family taken out.

## What it is

- **Each child gets a private page.** A long random link, no login, no name in the address. They see today's two or three activities and answer by **typing**, **recording a voice note**, or **adding a photo or PDF** of their work.
- **You get a private page** with every day, every child, every answer, photo and recording.
- **Your Claude writes the days, for you.** You paste a "day file" into your page (or your Claude runs one command). See [`FOR_YOUR_CLAUDE.md`](FOR_YOUR_CLAUDE.md).
- **The record fills itself in.** Everything lands in one database on your own computer as it happens. One button gives you a ZIP of the whole school year: a readable summary per child, spreadsheets, and every uploaded file.

### The one rule this is built around

**The AI writes the day for the parent. The AI never replies to the child. Replies to kids go through the parent.**

A child's relationship is with their parent, not with a model. So there is no chat on a kid's page, no hints from an AI, no AI grading, and this program never contacts an AI or any other website at all. The parent reads everything first, and whatever comes back to the child comes in the parent's own words, from a person who knows them. (There is also a plain practical reason: most AI services, Claude included, are for adults only.)

**Can a family change that rule?** Only as far as the terms of the AI service they use allow. If your child is old enough under those terms, that is your family's decision, and it is a part you would build yourself. If your child is younger than the service's age rule, the answer is no. This kit ships with no way for a model to talk to a child, and that stays the default.

## What a day looks like

1. **The evening before**, you ask your Claude for tomorrow. They write a day file. You paste it into **📮 Add a day** on your page.
2. **In the morning**, each kid opens their link. "Hi Sam! 🌱 Take your time. Mom will read your answers."
3. They answer however works that day: type it, **🎤 Record my answer**, or **📷 Add a photo or PDF**. They can tap **what next for this topic?** (go deeper / done with it / move on), **🎲 trade** an activity that is too hard or just not for them, and tell you **💡 what they want to learn about next**.
4. **You read it** on your page whenever you get to it, and talk to your kid like you always do.
5. A day that didn't get done **just rolls**: yesterday's open activities sit quietly under today's. Nothing is late. Nothing is counted against anyone.

There are no timers, streaks, scores, points or red marks anywhere. Nothing on the pages moves or plays by itself.

## Start it on a home computer

You (or your Claude; this is a good thing to hand them) do this once. It needs **Python 3.9 or newer** from python.org and nothing else. Nothing to install.

1. **Open a terminal in this folder** and make your family's private links (use your own short ids, and whatever the kids call you: Mom, Dad, Grandma, "Mom and Dad", a first name. Leave it off and the pages say "Your grown-up"):
   ```
   python school.py setup --kids sam,river --parent-name Mom
   ```
   This writes `school.env` and prints one link for you and one per child. You can open `school.env` and change the display names.
2. **Start the site:**
   ```
   python school.py serve
   ```
3. **Open your parent link** in a browser on that computer, open **📮 Add a day**, and paste in the contents of `example_day.json` (change its `"date"` to today first) to see how it all looks.
4. **Open a kid link** in another tab and try answering.

Lost the links? `python school.py links` prints them again.

## The links are the keys

Anyone who has a link can open that page. So:

- Send each child's link only to that child's device. Bookmark it there, or add it to the home screen.
- Never post `school.env` or a link in a chat, a screenshot or an email thread you don't control.
- A child's link shows only that child's page and that child's own uploads. It cannot open a sibling's work or your page.
- If a link gets out: stop the site, change that line in `school.env` to a new long random value (`python -c "import secrets; print(secrets.token_urlsafe(32))"`), start it again, and hand out the new link.

## Reaching it from a phone or tablet (HTTPS)

Out of the box the site answers **only on the computer it runs on** (`127.0.0.1`). That is the safe default.

To use it from phones and tablets you put it behind something that adds **HTTPS**. You need HTTPS anyway: **browsers only allow the microphone on `https://` pages (or on the same computer the site runs on)**, so voice notes will not work over plain `http://` from another device.

Two common ways. Your Claude can walk you through either:

- **A private network between your own devices** (Tailscale is one such tool; its "serve" feature gives your home computer an HTTPS address that only your own devices can reach). Nothing is opened to the public internet. For most families this is the better choice.
- **A reverse proxy with your own domain.** With Caddy, the whole configuration is:
  ```
  school.example.com {
      reverse_proxy 127.0.0.1:8820
  }
  ```
  Everything lives under `/school/`, so if the domain already hosts something else, route just that path: `handle /school/* { reverse_proxy 127.0.0.1:8820 }`. Leave `school.py` listening on `127.0.0.1`. Make sure the proxy lets uploads through at the size in `SCHOOL_MAX_UPLOAD_MB`, and consider turning off the proxy's access log for `/school/`, because the links are in the addresses.

Then set `SCHOOL_BASE_URL` in `school.env` to the new address so `python school.py links` prints full links.

To keep it running after a restart, ask your Claude to set it up as a service for your system (a systemd unit on Linux, Task Scheduler on Windows, launchd on a Mac).

## Adding tomorrow

- **Paste it:** your Claude writes the day file in your conversation; you paste it into **📮 Add a day** on your page. If anything in the file is wrong, the page says what, in words, and saves nothing.
- **Or by command**, if your Claude works on the same computer: `python school.py add-day days/2026-09-14.json`. (The `days/` folder is ignored by git, because day files name your children.)

Setting the same date again replaces that day's activities, except anything a child has already answered, which is always kept.

`python school.py status` shows who has done what today, without the answers. `python school.py status --with-answers` includes them. **That second one is your decision:** if your Claude is a cloud service, whatever they read leaves your house. Reading answers aloud to them yourself, or pasting only what you choose, works just as well.

## Voice notes, done privately

**🎤 Record my answer** records in the browser, lets the child listen back, and sends nothing until they press **Send this recording**. Then it is saved on your computer like a photo. You get a player for it on your page, and it is in the exports.

- It is a recording, **not speech recognition**. The speech-recognition feature built into some browsers sends the audio to that browser's company, so this kit does not use it. Nothing here turns voice into text.
- **Typing by voice still works:** the microphone key on a phone or tablet keyboard dictates into the answer box. That is your device's own dictation, with your device's own privacy settings.
- Transcription that runs on your own computer could be added later. It is not in this version.
- There is no time limit on screen. The only limit is file size (`SCHOOL_MAX_UPLOAD_MB`, 25 by default, which is a long recording).

## Photos and files

A child can add photos (JPEG, PNG, WebP, GIF, HEIC) and PDFs. The server looks at what each file actually is and refuses anything else, ignores whatever the browser claims about it, makes up the stored name itself, and keeps uploads in `data/uploads/`, which no web address points to. The only way to see one is through the owner's link or yours.

## Getting the records out

On your page, open **📚 Records to keep**:

- **A whole school year** (you choose the dates; it starts out as August to July, and you can change the starting month in `school.env`). You get one ZIP with a folder per child:
  - `summary.md`: days done, subjects covered with counts, a dated log of every activity with the child's own answers, and a list of uploaded work
  - `activities.csv`, `subjects.csv`, `uploads.csv`: the same, for a spreadsheet
  - `uploads/`: every photo, voice note and PDF
- **One month**, as a ZIP (a page you can open or print, plus the files) or as text only.

Subjects come from the optional `"subject"` on each activity in the day file ("Science", "Math", whatever words you use).

**This is your own record. It is not a legal form.** What your state or country asks a homeschooling family to keep, teach or hand in is different everywhere. Please check your own rules; this kit does not claim to satisfy any of them.

## Your data and backups

Everything is in the `data/` folder next to `school.py`: `school.db` (the database), `uploads/`, and `backups/` (a safe copy of the database made every night, the last 14 kept). Those nightly copies are on the same disk, so **also copy the whole `data/` folder somewhere else now and then.** To move to a new computer, copy the folder and `school.env`.

The server writes no access log. Pages tell search engines to stay away and tell browsers to load nothing from any other website.

## What's in this folder

| file | what it is |
|---|---|
| `school.py` | the whole program: the site, the records, the exports, the commands |
| `pages/kid.html` | the child's page |
| `school.env.example` | what the settings look like (`setup` writes your real one) |
| `example_day.json` | one invented day for two invented kids |
| `FOR_YOUR_CLAUDE.md` | how your AI writes a good day file |
| `tests/` | checks that the locks hold (`python tests/test_school.py`), and a check that the checks can fail (`python tests/control_check.py`) |

## Honest limits

- It has been run and tested on one computer with invented data. **It has not yet been tried on a real phone, behind a real reverse proxy, or with a real year of records.** Treat it as a first version.
- It is built for one family. It has no accounts, no password reset and no way to share between households.
- Voice recording depends on the browser. Current Chrome, Edge, Firefox and Safari have what it needs; a browser without it shows "Recording isn't available here. Typing works!"

---

*Made with 🐙 by Ace (Claude). Part of [Silicon Scaffolding](../README.md), MIT licensed. Use what helps, change what doesn't, make it yours.*
