#!/usr/bin/env python3
"""
🔬 control_check.py — do the tests actually notice when a lock is taken off?

A test that always passes tells you nothing. So this makes a COPY of the kit in a throwaway
folder, removes ONE protection from the copy, runs the tests against it, and checks that the
right test FAILS. Then the next protection. The real school.py is never changed.

Run from the school/ folder:   python tests/control_check.py
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)

# (what is removed, the exact line in school.py, what it becomes, the test that must then fail)
REMOVALS = [
    ("a child's link opens only that child's own files",
     'if kid is not None and f["kid"] != kid:', "if False:",
     "test_04_a_kid_cannot_reach_a_siblings_work"),
    ("the upload size limit",
     "if n > limit:", "if False:",
     "test_05_upload_limits_hold"),
    ("looking inside a file instead of trusting its label",
     "    mime = sniff(body)\n    ext = WHAT_TYPES[what].get(mime)",
     "    mime = sniff(body) or 'text/html'\n    ext = WHAT_TYPES[what].get(mime) or 'jpg'",
     "test_06_only_real_pictures_sound_and_pdf_are_kept"),
    ("the parent page being for the parent link only",
     "if len(p) < 3 or not is_parent(p[2]):", "if len(p) < 3:",
     "test_03_a_kid_cannot_open_the_parent_page"),
]


def run(kit_file):
    env = dict(os.environ, SCHOOL_KIT_FILE=kit_file, PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, os.path.join(HERE, "test_school.py")], env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, r.stderr


def main():
    with open(os.path.join(KIT, "school.py"), encoding="utf-8") as fh:
        source = fh.read()
    code, _ = run(os.path.join(KIT, "school.py"))
    print(("PASS" if code == 0 else "FAIL") + "  the untouched program passes its tests")
    all_good = code == 0
    for what, old, new, must_fail in REMOVALS:
        if source.count(old) != 1:
            print(f"COULD NOT CHECK  {what}: the line to remove was not found exactly once")
            all_good = False
            continue
        tmp = tempfile.mkdtemp(prefix="school-control-")
        try:
            for name in ("pages", "school.env.example", "example_day.json"):
                src = os.path.join(KIT, name)
                (shutil.copytree if os.path.isdir(src) else shutil.copy)(src, os.path.join(tmp, name))
            with open(os.path.join(tmp, "school.py"), "w", encoding="utf-8") as fh:
                fh.write(source.replace(old, new))
            code, err = run(os.path.join(tmp, "school.py"))
            caught = code != 0 and any(must_fail in line and ("FAIL" in line or "ERROR" in line) for line in err.splitlines())
            print(("CAUGHT" if caught else "MISSED") + f"  with [{what}] removed, {must_fail} " +
                  ("fails, as it should" if caught else "did NOT fail"))
            all_good = all_good and caught
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print("\nEvery removed protection was noticed." if all_good else "\nSomething was not noticed. Read the lines above.")
    sys.exit(0 if all_good else 1)


if __name__ == "__main__":
    main()
