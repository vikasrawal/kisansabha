"""Check internal links/images in the built site. Usage: python3 -I tools/checklinks.py public"""
import os, re, sys, collections
from urllib.parse import unquote, urlsplit
ROOT = sys.argv[1]
ATTR = re.compile(r'(?:href|src)=(?:"([^"]*)"|([^\s>"]+))')
missing = collections.Counter(); where = {}
for dp, _, fs in os.walk(ROOT):
    if "wp-content" in dp: continue
    for f in fs:
        if not f.endswith(".html"): continue
        path = os.path.join(dp, f)
        for a, b in ATTR.findall(open(path, encoding="utf-8").read()):
            u = a or b
            if re.match(r"^(https?:|mailto:|tel:|#|data:|//|javascript:)", u): continue
            p = unquote(urlsplit(u).path)
            if not p.startswith("/"): continue
            t = os.path.join(ROOT, p.lstrip("/"))
            if os.path.isfile(t) or os.path.isfile(os.path.join(t, "index.html")): continue
            missing[p] += 1; where.setdefault(p, path)
kinds = collections.Counter("upload" if p.startswith("/wp-content/uploads/") else "page" for p in missing)
print("missing targets:", len(missing), dict(kinds))
show = sys.argv[2] if len(sys.argv) > 2 else ""
for p, n in missing.most_common():
    if show == "pages" and p.startswith("/wp-content/uploads/"): continue
    print(n, p, "<-", where[p])
