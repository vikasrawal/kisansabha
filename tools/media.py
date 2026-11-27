"""Download the whole media library plus every wp-content/uploads file referenced
in content, preserving paths under static/wp-content/uploads/.
Usage: python3 -I tools/media.py ../kisansabha-archive/_scrape ../kisansabha-archive
"""
import html, json, os, re, sys, threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote, urlsplit
import requests

SCRAPE, STATIC = sys.argv[1], sys.argv[2]
UP_RE = re.compile(r'(?:https?:)?//(?:www\.|i\d\.wp\.com/)?kisansabha\.org/(wp-content/uploads/[^"\'\s)<>?#]+)')
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 (static-site archiver)"
lock = threading.Lock(); stats = {"ok": 0, "skip": 0, "bytes": 0}; failed = []

def load(n): return json.load(open(os.path.join(SCRAPE, "json", n + ".json")))

paths = set()
for m in load("media"):
    for u in [m.get("source_url", "")] + [s.get("source_url", "") for s in ((m.get("media_details") or {}).get("sizes") or {}).values()]:
        mm = UP_RE.search(u or "")
        if mm: paths.add(mm.group(1))
for kind in ("posts", "pages"):
    for p in load(kind):
        for mm in UP_RE.finditer(html.unescape(p["content"]["rendered"] + p.get("excerpt", {}).get("rendered", ""))):
            paths.add(mm.group(1))
for name in os.listdir(os.path.join(SCRAPE, "html")):
    with open(os.path.join(SCRAPE, "html", name)) as f:
        for mm in UP_RE.finditer(html.unescape(f.read())):
            paths.add(mm.group(1))
paths = sorted(unquote(p) for p in paths)
print("files to fetch:", len(paths), flush=True)

def fetch(rel):
    dest = os.path.join(STATIC, rel)
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        with lock: stats["skip"] += 1
        return
    try:
        r = S.get("https://kisansabha.org/" + rel, timeout=180, stream=True)
        if r.status_code != 200:
            raise IOError(f"HTTP {r.status_code}")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        tmp = dest + ".part"
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 16): f.write(chunk)
        os.replace(tmp, dest)
        with lock:
            stats["ok"] += 1; stats["bytes"] += os.path.getsize(dest)
            n = stats["ok"] + stats["skip"]
            if n % 200 == 0: print(n, "done,", round(stats["bytes"]/1e6), "MB", flush=True)
    except Exception as e:
        with lock: failed.append(f"{rel}\t{e}")

with ThreadPoolExecutor(4) as ex: list(ex.map(fetch, paths))
open(os.path.join(SCRAPE, "media-failed.txt"), "w").write("\n".join(failed))
print("DONE", stats, "failed:", len(failed), flush=True)
