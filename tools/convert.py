"""Convert the archived WordPress scrape into a clean Hugo site.

Usage: python3 -I tools/convert.py ARCHIVE SITE
  ARCHIVE  directory holding _scrape/ (JSON + HTML snapshots) and wp-content/uploads/
  SITE     the Hugo project root (content/ and static/media/ are (re)generated)

What it does
- drops spam posts (listed in ARCHIVE/_scrape/excluded.txt)
- strips scripts, injected malware, event handlers and WordPress markup from HTML
- converts HTML to Markdown with pandoc (iframes/videos kept as raw HTML)
- clean URLs: posts /YYYY/MM/slug/, categories /category/slug/, tags /tag/slug/;
  every old WordPress URL becomes an alias (redirect page)
- media: only files the site uses are published, at /media/YYYY/MM/name, one copy
  per image (WordPress thumbnail variants collapse onto the original), resized to
  at most 1600px; all PDFs are published and listed on /documents/
"""
import html, json, os, re, shutil, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
from urllib.parse import unquote, urlsplit
from bs4 import BeautifulSoup, Comment

ARCHIVE, SITE = sys.argv[1], sys.argv[2]
SCRAPE = os.path.join(ARCHIVE, "_scrape")
UPLOADS = os.path.join(ARCHIVE, "wp-content", "uploads")
CONTENT = os.path.join(SITE, "content")
MEDIA_OUT = os.path.join(SITE, "static", "media")
FILES_OUT = os.path.join(SITE, "files")   # documents for the GitHub release (git-ignored)

SPAM_AFTER = "2025-07-04"
SPAM_RE = re.compile(r"casino|pokies|jackpot|gambl|free.?spins|sportsbook|no.deposit", re.I)
IFRAME_OK = re.compile(r"^(https?:)?//(www\.)?(youtube(-nocookie)?\.com|player\.vimeo\.com|facebook\.com|google\.com/maps|maps\.google\.com|ndtv\.com|docs\.google\.com|drive\.google\.com)/", re.I)
SITE_RE = re.compile(r"^(?:https?:)?//(?:www\.)?kisansabha\.org(?=/|$)", re.I)
JETPACK_RE = re.compile(r"^(?:https?:)?//i\d\.wp\.com/(?:www\.)?kisansabha\.org", re.I)
UPLOAD_RE = re.compile(r"^/wp-content/uploads/(.+)$")
VARIANT_RE = re.compile(r"-(\d+)x(\d+)(?=\.\w+$)")
MALWARE_RE = re.compile(r"atob\(|_0x[0-9a-f]{3,}|interseq\.at|xdav_tracker|eth_call|new Function\(", re.I)
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")
# documents are not published with the site but uploaded as release assets (/files/<name>)
DOC_EXT = (".pdf", ".mobi", ".epub", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".zip")
MAX_SIDE, JPEG_Q = 1600, 80
PAGES_KEEP = {"history", "constitution", "leadership", "library", "contact", "peasant-struggle",
              "agriculture-in-news", "struggles-and-movements", "documents-of-the-32nd-conference"}
CAT_RENAME = {"0current": "current"}
BLOCKS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "table", "blockquote", "figure", "hr", "pre"}

OLD2NEW = {}      # old WordPress path -> new path
BY_SLUG, BY_ID = {}, {}
NEEDED = {}       # media rel path (YYYY/MM/name) -> source file in the archive
FILES = {}        # document asset name -> source file in the archive


def load(name):
    with open(os.path.join(SCRAPE, "json", name + ".json")) as f:
        return json.load(f)


def text(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def path_of(link):
    p = unquote(urlsplit(link).path)
    return p if p.endswith("/") else p + "/"


# ---------------------------------------------------------------- media
def media_for(upload_rel):
    """Map a wp-content/uploads relative path (possibly a thumbnail variant) to
    its published /media/ URL, registering the source file. None if unavailable."""
    upload_rel = unquote(upload_rel.split("?")[0].split("#")[0])
    original = VARIANT_RE.sub("", upload_rel)
    for cand in (original, upload_rel):
        src = os.path.join(UPLOADS, cand)
        if os.path.isfile(src):
            if cand.lower().endswith(DOC_EXT):
                # flat, unique, URL-safe asset name: YYYY-MM-name.pdf
                name = re.sub(r"[^A-Za-z0-9._-]+", "-", cand.replace("/", "-", 2)).strip("-")
                FILES[name] = src
                return "/files/" + name
            rel = re.sub(r"\s+", "-", cand)
            NEEDED[rel] = src
            return "/media/" + rel
    return None


def localize(url):
    """Rewrite a URL found in content: site-absolute -> relative, uploads -> /media,
    old WordPress permalinks -> new URLs."""
    if not url:
        return url
    url = SITE_RE.sub("", JETPACK_RE.sub("", url.strip())) or "/"
    if not url.startswith("/"):
        return url
    parts = urlsplit(url)
    path = unquote(parts.path)
    m = UPLOAD_RE.match(path)
    if m:
        return media_for(m.group(1)) or url
    frag = "#" + parts.fragment if parts.fragment else ""
    q = re.match(r"^p=(\d+)", parts.query)
    if path in ("/", "") and q and q.group(1) in BY_ID:
        return BY_ID[q.group(1)] + frag
    norm = path if path.endswith("/") else path + "/"
    if norm in OLD2NEW:
        return OLD2NEW[norm] + frag
    if not re.search(r"\.\w{2,4}$", path):
        slug = norm.rstrip("/").rsplit("/", 1)[-1]
        if slug in BY_SLUG:
            return BY_SLUG[slug] + frag
    return url


# ---------------------------------------------------------------- html
def clean_html(raw):
    soup = BeautifulSoup(raw, "lxml")
    # WordPress video playlists keep their only plain file list inside <noscript>:
    # turn each playlist into one ordinary <video> per file
    for pl in soup.select(".wp-playlist"):
        links = [a["href"] for a in pl.select("noscript a[href]")]
        box = soup.new_tag("div")
        for href in links:
            v = soup.new_tag("video", src=href)
            box.append(v)
        pl.replace_with(box)
    for t in soup(["script", "style", "noscript", "link", "meta", "form", "input", "button",
                   "select", "textarea", "object", "embed", "svg"]):
        t.decompose()
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for t in soup.find_all("iframe"):
        src = t.get("src") or t.get("data-src") or ""
        if not IFRAME_OK.match(src):
            t.decompose()
            continue
        t.attrs = {"src": src, "title": t.get("title", "Embedded content"), "loading": "lazy",
                   "allowfullscreen": ""}
    for sel in [".vc_separator", ".vc_empty_space", ".wpex-social-share", ".screen-reader-text", "#toc_container"]:
        for t in soup.select(sel):
            t.decompose()
    for v in soup.find_all(["video", "audio"]):
        for a in v.find_all("a"):  # fallback download links inside the player
            a.decompose()
    keep = {"a": ("href", "title"), "img": ("src", "alt", "title"),
            "iframe": ("src", "title", "allowfullscreen", "loading"),
            "video": ("src", "controls", "poster", "preload"), "audio": ("src", "controls", "preload"),
            "source": ("src", "type"), "td": ("colspan", "rowspan"), "th": ("colspan", "rowspan"),
            "ol": ("start", "type"), "blockquote": ("class",)}
    for t in soup.find_all(True):
        if t.name == "img":
            for lazy in ("data-src", "data-lazy-src", "data-orig-file"):
                if t.get(lazy) and not t.get("src", "").startswith("http"):
                    t["src"] = t[lazy]
        t.attrs = {k: v for k, v in t.attrs.items() if k in keep.get(t.name, ())}
        if t.name == "blockquote" and t.get("class") and "twitter-tweet" not in t["class"]:
            del t["class"]
        if t.name in ("video", "audio"):
            t["controls"] = ""
            t["preload"] = "metadata"
        for attr in ("href", "src", "poster"):
            if t.get(attr):
                v = t[attr].strip()
                if re.match(r"^\s*(javascript|vbscript|data):", v, re.I):
                    del t[attr]
                else:
                    t[attr] = localize(v)
    # "link to media file" wrappers: <a href=X><img src=X></a> -> just the image
    for a in soup.find_all("a"):
        imgs = a.find_all("img")
        if len(imgs) == 1 and not a.get_text(strip=True) and a.get("href", "").startswith("/media/") \
                and a["href"] == imgs[0].get("src"):
            a.unwrap()
    for t in soup.find_all(["div", "span", "font", "section", "article", "center", "o:p", "u"]):
        t.unwrap()
    for br in reversed(soup.find_all("br")):
        nxt = br.next_sibling
        while nxt is not None and isinstance(nxt, str) and not nxt.strip():
            nxt = nxt.next_sibling
        if nxt is None or getattr(nxt, "name", None) in BLOCKS or \
                getattr(nxt, "name", None) == "br" and nxt.next_sibling is None:
            br.decompose()
    for p in soup.find_all("p"):
        if not p.get_text(strip=True).replace("\xa0", "") and not p.find(["img", "iframe", "video"]):
            p.decompose()
    body = soup.body or soup
    out = "".join(str(c) for c in body.contents)
    if MALWARE_RE.search(out):
        out = "\n".join(l for l in out.split("\n") if not MALWARE_RE.search(l))
    return out


def to_markdown(h):
    # pandoc drops iframes/videos: protect them with placeholders
    frames = []
    def stash(m):
        frames.append('<div class="embed' + (' video' if m.group(1).lower() == "video" else '') + '">'
                      + m.group(0) + '</div>')
        return f"<p>EMBEDPLACEHOLDER{len(frames) - 1}X</p>"
    h = re.sub(r"<(iframe|video)\b.*?</\1>", stash, h, flags=re.S | re.I)
    r = subprocess.run(["pandoc", "-f", "html-native_divs-native_spans", "-t", "gfm+raw_html", "--wrap=none"],
                       input=h, capture_output=True, text=True, check=True)
    md = re.sub(r"EMBEDPLACEHOLDER(\d+)X", lambda m: "\n" + frames[int(m.group(1))] + "\n", r.stdout)
    prev = None
    while prev != md:  # a hard break closing a paragraph would render as a literal "\"
        prev, md = md, re.sub(r"(?<!\\)\\(\n\s*\n|\n?\Z)", r"\1", md)
    return md


def fm(d):
    lines = ["---"]
    for k, v in d.items():
        if v in (None, "", []):
            continue
        lines.append(f"{k}: {json.dumps(v, ensure_ascii=False)}")
    lines.append("---")
    return "\n".join(lines) + "\n\n"


def file_slug(slug):
    s = unquote(slug)
    while len(s.encode()) > 150:
        s = s[:-1]
    return s


# ---------------------------------------------------------------- media output
def process_one(job):
    rel, src = job
    dst = os.path.join(MEDIA_OUT, rel)
    if os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(src):
        return rel, os.path.getsize(dst), "kept"
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if rel.lower().endswith(IMAGE_EXT):
        try:
            from PIL import Image, ImageOps
            im = Image.open(src)
            im = ImageOps.exif_transpose(im)
            fmt = "PNG" if rel.lower().endswith(".png") else "WEBP" if rel.lower().endswith(".webp") else "JPEG"
            if fmt == "JPEG" and im.mode not in ("RGB", "L"):
                im = im.convert("RGB")
            im.thumbnail((MAX_SIDE, MAX_SIDE))
            tmp = dst + ".tmp"
            if fmt == "JPEG":
                im.save(tmp, "JPEG", quality=JPEG_Q, optimize=True, progressive=True)
            elif fmt == "PNG":
                im.save(tmp, "PNG", optimize=True)
            else:
                im.save(tmp, "WEBP", quality=JPEG_Q)
            if os.path.getsize(tmp) < os.path.getsize(src):
                os.replace(tmp, dst)
                return rel, os.path.getsize(dst), "optimised"
            os.remove(tmp)
        except Exception as e:  # unreadable image: publish as-is
            print("  image fallback:", rel, e, flush=True)
    shutil.copy2(src, dst)
    return rel, os.path.getsize(dst), "copied"


# ---------------------------------------------------------------- main
def main():
    for d in ("posts", "categories", "tags"):
        shutil.rmtree(os.path.join(CONTENT, d), ignore_errors=True)
    os.makedirs(os.path.join(CONTENT, "posts"))
    cats = {c["id"]: c for c in load("categories")}
    tags = {t["id"]: t for t in load("tags")}
    users = {u["id"]: u["name"] for u in load("users")}
    media = {m["id"]: m for m in load("media")}
    posts = load("posts")
    pages = load("pages")

    def cat_slug(c):
        s = unquote(c["slug"])
        return CAT_RENAME.get(s, s)

    # old -> new URL maps (built before any content is converted)
    keep_posts = []
    excluded = []
    for p in posts:
        title = text(p["title"]["rendered"])
        if p["date"][:10] > SPAM_AFTER or SPAM_RE.search(unquote(p["slug"])) and SPAM_RE.search(title):
            excluded.append(f"{p['id']}\t{p['date']}\t{p['link']}")
            continue
        new = f"/{p['date'][:4]}/{p['date'][5:7]}/{unquote(p['slug'])}/"
        OLD2NEW[path_of(p["link"])] = new
        BY_SLUG[unquote(p["slug"])] = new
        BY_ID[str(p["id"])] = new
        keep_posts.append(p)
    for c in cats.values():
        OLD2NEW[path_of(c["link"])] = f"/category/{cat_slug(c)}/"
    for t in tags.values():
        OLD2NEW[path_of(t["link"])] = f"/tag/{unquote(t['slug'])}/"

    used_cats, used_tags = set(), set()
    seen_files = set()
    for p in keep_posts:
        title = text(p["title"]["rendered"])
        md = to_markdown(clean_html(p["content"]["rendered"]))
        if MALWARE_RE.search(md):
            raise SystemExit(f"malware text survived in post {p['id']}")
        feat = media.get(p.get("featured_media"))
        image = localize(feat["source_url"]) if feat else None
        summary = re.sub(r"\s*(\[(&hellip;|…|\.\.\.)\]|Read More|Continue reading.*)$", "…",
                         text(p["excerpt"]["rendered"]))
        used_cats.update(c for c in p["categories"] if c in cats)
        used_tags.update(t for t in p["tags"] if t in tags)
        front = {
            "title": title,
            "date": p["date"] + "+05:30",
            "lastmod": p["modified"] + "+05:30",
            "slug": unquote(p["slug"]),
            "aliases": [path_of(p["link"])],
            "author": users.get(p["author"]),
            "categories": [cat_slug(cats[c]) for c in p["categories"] if c in cats],
            "tags": [unquote(tags[t]["slug"]) for t in p["tags"] if t in tags],
            "image": image if image and image.startswith("/media/") else None,
            "summary": summary[:400],
        }
        d = os.path.join(CONTENT, "posts", p["date"][:4])
        os.makedirs(d, exist_ok=True)
        name = file_slug(p["slug"])
        while name in seen_files:
            name += "-2"
        seen_files.add(name)
        with open(os.path.join(d, name + ".md"), "w") as f:
            f.write(fm(front) + md)
    with open(os.path.join(SCRAPE, "excluded.txt"), "w") as f:
        f.write("\n".join(excluded) + "\n")
    print("posts written:", len(keep_posts), "excluded:", len(excluded))

    for kind, terms, used in (("categories", cats, used_cats), ("tags", tags, used_tags)):
        for t in terms.values():
            if t["id"] not in used:
                continue
            slug = cat_slug(t) if kind == "categories" else unquote(t["slug"])
            d = os.path.join(CONTENT, kind, slug)
            os.makedirs(d, exist_ok=True)
            parent = terms.get(t.get("parent"))
            with open(os.path.join(d, "_index.md"), "w") as f:
                f.write(fm({"title": html.unescape(t["name"]), "slug": slug,
                            "description": text(t.get("description")),
                            "parent": cat_slug(parent) if parent and kind == "categories" else None,
                            "aliases": [path_of(t["link"])]}))
    print("categories:", len(used_cats), "tags:", len(used_tags))

    for pg in pages:
        if pg["slug"] not in PAGES_KEEP:
            continue
        soup = BeautifulSoup(open(os.path.join(SCRAPE, "html", pg["slug"] + ".html")).read(), "lxml")
        node = soup.select_one(".single-page-content") or soup.select_one("#content") or soup.body
        md = to_markdown(clean_html(str(node)))
        if pg["slug"] == "contact":
            # the WordPress contact form cannot work on a static site; reuse the
            # contact details and map published on the original homepage instead
            home = BeautifulSoup(open(os.path.join(SCRAPE, "html", "home.html")).read(), "lxml")
            row = next(r for r in home.select(".vc_row") if "Visit us" in r.get_text())
            md = to_markdown(clean_html(str(row)))
        if MALWARE_RE.search(md):
            raise SystemExit(f"malware text survived in page {pg['slug']}")
        with open(os.path.join(CONTENT, pg["slug"] + ".md"), "w") as f:
            f.write(fm({"title": text(pg["title"]["rendered"]), "date": pg["date"] + "+05:30",
                        "lastmod": pg["modified"] + "+05:30", "layout": "static"}) + md)
    print("pages written")

    # every PDF in the library is published and listed on /documents/
    by_post = {p["id"]: p for p in keep_posts}
    docs = []
    for m in media.values():
        if m.get("mime_type") != "application/pdf":
            continue
        mm = UPLOAD_RE.match(unquote(urlsplit(m.get("source_url", "")).path))
        url = media_for(mm.group(1)) if mm else None
        if not url:
            continue
        parent = by_post.get(m.get("post"))
        docs.append((m["date"], text(m["title"]["rendered"]) or os.path.basename(url), url,
                     (text(parent["title"]["rendered"]), OLD2NEW[path_of(parent["link"])]) if parent else None))
    docs.sort(reverse=True)
    body, year = [], None
    for date, title, url, parent in docs:
        if date[:4] != year:
            year = date[:4]
            body.append(f"\n## {year}\n")
        size = os.path.getsize(FILES[url[len("/files/"):]]) / 1e6
        line = f"- [{title}]({url}) <small>(PDF, {size:.1f} MB)</small>"
        if parent:
            line += f" — from [{parent[0]}]({parent[1]})"
        body.append(line)
    with open(os.path.join(CONTENT, "documents.md"), "w") as f:
        f.write(fm({"title": "Documents", "layout": "static",
                    "description": "Reports, resolutions, books and other documents published by the AIKS."})
                + "Reports, conference documents, books and other publications of the All India Kisan Sabha.\n"
                + "\n".join(body) + "\n")
    print("documents listed:", len(docs))

    # media referenced from site config / data files
    for cfg in (os.path.join(SITE, "hugo.toml"), os.path.join(SITE, "data", "home.yaml")):
        s = open(cfg).read()
        s2 = re.sub(r"/wp-content/uploads/[^\"'\s]+", lambda m: localize(m.group(0)), s)
        s2 = re.sub(r"/media/([^\"'\s]+)", lambda m: media_for(m.group(1)) or m.group(0), s2)
        s2 = re.sub(r"/category/(?:[^/\s\"']+/)*([^/\s\"']+)/", lambda m: f"/category/{CAT_RENAME.get(m.group(1), m.group(1))}/", s2)
        if s2 != s:
            open(cfg, "w").write(s2)

    # write the media files (incremental, parallel); remove ones no longer used
    os.makedirs(MEDIA_OUT, exist_ok=True)
    total, stats = 0, {}
    with ProcessPoolExecutor() as ex:
        for rel, size, how in ex.map(process_one, sorted(NEEDED.items()), chunksize=16):
            total += size
            stats[how] = stats.get(how, 0) + 1
    removed = 0
    for dp, _, fs in os.walk(MEDIA_OUT):
        for f in fs:
            rel = os.path.relpath(os.path.join(dp, f), MEDIA_OUT)
            if rel not in NEEDED:
                os.remove(os.path.join(dp, f))
                removed += 1
    print(f"media: {len(NEEDED)} files, {total / 1e9:.2f} GB {stats} (removed {removed} stale)")

    # stage documents for upload as release assets
    os.makedirs(FILES_OUT, exist_ok=True)
    for name, src in FILES.items():
        dst = os.path.join(FILES_OUT, name)
        if not os.path.exists(dst) or os.path.getsize(dst) != os.path.getsize(src):
            shutil.copy2(src, dst)
    for f in os.listdir(FILES_OUT):
        if f not in FILES:
            os.remove(os.path.join(FILES_OUT, f))
    with open(os.path.join(FILES_OUT, "..", "data", "files.json"), "w") as f:
        json.dump(sorted(FILES), f, indent=0)
    print(f"documents staged in files/: {len(FILES)} files, "
          f"{sum(os.path.getsize(v) for v in FILES.values()) / 1e9:.2f} GB")


if __name__ == "__main__":
    main()
