"""Set build.number in Chaquopy recipes so our wheels outrank Chaquopy's published ones.

Usage: python set_build_number.py PACKAGES_DIR NUMBER NAME [NAME ...]
"""
import re
import sys

packages, number, *names = sys.argv[1:]
for name in names:
    path = f"{packages}/{name}/meta.yaml"
    text = open(path).read()
    new, n = re.subn(r"(?m)^(\s+number:\s*)\d+", rf"\g<1>{number}", text)
    if n == 0:  # recipe had no build section
        new = text + f"\nbuild:\n  number: {number}\n"
    open(path, "w").write(new)
    print(f"{name}: build number {number}")
