# kisansabha.org — static Hugo site

The website of the All India Kisan Sabha as a static site built with [Hugo](https://gohugo.io/). It was migrated from WordPress in November 2026.

| | |
|---|---|
| Posts | 1,413 (27 spam posts from the hacked WordPress site removed) |
| Pages | History, Constitution, Leadership, Library, Magazine, Contact, Documents, Agriculture in News, Struggles and Movements, Documents of the 32nd Conference |
| Taxonomies | 69 categories, 101 tags |
| Media | 2,834 images and videos in `static/media/` (about 0.5 GB, optimised to ≤1600 px) |
| Documents | 69 PDFs and e-books (about 0.5 GB), hosted as GitHub release assets |

## URLs

| What | URL |
|---|---|
| Post | `/YYYY/MM/slug/` |
| Category | `/category/slug/` |
| Tag | `/tag/slug/` |
| Page | `/history/`, `/contact/`, `/documents/` … |
| Image or video | `/media/YYYY/MM/file.jpg` |
| Document | `/files/YYYY-MM-file.pdf` (rewritten at build time, see below) |

Every old WordPress URL (for example `/aiks/press-releases/<slug>/` or `/category/aiks/press-releases/`) is a redirect page to the new URL, through `aliases:` in front matter, so existing links and search results keep working.

## Everyday use

```sh
hugo server          # local preview at http://localhost:1313/
hugo --minify        # build into public/
```

Every push to `main` builds and deploys automatically through GitHub Actions (`.github/workflows/pages.yml`).

### Adding a post

Create `content/posts/2026/my-post-slug.md`:

```yaml
---
title: "Title of the post"
date: "2026-12-01T10:00:00+05:30"
slug: "my-post-slug"
categories: ["press-releases"]   # folder names under content/categories/
tags: []
image: "/media/2026/12/photo.jpg" # optional; used for cards and social previews
summary: "One or two sentences for listings."
---

Text in Markdown…

![Caption](/media/2026/12/photo.jpg)
```

Put images in `static/media/YYYY/MM/`. Resize them to at most about 1,600 px before adding them, to keep the site small.

### Adding a PDF or e-book

Documents don't go in git, because they would push the site past GitHub Pages' 1 GB limit.

1. Copy the file into `files/` with a name like `2026-12-Peasants-Voice-Dec-2026.pdf`.
2. Upload it with `sh tools/upload_documents.sh`. This sends everything in `files/` to the repository's "documents" release.
3. Link to it in content as `/files/2026-12-Peasants-Voice-Dec-2026.pdf`, and add it to `content/documents.md`.

At build time `/files/...` links are rewritten to `params.filesBase` in `hugo.toml`, which is currently the release download URL.

### Other edits

* **Homepage blocks:** `data/home.yaml` holds the hero image, about text, publications, video, "Major Struggles" buttons and map.
* **Menus:** `hugo.toml`.
* **Theme:** `themes/aiks/`, with templates in `layouts/`, CSS in `assets/css/main.css` and JS in `assets/js/site.js`.

## Hosting and growth

GitHub Pages limits a published site to **1 GB**. That limit is fixed. The site itself (HTML plus `static/media`) is about 0.55 GB. Documents, which grow fastest at 20–40 MB per magazine issue, are kept off the site as release assets.

When the images outgrow GitHub Pages:

1. Upload `static/media/` to object storage such as Cloudflare R2, for example at `https://media.kisansabha.org`.
2. Set `params.mediaBase = "https://media.kisansabha.org"` in `hugo.toml`. Every `/media/...` link is rewritten at build time, and no content changes are needed.
3. Stop committing `static/media/`.

`params.filesBase` works the same way if the documents ever move.

### Going live on kisansabha.org

The test deployment is `https://vikasrawal.github.io/kisansabha/`. The site works from a sub-folder because every root-relative link is prefixed with the base URL's path at build time (`partial "url.html"` in templates, `partial "content.html"` for page content). Test builds are marked `noindex` and `robots.txt` blocks crawlers, so the copy doesn't compete with the real site in search results.

To switch over:

1. **Custom domain:** in the repository settings under Pages, set the custom domain to `kisansabha.org`.
2. **DNS:** point the domain at GitHub Pages: `A` records for `185.199.108.153`, `185.199.109.153`, `185.199.110.153` and `185.199.111.153`, and a `CNAME` for `www` to `vikasrawal.github.io`. A custom domain serves the site at the root, so the `/kisansabha/` prefix disappears automatically. Remove the old hosting records.
3. **HTTPS:** tick "Enforce HTTPS" once the certificate has been issued.
4. **Search engines:** the workflow builds with the Pages URL as base URL. Once that is `https://kisansabha.org/`, `noindex` disappears automatically.

## Migration archive and tools

The complete WordPress scrape is kept outside the repository in `../kisansabha-archive/`:

* `_scrape/json/`: REST API dumps of posts, pages, categories, tags, users and the media library
* `_scrape/html/`: script-free snapshots of the WordPress pages
* `_scrape/excluded.txt`: the spam posts that were dropped
* `wp-content/uploads/`: all 18,380 original uploads (3.5 GB), including unused files and thumbnails

The migration scripts are in `tools/`. Requirements: Python 3 with `requests`, `beautifulsoup4`, `lxml` and `Pillow`, plus `pandoc`.

```sh
python3 -I tools/fetch.py ../kisansabha-archive/_scrape                       # re-download JSON + snapshots
python3 -I tools/media.py ../kisansabha-archive/_scrape ../kisansabha-archive # re-download uploads (resumable)
python3 -I tools/convert.py ../kisansabha-archive .                           # regenerate content/, static/media/, files/
python3 -I tools/checklinks.py public [--base /kisansabha]                    # after a build: every internal link must resolve
```

> ⚠️ `convert.py` regenerates `content/posts`, `content/categories`, `content/tags`, the page files, `static/media` and `files/`. **Once the site is edited by hand, don't run it again.**

## ⚠️ Security note: the old WordPress site is compromised

The scrape found the following on the live site (as of 2026-11-27):

1. **Malware on every page.** The site appends an obfuscated script to every HTML and REST response. It looks up an address stored in a Polygon blockchain contract and loads a remote `api.php` script into visitors' browsers (the "EtherHiding" technique).
2. **Malware stored in the database.** About 220 older posts (2014–2017) carry injected `<script>` payloads, including loaders for `interseq.at/lom/api` and `interseq.at/lom2/api`.
3. **Spam posts.** 27 casino and gambling posts were published from 2025-09-17 to 2025-09-29 under the author account "Shubhojeet" (user ID 6), in the "Current" category.

None of this is in the static site: scripts, event handlers, comments and non-whitelisted iframes are stripped, the spam is excluded, and the build was scanned for leftovers.

Until the DNS is switched:

* Change the passwords of both WordPress users and the hosting, FTP and database accounts.
* Check `wp-content/themes`, `wp-content/plugins`, `wp-content/mu-plugins` and `wp-config.php` for injected code.

After the switch, take the WordPress install offline.

## Known differences from the original

* **Contact form:** the WordPress contact form can't work on a static site. The contact page shows office hours, phone and map instead. Formspree or similar can be added.
* **Social widgets:** the Twitter and Facebook widgets are replaced by plain links, so no third-party scripts are loaded.
* **"Agriculture in News":** this page is a frozen snapshot of what the RSS-aggregator plugin showed.
* **Video playlists:** WordPress video playlists are shown as a list of ordinary video players.
