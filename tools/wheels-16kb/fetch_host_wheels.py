"""Download Chaquopy's published wheels that a package build needs as host requirements.

build-wheel.py looks for them in <chaquopy>/server/pypi/dist/<name>/.
Usage: python fetch_host_wheels.py DIST_DIR ABI PYTAG NAME==VERSION [NAME==VERSION ...]
e.g.   python fetch_host_wheels.py chaquopy/server/pypi/dist arm64-v8a cp310 chaquopy-openblas==0.2.20
"""
import os
import re
import sys
import urllib.request

INDEX = "https://chaquo.com/pypi-13.1"


def main():
    dist, abi, pytag, *reqs = sys.argv[1:]
    abi_tag = abi.replace("-", "_")
    for req in reqs:
        name, version = req.split("==")
        url = f"{INDEX}/{name}/"
        html = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})).read().decode()
        wheel_name = name.replace("-", "_")
        pattern = re.compile(
            rf"{re.escape(wheel_name)}-{re.escape(version)}-\d+-({pytag}-{pytag}|py3-none)-android_\d+_{abi_tag}\.whl")
        files = sorted({m.group(0) for m in pattern.finditer(html)})
        if not files:
            sys.exit(f"No {abi} wheel for {req} at {url}")
        out_dir = os.path.join(dist, name)
        os.makedirs(out_dir, exist_ok=True)
        for f in files:
            print("Downloading", f)
            req_ = urllib.request.Request(f"{url}{f}", headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req_) as r, open(os.path.join(out_dir, f), "wb") as out:
                out.write(r.read())


if __name__ == "__main__":
    main()
