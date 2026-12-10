#!/usr/bin/env python3
"""
🧪 Tests for school.py. Run from the school/ folder:   python tests/test_school.py

They start the real server on a spare port on this computer, with an invented family
(Sam and River) in a throwaway folder, and act like three browsers: Sam's, River's, a stranger's.
Nothing here touches a real family's data, and nothing leaves this computer.

What is checked: a child cannot reach a sibling's page, uploads or the parent page; a wrong link
gets 404; upload limits hold; the school-year export holds what the invented family did; a voice
note is stored and plays back.

Do the tests really notice a missing lock? `python tests/control_check.py` removes one protection
at a time from a COPY of the program and shows these tests failing.
"""
import csv
import http.client
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import zipfile

KIT = os.environ.get("SCHOOL_KIT_FILE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "school.py")
spec = importlib.util.spec_from_file_location("school", KIT)
school = importlib.util.module_from_spec(spec)
spec.loader.exec_module(school)

SAM, RIVER, PARENT = "s" * 43, "r" * 43, "p" * 43    # test-only links; real ones are random
DAY = school.today().isoformat()

# the smallest files that really are what they say (the server looks inside, not at labels)
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 60
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 60
WEBM_AUDIO = b"\x1a\x45\xdf\xa3" + b"voice-note-bytes" * 20
M4A_AUDIO = b"\x00\x00\x00\x1cftypM4A " + b"\x00" * 60
PDF = b"%PDF-1.4\n" + b"0" * 60
HTML_PRETENDING = b"<html><script>alert(1)</script></html>"

DAY_FILE = {
    "date": DAY,
    "kids": {
        "sam": {"also_today": ["Library at 2"], "activities": [
            {"id": "tide-pools", "subject": "Science", "topic": "Tide pools",
             "prompt": "Why do tide pool animals hold on so tight?", "kind": "text",
             "notes_for_parent": "Waves and drying out."},
            {"id": "bake-sale", "subject": "Math", "topic": "Bake sale", "prompt": "12 muffins at 2 each?", "kind": "number"},
            {"id": "spare-one", "subject": "Art", "topic": "Draw a crab", "prompt": "Draw a crab.", "kind": "photo_ok", "spare": True},
        ]},
        "river": [{"id": "bridges", "subject": "Science", "topic": "Bridges", "prompt": "What makes a bridge strong?", "kind": "text"}],
    },
}


class Site(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="school-test-")
        problems = school.configure({
            "KIDS": "sam,river", "PARENT_NAME": "Jo", "PARENT_TOKEN": PARENT,
            "KID_SAM_NAME": "Sam", "KID_SAM_TOKEN": SAM, "KID_SAM_BUTTONS": "voice,photo",
            "KID_RIVER_NAME": "River", "KID_RIVER_TOKEN": RIVER, "KID_RIVER_BUTTONS": "voice,photo",
            "SCHOOL_DATA": cls.tmp, "SCHOOL_MAX_UPLOAD_MB": "0.05",      # 50 KB, so the limit is quick to test
        })
        assert not problems, problems
        school.save_day_file(DAY_FILE)
        cls.server = school.make_server("127.0.0.1", 0)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ── a tiny browser ──
    def call(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        conn.request(method, path, body=body, headers=headers or {})
        r = conn.getresponse()
        data = r.read()
        conn.close()
        return r.status, dict((k.lower(), v) for k, v in r.getheaders()), data

    def get(self, path, headers=None):
        return self.call("GET", path, headers=headers)

    def upload(self, token, aid, what, body, day=DAY):
        code, _, data = self.call("POST", f"/school/{token}/upload?date={day}&id={aid}&what={what}", body,
                                  {"Content-Type": "text/html"})   # a lying label, on purpose: it must not matter
        return code, json.loads(data or b"{}")

    # ── who can open what ──
    def test_01_pages_render_for_their_owner(self):
        code, head, page = self.get(f"/school/{SAM}")
        self.assertEqual(code, 200)
        self.assertIn(b"Record my answer", page)
        self.assertIn("default-src 'none'", head["content-security-policy"])
        code, _, data = self.get(f"/school/{SAM}/today")
        today = json.loads(data)
        self.assertEqual(today["name"], "Sam")
        self.assertEqual(today["parent"], "Jo")
        self.assertEqual([a["id"] for a in today["today"]["activities"]], ["tide-pools", "bake-sale"])   # the spare stays hidden
        self.assertNotIn("notes_for_parent", json.dumps(today))     # the parent's notes never reach a child's page
        self.assertNotIn("Waves and drying out", json.dumps(today))
        code, _, page = self.get(f"/school/parent/{PARENT}")
        self.assertEqual(code, 200)
        self.assertIn(b"Tide pools", page)
        self.assertIn(b"Bridges", page)

    def test_02_bad_token_gets_404(self):
        for path in ("/school/not-a-real-link", "/school/" + "x" * 43, "/school/" + "x" * 43 + "/today",
                     "/school/parent/" + "x" * 43, "/school/parent/" + "x" * 43 + "/export-year?start=2026-01-01&end=2026-12-31",
                     "/school/parent", "/school", "/", "/school/" + SAM[:-1], "/school/data/school.db", "/school/uploads/sam"):
            self.assertEqual(self.get(path)[0], 404, path)
        self.assertEqual(self.call("POST", "/school/" + "x" * 43 + "/answer", {"date": DAY, "id": "tide-pools", "text": "hi"})[0], 404)
        self.assertEqual(self.call("POST", "/school/parent/" + "x" * 43 + "/add-day", b"dayfile=%7B%7D")[0], 404)

    def test_03_a_kid_cannot_open_the_parent_page(self):
        for tok in (SAM, RIVER):
            self.assertEqual(self.get(f"/school/parent/{tok}")[0], 404)
            self.assertEqual(self.get(f"/school/parent/{tok}/export?month={DAY[:7]}&fmt=md")[0], 404)
            self.assertEqual(self.get(f"/school/parent/{tok}/export-year?start=2020-01-01&end=2030-01-01")[0], 404)
        self.assertEqual(self.get(f"/school/{PARENT}")[0], 404)    # and the parent link is not a kid page

    def test_04_a_kid_cannot_reach_a_siblings_work(self):
        code, out = self.upload(SAM, "tide-pools", "photo", JPEG)
        self.assertEqual(code, 200, out)
        fid = out["id"]
        self.assertEqual(self.get(f"/school/{SAM}/media/{fid}")[0], 200)          # the owner can
        self.assertEqual(self.get(f"/school/parent/{PARENT}/media/{fid}")[0], 200)  # the parent can
        self.assertEqual(self.get(f"/school/{RIVER}/media/{fid}")[0], 404)         # a sibling cannot
        self.assertEqual(self.get(f"/school/media/{fid}")[0], 404)                 # nobody can without a link
        # River cannot answer, upload to, vote on or trade Sam's activity (River has no "tide-pools")
        self.assertEqual(self.call("POST", f"/school/{RIVER}/answer", {"date": DAY, "id": "tide-pools", "text": "mine now"})[0], 404)
        self.assertEqual(self.upload(RIVER, "tide-pools", "photo", JPEG)[0], 404)
        self.assertEqual(self.call("POST", f"/school/{RIVER}/vote", {"date": DAY, "id": "tide-pools", "vote": "done"})[0], 404)
        self.assertEqual(self.call("POST", f"/school/{RIVER}/swap", {"date": DAY, "id": "tide-pools", "why": "hard"})[0], 404)
        river_today = self.get(f"/school/{RIVER}/today")[2]
        self.assertNotIn(b"Tide pools", river_today)
        self.assertNotIn(b"Sam", river_today)

    # ── uploads ──
    def test_05_upload_limits_hold(self):
        limit = school.max_upload()
        self.assertEqual(self.upload(SAM, "tide-pools", "photo", JPEG + b"\x00" * (limit - len(JPEG)))[0], 200)   # exactly the limit
        self.assertEqual(self.upload(SAM, "tide-pools", "photo", JPEG + b"\x00" * limit)[0], 413)                # over it
        self.assertEqual(self.upload(SAM, "tide-pools", "photo", b"")[0], 400)                                   # nothing
        # a size that is not a plain number is refused, not read blindly
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        conn.putrequest("POST", f"/school/{SAM}/upload?date={DAY}&id=tide-pools&what=photo")
        conn.putheader("Content-Length", "-5")
        conn.endheaders()
        self.assertEqual(conn.getresponse().status, 400)
        conn.close()

    def test_06_only_real_pictures_sound_and_pdf_are_kept(self):
        self.assertEqual(self.upload(SAM, "tide-pools", "photo", HTML_PRETENDING)[0], 400)   # a web page dressed as a photo
        self.assertEqual(self.upload(SAM, "tide-pools", "voice", HTML_PRETENDING)[0], 400)
        self.assertEqual(self.upload(SAM, "tide-pools", "photo", WEBM_AUDIO)[0], 400)        # sound is not a photo
        self.assertEqual(self.upload(SAM, "tide-pools", "voice", PNG)[0], 400)               # a picture is not a voice note
        self.assertEqual(self.upload(SAM, "tide-pools", "file", JPEG)[0], 400)
        self.assertEqual(self.upload(SAM, "tide-pools", "program", JPEG)[0], 400)            # no such kind
        code, out = self.upload(SAM, "tide-pools", "file", PDF)
        self.assertEqual(code, 200)
        code, head, _ = self.get(out["url"])
        self.assertEqual(head["content-type"], "application/pdf")
        self.assertEqual(head["content-disposition"], "attachment")
        # the name on disk is made by the server: nothing the browser sent appears in it
        with school._db_lock:
            c = school.connect()
            rows = c.execute("SELECT path, mime FROM files").fetchall()
            c.close()
        for r in rows:
            self.assertRegex(r["path"], r"^uploads/sam/\d{4}-\d{2}-\d{2}/[a-z0-9-]+\.(jpg|png|webm|m4a|pdf)$")
            self.assertNotEqual(r["mime"], "text/html")

    def test_07_voice_note_is_stored_and_plays_back(self):
        code, out = self.upload(SAM, "bake-sale", "voice", WEBM_AUDIO)
        self.assertEqual(code, 200, out)
        code, head, data = self.get(out["url"])
        self.assertEqual((code, data), (200, WEBM_AUDIO))
        self.assertEqual(head["content-type"], "audio/webm")
        self.assertEqual(head["x-content-type-options"], "nosniff")
        self.assertIn("sandbox", head["content-security-policy"])
        # phones ask for a recording in pieces
        code, head, data = self.get(out["url"], {"Range": "bytes=4-9"})
        self.assertEqual((code, data), (206, WEBM_AUDIO[4:10]))
        self.assertEqual(head["content-range"], f"bytes 4-9/{len(WEBM_AUDIO)}")
        # an iPhone-style recording too
        code, out2 = self.upload(SAM, "bake-sale", "voice", M4A_AUDIO)
        self.assertEqual(code, 200)
        self.assertEqual(self.get(out2["url"])[1]["content-type"], "audio/mp4")
        # the parent's page has a player for it, and the activity now counts as done
        page = self.get(f"/school/parent/{PARENT}")[2].decode()
        self.assertIn(f"<audio controls preload='none' src='/school/parent/{PARENT}/media/{out['id']}'>", page)
        self.assertNotIn("autoplay", page)
        today = json.loads(self.get(f"/school/{SAM}/today")[2])
        self.assertTrue([a for a in today["today"]["activities"] if a["id"] == "bake-sale"][0]["done"])
        # on disk it lives under the data folder, in uploads/, not next to the pages
        with school._db_lock:
            c = school.connect()
            rel = c.execute("SELECT path FROM files WHERE id=?", (out["id"],)).fetchone()["path"]
            c.close()
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, *rel.split("/"))))

    # ── the record ──
    def test_08_year_export_holds_what_the_family_did(self):
        self.assertEqual(self.call("POST", f"/school/{SAM}/answer", {"date": DAY, "id": "tide-pools",
                                   "text": "So the waves don't wash them away."})[0], 200)
        self.assertEqual(self.call("POST", f"/school/{RIVER}/answer", {"date": DAY, "id": "bridges",
                                   "text": "=SUM(1,2) triangles"})[0], 200)
        self.assertEqual(self.call("POST", f"/school/{SAM}/idea", {"text": "octopus camouflage"})[0], 200)
        self.upload(SAM, "tide-pools", "voice", WEBM_AUDIO)
        y0, y1 = school.school_year()
        code, head, data = self.get(f"/school/parent/{PARENT}/export-year?start={y0}&end={y1}")
        self.assertEqual(code, 200)
        self.assertEqual(head["content-type"], "application/zip")
        z = zipfile.ZipFile(io.BytesIO(data))
        names = z.namelist()
        for want in ("READ_ME_FIRST.txt", "sam/summary.md", "sam/activities.csv", "sam/subjects.csv", "sam/uploads.csv",
                     "river/summary.md", "river/activities.csv"):
            self.assertIn(want, names)
        sam = z.read("sam/summary.md").decode()
        self.assertIn("# School-year record: Sam", sam)
        self.assertIn("Days with at least one answer: 1", sam)
        self.assertIn("| Science | 1 | 1 |", sam)
        self.assertIn("| Math | 1 |", sam)
        self.assertIn(f"### {DAY}", sam)
        self.assertIn("> So the waves don't wash them away.", sam)
        self.assertIn("octopus camouflage", sam)
        self.assertNotIn("Draw a crab", sam)          # an unused spare is not part of the record
        self.assertNotIn("Bridges", sam)              # River's work is in River's folder only
        self.assertIn("not a legal form", sam)
        rows = list(csv.DictReader(io.StringIO(z.read("sam/activities.csv").decode("utf-8-sig"))))
        tide = [r for r in rows if r["topic"] == "Tide pools"][0]
        self.assertEqual((tide["date"], tide["subject"], tide["answered"]), (DAY, "Science", "yes"))
        self.assertEqual(tide["answer"], "So the waves don't wash them away.")
        # every upload listed is really in the ZIP, byte for byte
        ups = list(csv.DictReader(io.StringIO(z.read("sam/uploads.csv").decode("utf-8-sig"))))
        self.assertTrue(any(u["type"] == "Voice note" for u in ups))
        for u in ups:
            self.assertIn("sam/" + u["file"], names)
        voice = [u for u in ups if u["type"] == "Voice note"][0]
        self.assertEqual(z.read("sam/" + voice["file"]), WEBM_AUDIO)
        self.assertFalse([n for n in names if n.startswith("river/uploads/")])
        # a child's answer that looks like a spreadsheet formula is defused
        river = list(csv.DictReader(io.StringIO(z.read("river/activities.csv").decode("utf-8-sig"))))
        self.assertEqual(river[0]["answer"], "'=SUM(1,2) triangles")

    def test_09_month_export_still_works(self):
        code, head, data = self.get(f"/school/parent/{PARENT}/export?month={DAY[:7]}&fmt=md")
        self.assertEqual(code, 200)
        self.assertIn("**1. Tide pools** (Science)", data.decode())
        code, _, data = self.get(f"/school/parent/{PARENT}/export?month={DAY[:7]}&fmt=zip")
        self.assertIn(f"school-{DAY[:7]}.md", zipfile.ZipFile(io.BytesIO(data)).namelist())

    def test_10_trade_brings_the_spare_and_tells_the_parent(self):
        day = {"date": DAY, "kids": {"river": [
            {"id": "bridges", "subject": "Science", "topic": "Bridges", "prompt": "What makes a bridge strong?"},
            {"id": "maps", "subject": "Geography", "topic": "Maps", "prompt": "Draw a map of your street."},
            {"id": "spare-poem", "subject": "Writing", "topic": "A tiny poem", "prompt": "Four lines about rain.", "spare": True}]}}
        code, _, _ = self.call("POST", f"/school/parent/{PARENT}/add-day",
                               ("dayfile=" + __import__("urllib.parse").parse.quote(json.dumps(day))).encode(),
                               {"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(code, 303)
        code, _, data = self.call("POST", f"/school/{RIVER}/swap", {"date": DAY, "id": "maps", "why": "hard", "note": "too big"})
        self.assertEqual((code, json.loads(data)["swapped"]), (200, True))
        ids = [a["id"] for a in json.loads(self.get(f"/school/{RIVER}/today")[2])["today"]["activities"]]
        self.assertEqual(ids, ["bridges", "spare-poem"])
        self.assertIn("This one is hard", self.get(f"/school/parent/{PARENT}")[2].decode())

    def test_11_a_broken_day_file_saves_nothing(self):
        bad = {"date": DAY, "kids": {"sam": [{"id": "ok-one", "prompt": "fine"}], "nobody": [{"id": "x", "prompt": "y"}]}}
        with self.assertRaises(ValueError):
            school.save_day_file(bad)
        self.assertNotIn(b"ok-one", self.get(f"/school/{SAM}/today")[2])
        code, _, page = self.call("POST", f"/school/parent/{PARENT}/add-day", b"dayfile=not+json",
                                  {"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(code, 400)
        self.assertIn(b"Not saved", page)


class Settings(unittest.TestCase):
    def test_placeholder_or_short_links_are_refused(self):
        saved = dict(school.CONFIG)
        try:
            base = {"KIDS": "sam", "PARENT_TOKEN": "p" * 43, "KID_SAM_TOKEN": "s" * 43}
            self.assertEqual(school.configure(base), [])
            self.assertTrue(school.configure({**base, "PARENT_TOKEN": "CHANGE-ME-run-setup-to-make-a-real-one-0000"}))
            self.assertTrue(school.configure({**base, "KID_SAM_TOKEN": "short"}))
            self.assertTrue(school.configure({**base, "KID_SAM_TOKEN": "p" * 43}))     # same as the parent's
            self.assertTrue(school.configure({**base, "KIDS": ""}))
        finally:
            school.configure(saved)

    def test_the_example_files_are_valid_and_hold_no_real_links(self):
        here = os.path.dirname(os.path.abspath(KIT))
        example = school.read_env_file(os.path.join(here, "school.env.example"))
        self.assertTrue(example, "school.env.example is missing")
        saved = dict(school.CONFIG)
        try:
            self.assertTrue(school.configure(example), "the example settings must NOT be accepted as real")
            with open(os.path.join(here, "example_day.json"), encoding="utf-8") as fh:
                day = json.load(fh)
            school.configure({"KIDS": "sam,river", "PARENT_TOKEN": "p" * 43, "KID_SAM_TOKEN": "s" * 43, "KID_RIVER_TOKEN": "r" * 43})
            self.assertEqual(len(school.check_day_file(day)), 2)
        finally:
            school.configure(saved)

    def test_pages_ask_nothing_of_other_websites(self):
        here = os.path.dirname(os.path.abspath(KIT))
        import re
        with open(os.path.join(here, "pages", "kid.html"), encoding="utf-8") as fh:
            kid = fh.read()
        self.assertEqual(re.findall(r"""(?:src|href|url\()\s*=?\s*["'(]?\s*(?:https?:)?//""", kid), [])
        self.assertNotIn("SpeechRecognition", kid)       # the cloud speech feature is never used
        self.assertNotIn("autoplay", kid.replace("no autoplay", ""))
        self.assertIn("MediaRecorder", kid)


if __name__ == "__main__":
    unittest.main(verbosity=2)
