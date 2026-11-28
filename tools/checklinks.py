"""Check that every internal link, image and media reference in the built site resolves.

Usage: python3 -I tools/checklinks.py public [--base /kisansabha]
  --base  the path the site is served under (for sub-folder builds); every internal
          link must start with it, and is resolved relative to it.
Links to /files/ (documents hosted as release assets) are checked against files/.
"""
import os, re, sys, collections
from urllib.parse import unquote, urlsplit

args = sys.argv[1:]
ROOT = args[0]
BASE = args[args.index("--base") + 1].rstrip("/") if "--base" in args else ""
ATTR = re.compile(r'(?:href|src|srcset|poster|action)=(?:"([^"]*)"|([^\s>"]+))')
missing = collections.Counter(); where = {}
for dp, _, fs in os.walk(ROOT):
    if os.sep + "media" in dp: continue
    for f in fs:
        if not f.endswith(".html"): continue
        path = os.path.join(dp, f)
        for a, b in ATTR.findall(open(path, encoding="utf-8").read()):
            u = a or b
            if re.match(r"^(https?:|mailto:|tel:|#|data:|//|javascript:)", u): continue
            p = unquote(urlsplit(u).path)
            if not p.startswith("/"): continue
            if BASE:
                if not (p == BASE or p.startswith(BASE + "/")):
                    missing["(outside base) " + p] += 1; where.setdefault("(outside base) " + p, path)
                    continue
                p = p[len(BASE):] or "/"
            if p.startswith("/files/"):
                if os.path.isfile(os.path.join("files", p[len("/files/"):])): continue
            else:
                t = os.path.join(ROOT, p.lstrip("/"))
                if os.path.isfile(t) or os.path.isfile(os.path.join(t, "index.html")): continue
            missing[p] += 1; where.setdefault(p, path)
print("missing targets:", len(missing))
for p, n in missing.most_common(40):
    print(n, p, "<-", where[p])
