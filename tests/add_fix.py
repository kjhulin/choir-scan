"""Adds a "Send my staff fixes" zip from the app as a private test case.

  python tests/add_fix.py "Song staff fixes.zip" /path/to/private/scores [name]

Unpacks it into <scores>/<name>/ and gives it a floor of today's share of staves right,
so tests/test_private_scores.py tracks it (raise floors with --floors as fixes land).
The zip holds the score's image: keep it out of the repository.
"""
import json, os, re, subprocess, sys, tempfile, zipfile

zpath, root = sys.argv[1], sys.argv[2]
name = sys.argv[3] if len(sys.argv) > 3 else re.sub(r"[^a-z0-9]+", "-", os.path.basename(zpath).lower().replace("staff fixes.zip", "")).strip("-")
folder = os.path.join(root, name)
if os.path.exists(folder):
    sys.exit(f"{folder} exists already")
with zipfile.ZipFile(zpath) as z:
    for n in z.namelist():
        if "/" in n or n.startswith(".") or not re.fullmatch(r"[\w .-]+\.(png|json)", n):
            sys.exit(f"unexpected file in the zip: {n}")
    os.makedirs(folder)
    z.extractall(folder)
exp_path = os.path.join(folder, "expected.json")
exp = json.load(open(exp_path))
exp["floor"] = 0.0
json.dump(exp, open(exp_path, "w"), indent=1)
here = os.path.dirname(os.path.abspath(__file__))
tmp = tempfile.mkdtemp()  # holds a link to the new case only, so just it runs
link = os.path.join(tmp, name)
os.symlink(os.path.abspath(folder), link)
try:
    subprocess.run([sys.executable, os.path.join(here, "test_private_scores.py"), tmp, "--floors"], check=False)
finally:
    os.unlink(link)
    os.rmdir(tmp)
print(f"Added {name}: floor {json.load(open(exp_path))['floor']}")
