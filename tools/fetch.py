"""Fetch all WordPress content from kisansabha.org via the REST API.

The live site appends an injected malicious <script> to every response, so
responses are parsed with raw_decode(), which keeps only the leading JSON value.
Usage: python3 -I tools/fetch.py ../kisansabha-archive/_scrape
"""
import json, os, re, sys, time
import requests

OUT = sys.argv[1]
SITE = "https://kisansabha.org"
API = SITE + "/wp-json/wp/v2/"
S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (static-site archiver)"
DEC = json.JSONDecoder()


def get(url, **params):
    for attempt in range(6):
        try:
            r = S.get(url, params=params, timeout=120)
            if r.status_code < 500:
                return r
        except requests.RequestException as e:
            print("  retry", url, e, flush=True)
        time.sleep(3 * (attempt + 1))
    r.raise_for_status()
    return r


def dump(kind):
    items, page = [], 1
    while True:
        r = get(API + kind, per_page=100, page=page)
        if r.status_code == 400:
            break
        r.raise_for_status()
        batch, _ = DEC.raw_decode(r.text.lstrip("﻿ \n\r\t"))
        if not batch:
            break
        items += batch
        total = int(r.headers.get("X-WP-TotalPages", page))
        print(f"{kind} {page}/{total}", flush=True)
        if page >= total:
            break
        page += 1
        time.sleep(0.4)
    with open(os.path.join(OUT, "json", kind + ".json"), "w") as f:
        json.dump(items, f, ensure_ascii=False)
    print("DONE", kind, len(items), flush=True)
    return items


SCRIPT_RE = re.compile(r"<script\b.*?</script\s*>", re.S | re.I)

if __name__ == "__main__":
    os.makedirs(os.path.join(OUT, "json"), exist_ok=True)
    os.makedirs(os.path.join(OUT, "html"), exist_ok=True)
    pages = None
    for kind in ["pages", "categories", "tags", "users", "posts", "media"]:
        items = dump(kind)
        if kind == "pages":
            pages = items
    # rendered HTML snapshots (scripts stripped) for builder-made pages + home
    targets = [("home", SITE + "/")] + [(p["slug"], p["link"]) for p in pages]
    for name, url in targets:
        r = get(url)
        html = SCRIPT_RE.sub("", r.text)
        with open(os.path.join(OUT, "html", name + ".html"), "w") as f:
            f.write(html)
        print("html", name, len(html), flush=True)
