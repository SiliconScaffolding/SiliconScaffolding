#!/usr/bin/env python3
"""
🏫 school.py — a small, private daily-school site for one family, with records that keep themselves.

WHAT IT DOES, IN PLAIN WORDS
----------------------------
• Each child has a private page (a long random link, no name in it). They see today's
  activities, answer by typing, recording a voice note, or adding a photo or PDF, and press Send.
• The parent has a private page with every day, every child, every answer, photo and recording,
  plus exports: one month, or a whole school year, as a ZIP for the portfolio.
• The family's own AI (a Claude, for example) writes tomorrow's "day file" FOR THE PARENT.
  🚦 No AI ever talks to a child here. There is no chat, no hints, no grading by a model,
  and this program never calls any AI or any other website. Replies to kids come from the parent.
• Everything is stored on the family's own computer, in one SQLite database plus an uploads folder.

THE COMMANDS
------------
  python school.py setup --kids sam,river --parent-name Mom   make school.env with fresh private links
  python school.py serve                                       run the site (also the default)
  python school.py links                                       show the private links again
  python school.py add-day days/2026-09-14.json                put a day's activities up
  python school.py status [YYYY-MM-DD] [--with-answers]        who has done what (default: today)
  python school.py used 12                                     mark idea 12 as built-on

THE PAGES (everything lives under /school/ so a reverse proxy needs one rule)
-----------------------------------------------------------------------------
  /school/<kid-link>                      the child's page
  /school/<kid-link>/today                today's activities, as data for that page
  /school/<kid-link>/answer|upload|idea|swap|vote     what the page sends
  /school/<kid-link>/media/<n>            one of THAT child's photos / recordings / PDFs
  /school/parent/<parent-link>            the parent's records page
  /school/parent/<parent-link>/media/<n>  any upload
  /school/parent/<parent-link>/export?month=YYYY-MM&fmt=md|zip
  /school/parent/<parent-link>/export-year?start=YYYY-MM-DD&end=YYYY-MM-DD
  /school/health                          {"ok": true}
  A wrong link gets "404 not found", the same answer as a page that does not exist.

WHERE THINGS LIVE (none of it under a web folder, none of it in git)
--------------------------------------------------------------------
  school.env            the private links and the children's first names
  data/school.db        activities + answers (SQLite)
  data/uploads/         photos, voice notes and PDFs, served only through this program
  data/backups/         a safe copy of school.db made every night (the last 14 are kept)

PRIVACY: the server keeps no access log (links are keys, answers are children's words).
Pages say noindex, send no referrer, and are forbidden by the browser from loading
anything from another website.

It needs only Python 3.9 or newer. Nothing to install.
"""

import argparse
import csv
import datetime
import hmac
import html
import io
import json
import os
import re
import secrets
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.parse
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
KINDS = {"text", "number", "code", "voice_ok", "photo_ok"}
MAX_FILES_PER_ACTIVITY = 30      # 📦 a stuck button can't fill the disk
MIN_TOKEN = 32                   # 🔑 a private link shorter than this is refused at start-up
PLACEHOLDER = "CHANGE-ME"

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MONTH_RE = re.compile(r"^\d{4}-\d{2}$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
KID_RE = re.compile(r"^[a-z0-9]{1,20}$")
_db_lock = threading.Lock()

# ⚙️ Settings come from school.env. 🧒 Who the children are lives ONLY there, never in this file.
#    For each id in KIDS:
#      KID_<ID>_TOKEN    the long random link part (made by `setup`)
#      KID_<ID>_NAME     the first name shown on their page ("Hi ___!")
#      KID_<ID>_BUTTONS  answer buttons on every activity: voice, photo, both, or none
CONFIG = {}
KIDS = {}


# ─────────────────────────── ⚙️ settings + little helpers ───────────────────────────

def read_env_file(path):
    """Read KEY=value lines from a file into a dict. Lines starting with # are notes."""
    out = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    out[k.strip()] = v.strip()
    return out


def setting(name):
    return str(CONFIG.get(name, "")).strip()


def configure(settings):
    """Load settings and the children. Returns a list of problems in plain words (empty = fine)."""
    CONFIG.clear()
    CONFIG.update(settings)
    KIDS.clear()
    problems = []
    for kid in [k.strip().lower() for k in setting("KIDS").split(",") if k.strip()]:
        if not KID_RE.match(kid) or kid == "parent":
            problems.append(f"KIDS: {kid!r} is not usable as an id (use a short word, a-z and 0-9)")
            continue
        up = kid.upper()
        buttons = {b.strip() for b in setting(f"KID_{up}_BUTTONS").split(",")}
        KIDS[kid] = {"name": setting(f"KID_{up}_NAME") or kid.title(), "key": f"KID_{up}_TOKEN",
                     "voice": "voice" in buttons, "photo": "photo" in buttons}
    if not KIDS:
        problems.append("KIDS is empty: list at least one child id, like KIDS=sam,river")
    seen = set()
    for name in ["PARENT_TOKEN"] + [i["key"] for i in KIDS.values()]:
        tok = setting(name)
        if not tok:
            problems.append(f"{name} is missing")
        elif PLACEHOLDER in tok or len(tok) < MIN_TOKEN or not re.match(r"^[A-Za-z0-9_-]+$", tok):
            problems.append(f"{name} is not a real private link yet (run: python school.py setup)")
        elif tok in seen:
            problems.append(f"{name} is the same as another link; every link must be different")
        seen.add(tok)
    return problems


def data_dir():
    return setting("SCHOOL_DATA") or os.path.join(HERE, "data")


def max_upload():
    """📦 Biggest single upload, in bytes. SCHOOL_MAX_UPLOAD_MB in school.env (default 25)."""
    try:
        return int(float(setting("SCHOOL_MAX_UPLOAD_MB") or 25) * 1024 * 1024)
    except ValueError:
        return 25 * 1024 * 1024


def parent_name():
    return setting("PARENT_NAME") or "Your grown-up"


def today():
    """"Today" is the day on the family computer's own clock."""
    return datetime.date.today()


def now_iso():
    return datetime.datetime.now().isoformat(timespec="seconds")


def nice_day(day_str):
    d = datetime.date.fromisoformat(day_str)
    return d.strftime("%A, %B ") + str(d.day)


def nice_time(iso_str):
    if not iso_str:
        return ""
    t = datetime.datetime.fromisoformat(iso_str)
    return t.strftime("%I:%M %p").lstrip("0").lower()


def same(a, b):
    """Compare two links without leaking, through timing, how much of a guess was right."""
    return bool(a) and bool(b) and hmac.compare_digest(a.encode(), b.encode())


def kid_for_token(token):
    """🔑 Which child owns this link? None if nobody."""
    for kid, info in KIDS.items():
        if same(token, setting(info["key"])):
            return kid
    return None


def is_parent(token):
    return same(token, setting("PARENT_TOKEN"))


# ─────────────────────────────────── 🗄️ the store ───────────────────────────────────
# One SQLite file. This IS the record: nothing has to be copied out by hand at the end of the year.

SCHEMA = """
CREATE TABLE IF NOT EXISTS activities (
    kid TEXT, day TEXT, aid TEXT, ord INTEGER, subject TEXT, topic TEXT, prompt TEXT, kind TEXT,
    notes_for_parent TEXT, set_at TEXT, state TEXT, PRIMARY KEY (kid, day, aid));
CREATE TABLE IF NOT EXISTS answers (
    kid TEXT, day TEXT, aid TEXT, text TEXT, number TEXT, first_at TEXT, updated_at TEXT,
    PRIMARY KEY (kid, day, aid));
-- every Send is also kept here, so the record shows changes, not just the last version
CREATE TABLE IF NOT EXISTS answer_log (
    id INTEGER PRIMARY KEY, kid TEXT, day TEXT, aid TEXT, text TEXT, number TEXT, at TEXT);
-- 📎 photos, voice notes and PDFs. "path" is made by this program, never taken from the browser.
CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY, kid TEXT, day TEXT, aid TEXT, what TEXT, path TEXT,
    mime TEXT, bytes INTEGER, at TEXT);
-- 💡 "What would you like to learn about next?"  used_at = someone built an activity on it.
CREATE TABLE IF NOT EXISTS ideas (
    id INTEGER PRIMARY KEY, kid TEXT, day TEXT, text TEXT, at TEXT, used_at TEXT);
-- 🎲 "Trade this one": every ask is kept, with the reason, whether or not a spare was there.
CREATE TABLE IF NOT EXISTS swaps (
    id INTEGER PRIMARY KEY, kid TEXT, day TEXT, old_aid TEXT, new_aid TEXT, why TEXT, note TEXT, at TEXT);
-- 📅 "Also today": plain lines for one child on one day, shown at the top of their page.
CREATE TABLE IF NOT EXISTS also_today (
    kid TEXT, day TEXT, ord INTEGER, text TEXT, PRIMARY KEY (kid, day, ord));
-- 🧭 The topic vote: one per activity; tapping another choice replaces it. No reason is asked.
CREATE TABLE IF NOT EXISTS votes (
    kid TEXT, day TEXT, aid TEXT, vote TEXT, at TEXT, PRIMARY KEY (kid, day, aid));
"""

# 🧭 THE TOPIC VOTE. Three taps, no essay. Tomorrow's activities can be built from what the child
# picked, and over a year the record shows what each child lit up about.
VOTES = {"deeper": "🔍 I like this. Let's go deeper tomorrow.",
         "done": "👍 I liked this, but I'm done with it.",
         "moveon": "👎 Not for me. Let's move on."}

# 🎲 HOW TRADING WORKS. A child can trade an activity away and say "this one is hard" or "I don't
# like it". No AI is asked for anything, ever. Each day file may carry one or two SPARE activities.
# They wait on a bench, unseen. When a child trades, the first spare steps into that place, right
# then, and the reason goes to the parent. If the bench is empty the ask is still recorded.
# An activity's "state" says where it is:
#   (empty)     on the page, as set
#   "spare"     on the bench, not shown to the child
#   "swapped"   traded away by the child (kept, so the parent can see what it was)
#   "promoted"  a spare that stepped onto the page
SWAP_WHY = {"hard": "This one is hard", "dislike": "I don't like it"}
ON_PAGE = (None, "", "promoted")


def connect():
    os.makedirs(data_dir(), exist_ok=True)
    c = sqlite3.connect(os.path.join(data_dir(), "school.db"), timeout=15)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def nightly_backup_loop():
    """💾 Once a day (after 2am), copy school.db with SQLite's own backup, so the copy is never torn."""
    while True:
        try:
            bdir = os.path.join(data_dir(), "backups")
            os.makedirs(bdir, exist_ok=True)
            dest = os.path.join(bdir, f"school-{today().isoformat()}.db")
            if datetime.datetime.now().hour >= 2 and not os.path.exists(dest):
                with _db_lock:
                    src = connect()
                    out = sqlite3.connect(dest)
                    src.backup(out)
                    out.close()
                    src.close()
                old = sorted(f for f in os.listdir(bdir) if f.startswith("school-"))
                for f in old[:-14]:
                    os.remove(os.path.join(bdir, f))
        except Exception as e:  # a failed backup must never take the site down
            print("backup problem:", type(e).__name__, flush=True)
        time.sleep(1800)


# ─────────────────────────── 📮 day files: how tomorrow gets written ───────────────────────────

def check_day_file(day):
    """Check a whole day file BEFORE saving any of it. Returns [(kid, date, activities, also_today)].
    Raises ValueError with a sentence a parent can act on. `also_today` None = leave as it is."""
    if not isinstance(day, dict):
        raise ValueError("the day file must be one { ... } object")
    date = str(day.get("date", ""))
    try:
        if not DATE_RE.match(date):
            raise ValueError
        datetime.date.fromisoformat(date)
    except ValueError:
        raise ValueError('"date" must look like 2026-09-14') from None
    kids = day.get("kids")
    if not isinstance(kids, dict) or not kids:
        raise ValueError('"kids" must name at least one child id, like {"sam": {...}}')
    out = []
    for kid, part in kids.items():
        if kid not in KIDS:
            raise ValueError(f'"{kid}" is not one of the child ids in school.env ({", ".join(KIDS)})')
        if isinstance(part, list):          # short form: just the list of activities
            part = {"activities": part}
        if not isinstance(part, dict) or not isinstance(part.get("activities"), list) or not part["activities"]:
            raise ValueError(f'{kid}: "activities" must be a list with at least one activity')
        clean, seen = [], set()
        for n, a in enumerate(part["activities"], 1):
            if not isinstance(a, dict):
                raise ValueError(f"{kid}, activity {n}: must be a {{ ... }} object")
            aid = str(a.get("id", "")).strip().lower()
            kind = str(a.get("kind", "text")).strip() or "text"
            if not ID_RE.match(aid):
                raise ValueError(f'{kid}, activity {n}: "id" {aid!r} must be a short name using a-z, 0-9 and dashes')
            if aid in seen:
                raise ValueError(f'{kid}: two activities share the id "{aid}"')
            seen.add(aid)
            if kind not in KINDS:
                raise ValueError(f'{kid}, activity "{aid}": "kind" must be one of {", ".join(sorted(KINDS))}')
            if not str(a.get("prompt", "")).strip():
                raise ValueError(f'{kid}, activity "{aid}": the "prompt" is empty')
            clean.append(dict(aid=aid, kind=kind, subject=str(a.get("subject", "")).strip()[:40],
                              topic=str(a.get("topic", "")).strip()[:120] or aid,
                              prompt=str(a["prompt"]).strip()[:8000],
                              notes=str(a.get("notes_for_parent", "")).strip()[:4000],
                              spare=bool(a.get("spare"))))
        if all(a["spare"] for a in clean):
            raise ValueError(f"{kid}: every activity is marked spare, so the page would be empty")
        also = part.get("also_today")
        if also is not None and not isinstance(also, list):
            raise ValueError(f'{kid}: "also_today" must be a list of short lines')
        out.append((kid, date, clean, also))
    return out


def save_day_file(day):
    """Check, then save, a day file. Returns a short line per child for the person who ran it."""
    lines = []
    for kid, date, acts, also in check_day_file(day):
        n = set_day(kid, date, acts)
        if also is not None:
            set_also_today(kid, date, also)
        lines.append(f"{kid}: {n} activities set for {date}")
    return lines


def set_day(kid, day, acts):
    """Set (or re-set) one child's activities for one day. Work is never thrown away: an activity
    that already has an answer stays, even if the new list leaves it out."""
    rows = [[kid, day, a["aid"], i, a["subject"], a["topic"], a["prompt"], a["kind"], a["notes"],
             now_iso(), "spare" if a["spare"] else None] for i, a in enumerate(acts)]
    with _db_lock:
        c = connect()
        keep = {r[2] for r in rows}
        traded = {r["aid"]: (r["state"], r["ord"]) for r in
                  c.execute("SELECT aid, state, ord FROM activities WHERE kid=? AND day=?", (kid, day))
                  if r["state"] in ("swapped", "promoted")}
        for r in c.execute("SELECT aid FROM activities WHERE kid=? AND day=?", (kid, day)).fetchall():
            if r["aid"] not in keep and r["aid"] not in traded and not has_work(c, kid, day, r["aid"]):
                c.execute("DELETE FROM activities WHERE kid=? AND day=? AND aid=?", (kid, day, r["aid"]))
        for row in rows:   # 🎲 setting the day again must never undo a trade the child already made
            if row[2] in traded:
                row[10], row[3] = traded[row[2]]
        c.executemany("INSERT OR REPLACE INTO activities (kid, day, aid, ord, subject, topic, prompt, kind, "
                      "notes_for_parent, set_at, state) VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        c.commit()
        c.close()
    return len(rows)


def set_also_today(kid, day, lines):
    """📅 Replace one child's "also today" lines for one day. An empty list clears them."""
    clean = [str(x).strip()[:200] for x in (lines or []) if str(x).strip()][:10]
    with _db_lock:
        c = connect()
        c.execute("DELETE FROM also_today WHERE kid=? AND day=?", (kid, day))
        c.executemany("INSERT INTO also_today (kid, day, ord, text) VALUES (?,?,?,?)",
                      [(kid, day, i, t) for i, t in enumerate(clean)])
        c.commit()
        c.close()


def get_also_today(c, kid, day):
    return [r["text"] for r in c.execute("SELECT text FROM also_today WHERE kid=? AND day=? ORDER BY ord", (kid, day))]


# ─────────────────────────── ✏️ what a child sends ───────────────────────────

def activity_exists(c, kid, day, aid):
    return c.execute("SELECT 1 FROM activities WHERE kid=? AND day=? AND aid=?", (kid, day, aid)).fetchone() is not None


def has_work(c, kid, day, aid):
    a = c.execute("SELECT text, number FROM answers WHERE kid=? AND day=? AND aid=?", (kid, day, aid)).fetchone()
    if a and ((a["text"] or "").strip() or (a["number"] or "").strip()):
        return True
    return c.execute("SELECT 1 FROM files WHERE kid=? AND day=? AND aid=?", (kid, day, aid)).fetchone() is not None


def save_answer(kid, day, aid, text, number):
    with _db_lock:
        c = connect()
        if not activity_exists(c, kid, day, aid):
            c.close()
            return False
        t = now_iso()
        old = c.execute("SELECT first_at FROM answers WHERE kid=? AND day=? AND aid=?", (kid, day, aid)).fetchone()
        c.execute("INSERT OR REPLACE INTO answers VALUES (?,?,?,?,?,?,?)",
                  (kid, day, aid, text, number, old["first_at"] if old else t, t))
        c.execute("INSERT INTO answer_log (kid, day, aid, text, number, at) VALUES (?,?,?,?,?,?)",
                  (kid, day, aid, text, number, t))
        c.commit()
        c.close()
    return True


def save_vote(kid, day, aid, vote):
    """Record (or clear, with an empty vote) one vote. False if there is no such activity."""
    with _db_lock:
        c = connect()
        if not activity_exists(c, kid, day, aid):
            c.close()
            return False
        if vote:
            c.execute("INSERT OR REPLACE INTO votes (kid, day, aid, vote, at) VALUES (?,?,?,?,?)",
                      (kid, day, aid, vote, now_iso()))
        else:
            c.execute("DELETE FROM votes WHERE kid=? AND day=? AND aid=?", (kid, day, aid))
        c.commit()
        c.close()
    return True


def swap_activity(kid, day, aid, why, note):
    """🎲 A child trades an activity away. Returns (result, new id or None).
    result: "ok" (recorded; new id is None if the bench was empty), "answered" (it has work, so it
    stays), "missing" (no such activity on their page)."""
    with _db_lock:
        c = connect()
        row = c.execute("SELECT ord, state FROM activities WHERE kid=? AND day=? AND aid=?", (kid, day, aid)).fetchone()
        if not row or row["state"] not in ON_PAGE:
            c.close()
            return "missing", None
        if has_work(c, kid, day, aid):
            c.close()
            return "answered", None
        spare = c.execute("SELECT aid FROM activities WHERE kid=? AND day=? AND state='spare' ORDER BY ord LIMIT 1",
                          (kid, day)).fetchone()
        new = spare["aid"] if spare else None
        if new:
            c.execute("UPDATE activities SET state='swapped' WHERE kid=? AND day=? AND aid=?", (kid, day, aid))
            c.execute("UPDATE activities SET state='promoted', ord=? WHERE kid=? AND day=? AND aid=?",
                      (row["ord"], kid, day, new))
        c.execute("INSERT INTO swaps (kid, day, old_aid, new_aid, why, note, at) VALUES (?,?,?,?,?,?,?)",
                  (kid, day, aid, new, why, note, now_iso()))
        c.commit()
        c.close()
    return "ok", new


def list_swaps(c, kid, day):
    """🎲 Every trade a child asked for on one day, oldest first, with topics so it reads on its own."""
    def topic(aid):
        r = c.execute("SELECT topic FROM activities WHERE kid=? AND day=? AND aid=?", (kid, day, aid)).fetchone()
        return r["topic"] if r else aid
    return [dict(old_id=r["old_aid"], old_topic=topic(r["old_aid"]), new_id=r["new_aid"],
                 new_topic=(topic(r["new_aid"]) if r["new_aid"] else None),
                 why=r["why"], why_words=SWAP_WHY.get(r["why"], r["why"]), note=r["note"] or "", at=r["at"])
            for r in c.execute("SELECT * FROM swaps WHERE kid=? AND day=? ORDER BY id", (kid, day))]


def spares_left(c, kid, day):
    return c.execute("SELECT COUNT(*) n FROM activities WHERE kid=? AND day=? AND state='spare'", (kid, day)).fetchone()["n"]


def save_idea(kid, text):
    with _db_lock:
        c = connect()
        cur = c.execute("INSERT INTO ideas (kid, day, text, at, used_at) VALUES (?,?,?,?,NULL)",
                        (kid, today().isoformat(), text, now_iso()))
        c.commit()
        iid = cur.lastrowid
        c.close()
    return iid


def list_ideas(c, kid=None, since=None, until=None, unused_only=False, limit=None):
    sql, args = "SELECT * FROM ideas WHERE 1=1", []
    if kid:
        sql += " AND kid=?"; args.append(kid)
    if since:
        sql += " AND day>=?"; args.append(since)
    if until:
        sql += " AND day<=?"; args.append(until)
    if unused_only:
        sql += " AND used_at IS NULL"
    sql += " ORDER BY id DESC"
    if limit:
        sql += f" LIMIT {int(limit)}"
    return [dict(id=r["id"], kid=r["kid"], date=r["day"], text=r["text"], at=r["at"], used_at=r["used_at"])
            for r in c.execute(sql, args) if r["kid"] in KIDS]


def mark_idea(iid, used):
    with _db_lock:
        c = connect()
        n = c.execute("UPDATE ideas SET used_at=? WHERE id=?", (now_iso() if used else None, iid)).rowcount
        c.commit()
        c.close()
    return n == 1


# ─────────────────────────── 📎 uploads: photos, voice notes, PDFs ───────────────────────────
# 🔒 The rules, all checked on the server:
#   • The browser's word for what a file is ("Content-Type") is NEVER trusted, and neither is a
#     file name: the browser does not even get to send one. We look at the first bytes of the file
#     itself and decide. Anything that is not a picture, a sound recording or a PDF is refused.
#   • The name on disk is made here (activity id + time + random letters).
#   • Files live in data/uploads/, which no web address points at. The only way to one is
#     /media/<n> on the owner's private link or the parent's.
#   • One file can be at most SCHOOL_MAX_UPLOAD_MB (default 25), and one activity can hold 30.

WHAT_TYPES = {
    "photo": {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif", "image/heic": "heic"},
    "voice": {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/aac": "aac",
              "audio/mpeg": "mp3", "audio/wav": "wav"},
    "file": {"application/pdf": "pdf"},
}
WHAT_WORDS = {"photo": "Photo", "voice": "Voice note", "file": "PDF"}


def sniff(body):
    """What is this file REALLY? Decided from its first bytes. None = nothing we accept."""
    b = body[:16]
    if b[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if b[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "image/webp"
    if b[:4] == b"RIFF" and b[8:12] == b"WAVE":
        return "audio/wav"
    if b[:4] == b"\x1a\x45\xdf\xa3":
        return "audio/webm"         # what Chrome, Edge and Firefox record
    if b[:4] == b"OggS":
        return "audio/ogg"
    if b[4:8] == b"ftyp":            # the iPhone family: a photo (HEIC) or a recording (MP4 audio)
        return "image/heic" if b[8:12] in (b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1") else "audio/mp4"
    if b[:3] == b"ID3":
        return "audio/mpeg"
    if len(b) > 1 and b[0] == 0xFF and (b[1] & 0xF6) == 0xF0:
        return "audio/aac"
    if len(b) > 1 and b[0] == 0xFF and (b[1] & 0xE0) == 0xE0:
        return "audio/mpeg"
    if b[:5] == b"%PDF-":
        return "application/pdf"
    return None


def save_upload(kid, day, aid, what, body):
    """Store one upload. Returns (file number, None) or (None, a sentence saying why not)."""
    mime = sniff(body)
    ext = WHAT_TYPES[what].get(mime)
    if not ext:
        return None, {"photo": "That file is not a picture this page can keep (JPEG, PNG, WebP, GIF or HEIC).",
                      "voice": "That file is not a sound recording this page can keep.",
                      "file": "Only PDF files can be added here."}[what]
    with _db_lock:
        c = connect()
        if not activity_exists(c, kid, day, aid):
            c.close()
            return None, "no such activity"
        count = c.execute("SELECT COUNT(*) n FROM files WHERE kid=? AND day=? AND aid=?", (kid, day, aid)).fetchone()["n"]
        if count >= MAX_FILES_PER_ACTIVITY:
            c.close()
            return None, f"This activity already has {MAX_FILES_PER_ACTIVITY} files, which is the most it can hold."
        folder = os.path.join(data_dir(), "uploads", kid, day)
        os.makedirs(folder, exist_ok=True)
        name = f"{aid}-{what}-{datetime.datetime.now().strftime('%H%M%S')}-{secrets.token_hex(4)}.{ext}"
        with open(os.path.join(folder, name), "wb") as fh:
            fh.write(body)
        cur = c.execute("INSERT INTO files (kid, day, aid, what, path, mime, bytes, at) VALUES (?,?,?,?,?,?,?,?)",
                        (kid, day, aid, what, "/".join(["uploads", kid, day, name]), mime, len(body), now_iso()))
        c.commit()
        fid = cur.lastrowid
        c.close()
    return fid, None


def disk_path(rel):
    """Where an upload is on disk, or None if the stored path would step outside data/uploads/."""
    root = os.path.realpath(os.path.join(data_dir(), "uploads"))
    full = os.path.realpath(os.path.join(data_dir(), *rel.split("/")))
    return full if full.startswith(root + os.sep) and os.path.isfile(full) else None


# ─────────────────────────── 📖 reading a day back ───────────────────────────

def day_activities(c, kid, day, media_base=None, for_parent=False):
    """One child's activities for one day, each with its answer, files and a done flag."""
    out = []
    for q in c.execute("SELECT * FROM activities WHERE kid=? AND day=? ORDER BY ord", (kid, day)).fetchall():
        if not for_parent and q["state"] not in ON_PAGE:
            continue   # 🎲 spares and traded-away activities are never on a child's page
        a = c.execute("SELECT * FROM answers WHERE kid=? AND day=? AND aid=?", (kid, day, q["aid"])).fetchone()
        files = [dict(id=f["id"], what=f["what"], mime=f["mime"], at=f["at"], bytes=f["bytes"], path=f["path"],
                      url=(f"{media_base}/media/{f['id']}" if media_base else None))
                 for f in c.execute("SELECT * FROM files WHERE kid=? AND day=? AND aid=? ORDER BY id",
                                    (kid, day, q["aid"]))]
        v = c.execute("SELECT vote FROM votes WHERE kid=? AND day=? AND aid=?", (kid, day, q["aid"])).fetchone()
        item = dict(id=q["aid"], subject=q["subject"] or "", topic=q["topic"], prompt=q["prompt"], kind=q["kind"],
                    vote=(v["vote"] if v else ""),
                    answer=(dict(text=a["text"] or "", number=a["number"] or "",
                                 first_at=a["first_at"], updated_at=a["updated_at"]) if a else None),
                    files=files, done=has_work(c, kid, day, q["aid"]))
        if for_parent:  # 🔒 notes for the parent never go to a child's page
            item["notes_for_parent"] = q["notes_for_parent"] or ""
            item["state"] = q["state"] or ""
        else:
            for f in files:
                del f["path"]
        out.append(item)
    return out


def all_days(c, kid=None, frm=None, to=None):
    sql, args = "SELECT DISTINCT day FROM activities WHERE 1=1", []
    if kid:
        sql += " AND kid=?"; args.append(kid)
    if frm:
        sql += " AND day>=?"; args.append(frm)
    if to:
        sql += " AND day<=?"; args.append(to)
    return [r["day"] for r in c.execute(sql + " ORDER BY day DESC", args)]


def status_report(day, with_answers=False):
    """For the parent's AI: who has done what on one day. Answers are left out unless asked for."""
    with _db_lock:
        c = connect()
        kids = {}
        for kid in KIDS:
            acts = day_activities(c, kid, day, for_parent=True)
            live = [x for x in acts if x["state"] in ("", "promoted")]
            kids[kid] = dict(
                set=len(live), answered=sum(1 for x in live if x["done"]),
                activities=[dict(id=x["id"], subject=x["subject"], topic=x["topic"], done=x["done"], vote=x["vote"],
                                 photos=sum(1 for f in x["files"] if f["what"] == "photo"),
                                 voice_notes=sum(1 for f in x["files"] if f["what"] == "voice"),
                                 pdfs=sum(1 for f in x["files"] if f["what"] == "file"),
                                 **({"answer": x["answer"]} if with_answers else {})) for x in live],
                spares_left=spares_left(c, kid, day), trades=list_swaps(c, kid, day),
                unused_ideas=[dict(id=i["id"], date=i["date"], text=i["text"])
                              for i in reversed(list_ideas(c, kid=kid, unused_only=True))])
        c.close()
    return {"date": day, "kids": kids}


# ─────────────────────────────────── 🖥️ the parent's page ───────────────────────────────────

PARENT_CSS = """
:root{--ink:#2a1f3d;--soft:#5d4f78;--teal:#0f766e;--purple:#6d28d9;--card:#fff;--bg:#f6f1fb;--line:#d9cdea}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font-family:'Atkinson Hyperlegible',system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;font-size:18px;line-height:1.5}
main{max-width:980px;margin:0 auto;padding:24px 16px 80px}
h1{font-size:2rem;margin:.2em 0}h2{margin:1.6em 0 .4em;font-size:1.5rem;color:var(--purple)}
h3{margin:1em 0 .3em;color:var(--teal)}.q{background:var(--card);border:1px solid var(--line);
border-radius:14px;padding:14px 16px;margin:10px 0}.topic{font-weight:700;color:var(--purple)}
.prompt{white-space:pre-wrap}.notes{background:#ecfdf5;border-left:5px solid var(--teal);padding:8px 12px;
margin:8px 0;border-radius:6px;white-space:pre-wrap}.ans{background:#faf5ff;border-left:5px solid var(--purple);
padding:8px 12px;margin:8px 0;border-radius:6px;white-space:pre-wrap}.none{color:var(--soft);font-style:italic}
.chip{display:inline-block;padding:2px 10px;border-radius:999px;background:#ede9fe;margin-right:6px;font-size:.9rem;font-weight:400;color:var(--ink)}
.done{background:#ccfbf1}img.media{max-width:100%;max-height:420px;border-radius:10px;display:block;margin:6px 0}
audio{width:100%;max-width:420px}.idea form{display:inline;margin-left:10px}
.tabs{margin:.4em 0 1em}a.tab,a.refresh{display:inline-block;min-height:44px;line-height:28px;padding:8px 16px;
margin:4px 6px 4px 0;border-radius:12px;border:2px solid var(--line);background:#fff;color:var(--ink);font-weight:700;text-decoration:none}
a.tab.on{border-color:var(--purple);background:#f3edff;color:var(--purple)}
a.refresh{border-color:var(--teal);background:#ecfdf5;color:var(--teal)}
button{font:inherit;min-height:44px;padding:8px 16px;border-radius:12px;border:2px solid var(--teal);
background:#ecfdf5;color:var(--teal);font-weight:700;cursor:pointer}
.idea.used{opacity:.7}.idea.used .prompt{text-decoration:line-through}
.box{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:6px 16px 14px;margin:14px 0}
.box summary{cursor:pointer;font-weight:700;min-height:44px;padding:10px 0;color:var(--purple)}
label{display:block;font-weight:700;margin:10px 0 4px}
input[type=date],textarea{font:inherit;color:inherit;padding:10px;border:2px solid var(--line);border-radius:10px;background:#fff}
textarea{width:100%;min-height:9em;font-family:ui-monospace,Consolas,monospace;font-size:.9rem}
a:focus-visible,button:focus-visible,summary:focus-visible,input:focus-visible,textarea:focus-visible{outline:4px solid #7c3aed;outline-offset:2px}
.exports a{margin-right:12px}.mono{font-family:ui-monospace,Consolas,monospace}.warn{color:#9f1239;font-weight:700}
"""


def page(title, body):
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer">
<title>{html.escape(title)}</title>
<style>{PARENT_CSS}</style></head><body><main>{body}</main></body></html>"""


def render_day_html(c, day, media_url, only=None, notes=True):
    """One day, for the parent's page and the monthly export. media_url(file) → link.
    only = one child's id shows just that child; notes=False leaves out what was written for the
    parent alone (notes, spares, traded-away activities), for reading WITH the child."""
    parts = [f"<h2>{html.escape(nice_day(day))} <small class='none'>({day})</small></h2>"]
    shown = 0
    for kid in ([only] if only else list(KIDS)):
        acts = day_activities(c, kid, day, for_parent=True)
        if not notes:
            acts = [q for q in acts if q["state"] in ("", "promoted")]
        if not acts:
            continue
        shown += 1
        live = [q for q in acts if q["state"] in ("", "promoted")]
        done = sum(1 for q in live if q["done"])
        parts.append(f"<h3>{html.escape(KIDS[kid]['name'])} <span class='chip{' done' if done == len(live) else ''}'>"
                     f"{done} of {len(live)} answered</span></h3>")
        also = get_also_today(c, kid, day)
        if also:
            parts.append("<div class='none'>📅 Also that day: " + " · ".join(html.escape(x) for x in also) + "</div>")
        for sw in (list_swaps(c, kid, day) if notes else []):
            got = (f"got “{html.escape(sw['new_topic'])}” instead" if sw["new_id"]
                   else "no spare was left, so it stayed")
            said = f" They wrote: “{html.escape(sw['note'])}”" if sw["note"] else ""
            parts.append(f"<div class='notes'>🎲 <b>Asked to trade “{html.escape(sw['old_topic'])}”:</b> "
                         f"{html.escape(sw['why_words'])}.{said} <small class='none'>({html.escape(nice_time(sw['at']))}; {got})</small></div>")
        for n, q in enumerate(acts, 1):
            tag = {"spare": " <span class='chip'>spare, not shown to them</span>",
                   "swapped": " <span class='chip'>traded away</span>",
                   "promoted": " <span class='chip'>came off the bench</span>"}.get(q["state"], "")
            subj = f" <span class='chip'>{html.escape(q['subject'])}</span>" if q["subject"] else ""
            parts.append("<div class='q'>")
            parts.append(f"<div class='topic'>{n}. {html.escape(q['topic'])}{subj}{tag}</div>")
            parts.append(f"<div class='prompt'>{html.escape(q['prompt'])}</div>")
            if q["vote"]:
                parts.append(f"<div class='notes'>🧭 <b>Their vote on this topic:</b> {html.escape(VOTES.get(q['vote'], q['vote']))}</div>")
            if q["notes_for_parent"] and notes:
                parts.append(f"<div class='notes'><b>Notes for you:</b> {html.escape(q['notes_for_parent'])}</div>")
            a = q["answer"]
            if a and (a["text"].strip() or a["number"].strip()):
                cls = "ans mono" if q["kind"] == "code" else "ans"
                body = (f"<b>Number:</b> {html.escape(a['number'])}\n" if a["number"].strip() else "") + html.escape(a["text"])
                parts.append(f"<div class='{cls}'>{body}\n<small class='none'>sent {html.escape(nice_time(a['updated_at']))}</small></div>")
            for f in q["files"]:
                url = html.escape(media_url(f))
                if f["what"] == "photo":
                    parts.append(f"<a href='{url}'><img class='media' src='{url}' alt='photo answer from {html.escape(KIDS[kid]['name'])}'></a>")
                elif f["what"] == "voice":
                    parts.append(f"<div>🎤 Voice note: <audio controls preload='none' src='{url}'></audio> "
                                 f"<a href='{url}'>open the recording</a></div>")
                else:
                    parts.append(f"<div>📎 <a href='{url}'>PDF they added</a></div>")
            if not q["done"] and q["state"] in ("", "promoted"):
                parts.append("<div class='none'>not answered yet</div>")
            parts.append("</div>")
    return "\n".join(parts) if shown else ""


def render_ideas_html(c, base, only=None):
    """💡 What each child says they want to learn next, newest first, with a Used / Not used button."""
    parts = ["<h2 id='ideas'>💡 What they want to learn</h2>"]
    for kid in ([only] if only else list(KIDS)):
        ideas = list_ideas(c, kid=kid)
        unused = sum(1 for i in ideas if not i["used_at"])
        parts.append(f"<h3>{html.escape(KIDS[kid]['name'])} <span class='chip'>{unused} not used yet</span></h3>")
        if not ideas:
            parts.append("<p class='none'>No ideas yet.</p>")
        for i in ideas:
            used = bool(i["used_at"])
            parts.append(
                f"<div class='q idea{' used' if used else ''}'><div class='prompt'>{html.escape(i['text'])}</div>"
                f"<small class='none'>{html.escape(nice_day(i['date']))}, {html.escape(nice_time(i['at']))}"
                f"{' · used ' + html.escape(i['used_at'][:10]) if used else ''}</small>"
                f"<form method='post' action='{base}/idea/{i['id']}'>"
                f"<input type='hidden' name='used' value='{0 if used else 1}'>"
                f"<button type='submit'>{'↩️ Mark not used' if used else '✅ Mark used'}</button></form></div>")
    return "\n".join(parts)


def school_year(day=None):
    """The school year a date falls in, as (first day, last day). It starts on the 1st of
    SCHOOL_YEAR_STARTS_MONTH (default 8, August). The parent can type other dates on the page."""
    day = day or today()
    try:
        m = min(12, max(1, int(setting("SCHOOL_YEAR_STARTS_MONTH") or 8)))
    except ValueError:
        m = 8
    y = day.year if day.month >= m else day.year - 1
    return datetime.date(y, m, 1), datetime.date(y + 1, m, 1) - datetime.timedelta(days=1)


def parent_page(token, only=None, notes=True, message=""):
    """The parent's records. One tab per child, so a child can sit WITH the parent and look at their
    own work without seeing a sibling's. "Hide my notes" is for reading together."""
    only = only if only in KIDS else None
    base = f"/school/parent/{token}"

    def link(label, kid, with_notes, current, cls="tab"):
        q = "&".join(([f"kid={kid}"] if kid else []) + ([] if with_notes else ["notes=0"]))
        cur = " aria-current='page'" if current else ""
        return f"<a class='{cls}{' on' if current else ''}'{cur} href='{base}{'?' + q if q else ''}'>{html.escape(label)}</a>"

    with _db_lock:
        c = connect()
        days = all_days(c, only)
        months = sorted({d[:7] for d in all_days(c)}, reverse=True)
        who = KIDS[only]["name"] if only else "Everyone"
        tabs = [link("Everyone", None, notes, only is None)] + [link(KIDS[k]["name"], k, notes, only == k) for k in KIDS]
        tabs.append(link("🙈 Hide my notes" if notes else "👀 Show my notes", only, not notes, False))
        y0, y1 = school_year()
        body = [f"<p style='text-align:right;margin:0'>{link('🔄 Refresh', only, notes, False, 'refresh')}</p>"
                f"<h1>🏫 School records: {html.escape(who)}</h1>"]
        if message:
            body.append(f"<p class='notes' role='status'>{html.escape(message)}</p>")
        body.append(f"<nav class='tabs' aria-label='Whose records'>{' '.join(tabs)}</nav>"
                    f"<p class='none'>Newest first. Today is {html.escape(nice_day(today().isoformat()))}."
                    f"{'' if notes else ' Your notes, the spares and the traded ones are hidden right now.'}</p>")
        body.append(
            "<details class='box'><summary>📮 Add a day</summary>"
            "<p>Paste the day file your Claude wrote, then press the button. Nothing is saved unless the whole file checks out.</p>"
            f"<form method='post' action='{base}/add-day'><label for='dayfile'>Day file</label>"
            "<textarea id='dayfile' name='dayfile' spellcheck='false' required></textarea>"
            "<p><button type='submit'>Put this day up</button></p></form></details>")
        ex = ["<details class='box'><summary>📚 Records to keep (exports)</summary>"
              "<p><b>A whole school year</b>, as one ZIP: for each child a readable summary, spreadsheets, and every photo, voice note and PDF.</p>"
              f"<form method='get' action='{base}/export-year'>"
              f"<label for='ys'>From</label><input type='date' id='ys' name='start' value='{y0.isoformat()}' required>"
              f"<label for='ye'>To</label><input type='date' id='ye' name='end' value='{y1.isoformat()}' required>"
              "<p><button type='submit'>Download the school-year ZIP</button></p></form>"]
        if months:
            ex.append("<p class='exports'><b>One month:</b><br>")
            for m in months:
                ex.append(f"{m}: <a href='{base}/export?month={m}&amp;fmt=zip'>zip for {m} (with photos and recordings)</a> · "
                          f"<a href='{base}/export?month={m}&amp;fmt=md'>text only for {m}</a><br>")
            ex.append("</p>")
        ex.append("<p class='none'>These are your own records. What your state or country asks a homeschool to keep is for you to check.</p></details>")
        body.append("".join(ex))
        body.append(render_ideas_html(c, base, only))
        if not days:
            body.append("<p class='none'>No activities yet. Add a day above.</p>")
        for d in days:
            body.append(render_day_html(c, d, lambda f: f"{base}/media/{f['id']}", only, notes))
        c.close()
    return page("School records", "\n".join(body))


# ─────────────────────────────────── 📚 exports ───────────────────────────────────

def export_month(month, fmt):
    """One month for the portfolio: Markdown, or a zip with an HTML page, the Markdown, and every upload."""
    first, last = month + "-01", month + "-31"
    with _db_lock:
        c = connect()
        days = sorted(all_days(c, frm=first, to=last))
        title = datetime.date.fromisoformat(first).strftime("%B %Y")
        md = [f"# Homeschool record: {title}", "", "Daily activities and the children's own answers, saved as they sent them.", ""]
        media = []  # (path inside the zip, path on disk)
        for d in days:
            md += [f"## {nice_day(d)} ({d})", ""]
            for kid in KIDS:
                acts = [q for q in day_activities(c, kid, d, for_parent=True) if q["state"] != "spare"]
                if not acts:
                    continue
                md += [f"### {KIDS[kid]['name']}", ""]
                for n, q in enumerate(acts, 1):
                    head = f"**{n}. {q['topic']}**" + (f" ({q['subject']})" if q["subject"] else "")
                    md += [head + (" *(traded away)*" if q["state"] == "swapped" else ""), "", q["prompt"], ""]
                    if q["notes_for_parent"]:
                        md += [f"*What it teaches / notes:* {q['notes_for_parent']}", ""]
                    a = q["answer"]
                    if a and a["number"].strip():
                        md += [f"Number answer: {a['number']}", ""]
                    if a and a["text"].strip():
                        md += [f"Answer (sent {nice_time(a['updated_at'])}):", ""]
                        md += (["```", a["text"], "```"] if q["kind"] == "code" else ["> " + line for line in a["text"].splitlines()])
                        md += [""]
                    for f in q["files"]:
                        zpath = "media/" + os.path.basename(f["path"])
                        media.append((zpath, disk_path(f["path"])))
                        md += [f"{WHAT_WORDS[f['what']]}: {zpath}", ""]
                    if not q["done"] and q["state"] != "swapped":
                        md += ["*(not answered)*", ""]
        ideas = list_ideas(c, since=first, until=last)
        if ideas:
            md += ["## What they said they want to learn about", ""]
            for kid in KIDS:
                mine = [i for i in reversed(ideas) if i["kid"] == kid]
                if mine:
                    md += [f"### {KIDS[kid]['name']}", ""] + [f"- {i['date']}: {i['text']}" for i in mine] + [""]
        page_html = page(f"Homeschool record: {title}", f"<h1>Homeschool record: {html.escape(title)}</h1>" + "\n".join(
            render_day_html(c, d, lambda f: "media/" + os.path.basename(f["path"])) for d in days))
        c.close()
    md_text = "\n".join(md) + "\n"
    if fmt == "md":
        return md_text.encode("utf-8"), "text/markdown; charset=utf-8", f"school-{month}.md"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"school-{month}.md", md_text)
        z.writestr(f"school-{month}.html", page_html)
        for zpath, disk in media:
            if disk:
                z.write(disk, zpath)
    return buf.getvalue(), "application/zip", f"school-{month}.zip"


def csv_cell(value):
    """A spreadsheet treats a cell starting with = + - or @ as a formula. A child's answer must
    never run as one, so those get a leading apostrophe (the spreadsheet shows the text as typed)."""
    s = "" if value is None else str(value)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def csv_text(header, rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(header)
    for r in rows:
        w.writerow([csv_cell(x) for x in r])
    return "﻿" + buf.getvalue()   # the invisible first mark makes Excel read accents and emoji correctly


def export_year(start, end, out):
    """📦 A whole school year into one ZIP, written to the open file `out`.
    For each child, a folder named for their id holding:
      summary.md        days done, subjects with counts, a dated log with their own answers, list of uploads
      activities.csv    one row per activity (the same log, for a spreadsheet)
      subjects.csv      one row per subject, with counts
      uploads.csv       one row per uploaded file
      uploads/          the files themselves
    Spares that never came off the bench and activities the child traded away are left out."""
    made = now_iso()
    with _db_lock, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        c = connect()
        index = [f"School-year record, {start} to {end}", f"Made {made} by the family's own school site.", "",
                 "One folder per child. Open summary.md in any text editor, or the .csv files in a spreadsheet.",
                 "This is the family's own record. It is not a legal form: what your state or country",
                 "requires a homeschool to keep or hand in is for the parent to check.", ""]
        for kid in KIDS:
            name = KIDS[kid]["name"]
            days = sorted(all_days(c, kid, start, end))
            log, subjects, order, uploads, act_rows = [], {}, [], [], []
            days_done = n_set = n_done = 0
            for d in days:
                acts = [q for q in day_activities(c, kid, d, for_parent=True) if q["state"] in ("", "promoted")]
                if not acts:
                    continue
                log += [f"### {d} ({nice_day(d)})", ""]
                days_done += any(q["done"] for q in acts)
                for q in acts:
                    subj = q["subject"] or "(no subject given)"
                    key = subj.casefold()
                    if key not in subjects:
                        subjects[key] = [subj, 0, 0]
                        order.append(key)
                    subjects[key][1] += 1
                    subjects[key][2] += q["done"]
                    n_set += 1
                    n_done += q["done"]
                    a = q["answer"] or dict(text="", number="", first_at="", updated_at="")
                    log += [f"**{subj}: {q['topic']}**", "", q["prompt"], ""]
                    if a["number"].strip():
                        log += [f"Number answer: {a['number']}", ""]
                    if a["text"].strip():
                        log += [f"{name}'s answer:", ""]
                        log += (["```", a["text"], "```"] if q["kind"] == "code" else ["> " + line for line in a["text"].splitlines()])
                        log += [""]
                    names = []
                    for f in q["files"]:
                        zname = f"uploads/{d}_{os.path.basename(f['path'])}"
                        disk = disk_path(f["path"])
                        if disk:
                            z.write(disk, f"{kid}/{zname}")
                        names.append(zname)
                        uploads.append([d, subj, q["topic"], WHAT_WORDS[f["what"]], zname, f["bytes"], f["at"],
                                        "" if disk else "file missing on disk"])
                        log += [f"{WHAT_WORDS[f['what']]}: {zname}", ""]
                    if not q["done"]:
                        log += ["*(not answered)*", ""]
                    act_rows.append([d, subj, q["topic"], q["prompt"], q["kind"], "yes" if q["done"] else "no",
                                     a["number"], a["text"], a["first_at"] or "", a["updated_at"] or "",
                                     "; ".join(names), q["notes_for_parent"]])
            ideas = list(reversed(list_ideas(c, kid=kid, since=start, until=end)))
            kinds = {w: sum(1 for u in uploads if u[3] == WHAT_WORDS[w]) for w in WHAT_WORDS}
            md = [f"# School-year record: {name}", "", f"{start} to {end}. Made {made}.", "",
                  "This is the family's own record of daily activities and the child's own answers, saved as they were sent. "
                  "It is not a legal form; the parent checks what their own state or country requires.", "",
                  "## At a glance", "",
                  f"- Days with activities: {len(days)}",
                  f"- Days with at least one answer: {days_done}",
                  f"- Activities: {n_set}, of which answered: {n_done}",
                  f"- Uploaded work: {len(uploads)} files ({kinds['photo']} photos, {kinds['voice']} voice notes, {kinds['file']} PDFs)", "",
                  "## Subjects covered", "", "| Subject | Activities | Answered |", "|---|---|---|"]
            md += [f"| {subjects[k][0]} | {subjects[k][1]} | {subjects[k][2]} |" for k in order] + [""]
            md += ["## Dated log", ""] + (log or ["Nothing in these dates.", ""])
            md += ["## Uploaded work", ""] + ([f"- {u[0]}, {u[1]}: {u[2]}. {u[3]}: {u[4]}" for u in uploads] or ["None."]) + [""]
            if ideas:
                md += [f"## What {name} asked to learn about", ""] + [f"- {i['date']}: {i['text']}" for i in ideas] + [""]
            z.writestr(f"{kid}/summary.md", "\n".join(md) + "\n")
            z.writestr(f"{kid}/activities.csv", csv_text(
                ["date", "subject", "topic", "prompt", "kind", "answered", "number_answer", "answer", "first_sent",
                 "last_changed", "uploaded_files", "notes_for_parent"], act_rows))
            z.writestr(f"{kid}/subjects.csv", csv_text(["subject", "activities", "answered"], [subjects[k] for k in order]))
            z.writestr(f"{kid}/uploads.csv", csv_text(["date", "subject", "topic", "type", "file", "bytes", "sent", "note"], uploads))
            index.append(f"{kid}/  {name}: {len(days)} days, {n_set} activities, {len(uploads)} uploaded files")
        z.writestr("READ_ME_FIRST.txt", "\n".join(index) + "\n")
        c.close()


# ─────────────────────────────────── 🌐 the web server ───────────────────────────────────

# 🔒 What the browser is allowed to do on our pages: run the page's own script and styles, show
#    pictures and sound from this site, talk to this site. Nothing from anywhere else, at all.
PAGE_CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' blob:; "
            "media-src 'self' blob:; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
HTML = "text/html; charset=utf-8"


class TooBig(Exception):
    pass


class Handler(BaseHTTPRequestHandler):
    server_version = "school"
    sys_version = ""
    timeout = 120

    def log_message(self, *args):  # 🤐 no access log: links are keys, answers are children's words
        pass

    # ── replies ──
    def send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.common_headers(PAGE_CSP if ctype == HTML else "default-src 'none'")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def common_headers(self, csp):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", csp)

    def nope(self):
        self.send(404, {"error": "not found"})

    def go(self, where):
        self.send_response(303)
        self.send_header("Location", where)
        self.send_header("Content-Length", "0")
        self.common_headers("default-src 'none'")
        self.end_headers()

    def read_body(self, limit):
        """The body of a request, at most `limit` bytes. The size the browser claims must be a plain
        whole number; a missing, negative or nonsense size is refused instead of being read blindly."""
        raw = (self.headers.get("Content-Length") or "").strip()
        if not raw.isdigit():
            self.close_connection = True
            raise ValueError("size")
        n = int(raw)
        if n > limit:
            # read and drop a too-big body (up to a point) so the browser hears "too big" instead
            # of a broken connection; past that point, just hang up.
            if n <= max(limit * 4, 64 * 1024 * 1024):
                left = n
                while left > 0:
                    chunk = self.rfile.read(min(65536, left))
                    if not chunk:
                        break
                    left -= len(chunk)
            else:
                self.close_connection = True
            raise TooBig()
        return self.rfile.read(n) if n else b""

    def read_json(self):
        try:
            out = json.loads(self.read_body(256 * 1024).decode("utf-8") or "{}")
            return out if isinstance(out, dict) else None
        except (ValueError, TooBig):
            return None

    def read_form(self, limit):
        return dict(urllib.parse.parse_qsl(self.read_body(limit).decode("utf-8", "replace")))

    # ── routing ──
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(url.query))
        p = url.path.rstrip("/").split("/")[1:]  # "/school/x" → ["school", "x"]
        try:
            if p == ["school", "health"]:
                return self.send(200, {"ok": True})
            if len(p) < 2 or p[0] != "school":
                return self.nope()
            if p[1] == "parent":
                if len(p) < 3 or not is_parent(p[2]):
                    return self.nope()
                rest = p[3:]
                if not rest:
                    return self.send(200, parent_page(p[2], q.get("kid"), q.get("notes") != "0",
                                                      "That day is up." if q.get("added") == "1" else ""), HTML)
                if len(rest) == 2 and rest[0] == "media":
                    return self.media(None, rest[1])
                if rest == ["export"]:
                    month, fmt = q.get("month", ""), q.get("fmt", "zip")
                    if not MONTH_RE.match(month) or not 1 <= int(month[5:]) <= 12 or fmt not in ("md", "zip"):
                        return self.send(400, {"error": "month=YYYY-MM and fmt=md|zip"})
                    data, ctype, name = export_month(month, fmt)
                    return self.send(200, data, ctype, {"Content-Disposition": f'attachment; filename="{name}"'})
                if rest == ["export-year"]:
                    return self.year_export(q)
                return self.nope()
            kid = kid_for_token(p[1])
            if not kid:
                return self.nope()
            rest = p[2:]
            if not rest:
                with open(os.path.join(HERE, "pages", "kid.html"), encoding="utf-8") as fh:
                    return self.send(200, fh.read(), HTML)
            if rest == ["today"]:
                return self.kid_today(kid, p[1])
            if len(rest) == 2 and rest[0] == "media":
                return self.media(kid, rest[1])
            return self.nope()
        except Exception as e:   # the kind of problem only, never anyone's words
            print("GET problem:", type(e).__name__, flush=True)
            return self.send(500, {"error": "something broke on our side"})

    def do_POST(self):
        url = urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(url.query))
        p = url.path.rstrip("/").split("/")[1:]
        try:
            if len(p) < 3 or p[0] != "school":
                return self.nope()
            if p[1] == "parent":
                if not is_parent(p[2]):
                    return self.nope()
                base = f"/school/parent/{p[2]}"
                if len(p) == 5 and p[3] == "idea" and p[4].isdigit():   # the "Mark used" button
                    mark_idea(int(p[4]), self.read_form(4096).get("used") == "1")
                    return self.go(base + "#ideas")
                if p[3:] == ["add-day"]:
                    try:
                        save_day_file(json.loads(self.read_form(512 * 1024).get("dayfile", "")))
                    except json.JSONDecodeError as e:
                        return self.send(400, self.sorry(base, f"That text is not a complete day file (line {e.lineno}: {e.msg}). Ask your Claude to check it."), HTML)
                    except ValueError as e:
                        return self.send(400, self.sorry(base, f"The day file was not saved: {e}."), HTML)
                    return self.go(base + "?added=1")
                return self.nope()
            kid = kid_for_token(p[1])
            if not kid or len(p) != 3:
                return self.nope()
            if p[2] == "upload":
                return self.kid_upload(kid, p[1], q)
            body = self.read_json()
            if body is None:
                return self.send(400, {"error": "send JSON"})
            if p[2] == "answer":
                return self.kid_answer(kid, body)
            if p[2] == "idea":
                text = str(body.get("text", "")).strip()[:2000]
                return self.send(200, {"ok": True, "id": save_idea(kid, text)}) if text else self.send(400, {"error": "empty idea"})
            if p[2] == "swap":
                return self.kid_swap(kid, body)
            if p[2] == "vote":
                return self.kid_vote(kid, body)
            return self.nope()
        except TooBig:
            return self.send(413, {"error": "too big"})
        except Exception as e:
            print("POST problem:", type(e).__name__, flush=True)
            return self.send(500, {"error": "something broke on our side"})

    def sorry(self, base, words):
        return page("Not saved", f"<h1>Not saved</h1><p class='warn' role='alert'>{html.escape(words)}</p>"
                                 f"<p><a class='tab' href='{base}'>Back to the records</a></p>")

    # ── the child's side ──
    def kid_today(self, kid, token):
        t = today().isoformat()
        base = f"/school/{token}"
        with _db_lock:
            c = connect()
            todays = day_activities(c, kid, t, media_base=base)
            # 🌙 A day that isn't done just rolls: the most recent EARLIER day shows what is still
            #    open there, once, under today's. Only that one day, so nothing ever piles up.
            prev = c.execute("SELECT MAX(day) d FROM activities WHERE kid=? AND day<?", (kid, t)).fetchone()["d"]
            earlier = None
            if prev:
                still = [x for x in day_activities(c, kid, prev, media_base=base) if not x["done"]]
                if still:
                    earlier = dict(date=prev, label=nice_day(prev), activities=still)
            # 💡 their last few ideas, shown back so it never feels like shouting into the void
            mine = [dict(text=i["text"], label=nice_day(i["date"])) for i in list_ideas(c, kid=kid, limit=5)]
            out = dict(name=KIDS[kid]["name"], parent=parent_name(),
                       can=dict(voice=KIDS[kid]["voice"], photo=KIDS[kid]["photo"]),
                       max_upload_mb=round(max_upload() / 1048576, 1),
                       today=dict(date=t, label=nice_day(t), activities=todays, spares=spares_left(c, kid, t),
                                  also_today=get_also_today(c, kid, t)),
                       earlier=earlier, ideas=mine)
            c.close()
        return self.send(200, out)

    def kid_vote(self, kid, body):
        day, aid, vote = str(body.get("date", "")), str(body.get("id", "")), str(body.get("vote", ""))
        if not DATE_RE.match(day) or not ID_RE.match(aid) or (vote and vote not in VOTES):
            return self.send(400, {"error": "bad vote"})
        if not save_vote(kid, day, aid, vote):
            return self.send(404, {"error": "no such activity"})
        return self.send(200, {"ok": True, "vote": vote})

    def kid_swap(self, kid, body):
        day, aid, why = str(body.get("date", "")), str(body.get("id", "")), str(body.get("why", ""))
        if not DATE_RE.match(day) or not ID_RE.match(aid) or why not in SWAP_WHY:
            return self.send(400, {"error": "bad trade"})
        result, new = swap_activity(kid, day, aid, why, str(body.get("note", "")).strip()[:1000])
        if result == "missing":
            return self.send(404, {"error": "no such activity"})
        if result == "answered":
            return self.send(409, {"error": "already answered"})
        return self.send(200, {"ok": True, "swapped": bool(new)})

    def kid_answer(self, kid, body):
        day, aid = str(body.get("date", "")), str(body.get("id", ""))
        text, number = str(body.get("text", ""))[:20000], str(body.get("number", ""))[:200]
        if not DATE_RE.match(day) or not ID_RE.match(aid):
            return self.send(400, {"error": "bad activity"})
        if not (text.strip() or number.strip()):
            return self.send(400, {"error": "empty answer"})
        if not save_answer(kid, day, aid, text, number):
            return self.send(404, {"error": "no such activity"})
        return self.send(200, {"ok": True, "saved_at": now_iso()})

    def kid_upload(self, kid, token, q):
        day, aid, what = q.get("date", ""), q.get("id", ""), q.get("what", "")
        if not DATE_RE.match(day) or not ID_RE.match(aid) or what not in WHAT_TYPES:
            return self.send(400, {"error": "bad upload"})
        with _db_lock:
            c = connect()
            r = c.execute("SELECT kind FROM activities WHERE kid=? AND day=? AND aid=?", (kid, day, aid)).fetchone()
            c.close()
        kind = r["kind"] if r else None
        if what == "voice" and not (KIDS[kid]["voice"] or kind == "voice_ok"):
            return self.send(403, {"error": "Voice notes are not turned on here."})
        if what in ("photo", "file") and not (KIDS[kid]["photo"] or kind == "photo_ok"):
            return self.send(403, {"error": "Photos and files are not turned on here."})
        try:
            body = self.read_body(max_upload())
        except TooBig:
            return self.send(413, {"error": f"That file is too big ({round(max_upload() / 1048576, 1)} MB is the most)."})
        except ValueError:
            return self.send(400, {"error": "bad upload"})
        if not body:
            return self.send(400, {"error": "empty file"})
        fid, err = save_upload(kid, day, aid, what, body)
        if err:
            return self.send(404 if err == "no such activity" else 400, {"error": err})
        return self.send(200, {"ok": True, "id": fid, "what": what, "url": f"/school/{token}/media/{fid}"})

    def media(self, kid, fid):
        """A photo, recording or PDF. kid = the child whose link asked (None = the parent's link).
        🔒 A child's link opens only that child's own files."""
        if not fid.isdigit():
            return self.nope()
        with _db_lock:
            c = connect()
            f = c.execute("SELECT * FROM files WHERE id=?", (int(fid),)).fetchone()
            c.close()
        if not f:
            return self.nope()
        if kid is not None and f["kid"] != kid:
            return self.nope()
        path = disk_path(f["path"])
        if not path:
            return self.nope()
        size = os.path.getsize(path)
        start, end, code = 0, size - 1, 200
        # 🎧 phones (Safari above all) ask for a recording in pieces and won't play it otherwise
        m = re.match(r"^bytes=(\d*)-(\d*)$", self.headers.get("Range", "").strip())
        if m and (m.group(1) or m.group(2)) and size:
            if m.group(1):
                start, end = int(m.group(1)), min(int(m.group(2) or size - 1), size - 1)
            else:
                start = max(0, size - int(m.group(2)))
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", f["mime"])     # the type WE decided when it arrived
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        # a PDF downloads instead of opening inside the site; nothing an upload contains can run as a page
        self.send_header("Content-Disposition", "attachment" if f["what"] == "file" else "inline")
        self.common_headers("default-src 'none'; sandbox")
        self.end_headers()
        if self.command != "HEAD":
            with open(path, "rb") as fh:
                fh.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = fh.read(min(65536, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)

    def year_export(self, q):
        start, end = q.get("start", ""), q.get("end", "")
        try:
            if not (DATE_RE.match(start) and DATE_RE.match(end)):
                raise ValueError
            if datetime.date.fromisoformat(start) > datetime.date.fromisoformat(end):
                raise ValueError
        except ValueError:
            return self.send(400, {"error": "start=YYYY-MM-DD and end=YYYY-MM-DD, start first"})
        with tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024) as tmp:   # big years go to disk, not memory
            export_year(start, end, tmp)
            size = tmp.tell()
            tmp.seek(0)
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition", f'attachment; filename="school-year-{start}-to-{end}.zip"')
            self.common_headers("default-src 'none'")
            self.end_headers()
            if self.command != "HEAD":
                while True:
                    chunk = tmp.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)


def make_server(host="127.0.0.1", port=8820):
    return ThreadingHTTPServer((host, port), Handler)


# ─────────────────────────────────── ⌨️ the commands ───────────────────────────────────

def cmd_setup(args):
    """Make school.env with fresh, long, random private links. Never overwrites an existing one."""
    if os.path.exists(args.env):
        raise SystemExit(f"{args.env} already exists, and it holds your family's links, so I won't touch it.\n"
                         "To see the links: python school.py links\n"
                         "To start over, rename or delete that file yourself first (old links stop working).")
    kids = [k.strip().lower() for k in args.kids.split(",") if k.strip()]
    for k in kids:
        if not KID_RE.match(k) or k == "parent":
            raise SystemExit(f"{k!r} can't be a child id: use one short word, a-z and 0-9 (the display name can be anything).")
    if not kids:
        raise SystemExit("name at least one child id, like: python school.py setup --kids sam,river")
    lines = ["# 🔒 PRIVATE. This file holds your family's private links. Never share it, never put it in git.",
             "# Made by: python school.py setup", "",
             f"KIDS={','.join(kids)}",
             f"PARENT_NAME={args.parent_name}",
             f"PARENT_TOKEN={secrets.token_urlsafe(32)}", ""]
    for k in kids:
        lines += [f"KID_{k.upper()}_NAME={k.title()}", f"KID_{k.upper()}_TOKEN={secrets.token_urlsafe(32)}",
                  f"KID_{k.upper()}_BUTTONS=voice,photo", ""]
    lines += ["# The address people type to reach the site. Used only to print full links.",
              "SCHOOL_BASE_URL=http://127.0.0.1:8820",
              "# The month the school year starts in (8 = August). Used for the school-year export.",
              "SCHOOL_YEAR_STARTS_MONTH=8",
              "# The biggest single photo / recording / PDF, in megabytes.",
              "SCHOOL_MAX_UPLOAD_MB=25", ""]
    fd = os.open(args.env, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)   # readable by you only, where the system supports it
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    print(f"Made {args.env}. Change the names in it if you like (KID_..._NAME, PARENT_NAME).\n")
    load(args)
    cmd_links(args)


def cmd_links(args):
    base = (setting("SCHOOL_BASE_URL") or "http://127.0.0.1:8820").rstrip("/")
    print("🔒 These links ARE the keys. Anyone who has one can open that page.\n")
    print(f"  Parent ({parent_name()}):  {base}/school/parent/{setting('PARENT_TOKEN')}")
    for kid, info in KIDS.items():
        print(f"  {info['name']} ({kid}):  {base}/school/{setting(info['key'])}")


def cmd_serve(args):
    connect().close()
    threading.Thread(target=nightly_backup_loop, daemon=True).start()
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        print("⚠️  Listening beyond this computer. Use this only behind HTTPS (see the README).", flush=True)
    print(f"🏫 school is running on http://{args.host}:{args.port}  (data in {data_dir()})\n"
          "   For the private links: python school.py links      To stop: Ctrl+C", flush=True)
    try:
        make_server(args.host, args.port).serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


def cmd_add_day(args):
    try:
        with open(args.file, encoding="utf-8-sig") as fh:
            day = json.load(fh)
        for line in save_day_file(day):
            print("✅", line)
    except json.JSONDecodeError as e:
        raise SystemExit(f"{args.file} is not a complete day file (line {e.lineno}: {e.msg}). Nothing was saved.")
    except ValueError as e:
        raise SystemExit(f"Nothing was saved: {e}.")


def cmd_status(args):
    day = args.date or today().isoformat()
    if not DATE_RE.match(day):
        raise SystemExit("the date must look like 2026-09-14")
    print(json.dumps(status_report(day, args.with_answers), indent=2, ensure_ascii=False))


def cmd_used(args):
    print("Marked used." if mark_idea(args.id, True) else "There is no idea with that number.")


def load(args):
    settings = read_env_file(args.env)
    for k, v in os.environ.items():   # a service manager can hand the same settings over directly
        if k in ("KIDS", "PARENT_TOKEN", "PARENT_NAME") or k.startswith(("KID_", "SCHOOL_")):
            settings[k] = v
    problems = configure(settings)
    if problems:
        raise SystemExit("school.env needs attention:\n  - " + "\n  - ".join(problems) +
                         "\n\nFirst time? Run: python school.py setup --kids sam,river --parent-name Mom")


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):   # emoji and accents print correctly in any terminal
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="A small, private daily-school site for one family.")
    ap.add_argument("--env", default=os.path.join(HERE, "school.env"), help="the settings file (default: school.env next to this program)")
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("setup", help="make school.env with fresh private links")
    s.add_argument("--kids", required=True, help="short ids, comma-separated, like sam,river")
    s.add_argument("--parent-name", default="Your grown-up", help='what the children call you: "Mom", "Dad", "Grandma", "Mom and Dad", a first name. Anything.')
    s = sub.add_parser("serve", help="run the site")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8820)
    sub.add_parser("links", help="show the private links")
    s = sub.add_parser("add-day", help="put a day file up")
    s.add_argument("file")
    s = sub.add_parser("status", help="who has done what on a day")
    s.add_argument("date", nargs="?")
    s.add_argument("--with-answers", action="store_true", help="include the children's answers (see the README first)")
    s = sub.add_parser("used", help="mark an idea as built-on")
    s.add_argument("id", type=int)
    args = ap.parse_args(argv)
    if args.cmd == "setup":
        return cmd_setup(args)
    if args.cmd is None:
        args.cmd, args.host, args.port = "serve", "127.0.0.1", 8820
    load(args)
    {"serve": cmd_serve, "links": cmd_links, "add-day": cmd_add_day, "status": cmd_status, "used": cmd_used}[args.cmd](args)


if __name__ == "__main__":
    main()
