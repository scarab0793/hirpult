#!/usr/bin/env python3
"""Hírpult statikus oldalgenerátor.

Bemenet:  data/editorial.json (szerkesztett cikkek), data/legacy.json (régi, beágyazott cikkek),
          data/news.json (RSS-fejlécek).
Kimenet:  a repó gyökerébe: index.html, cikkek/, cikk/, rovat/, tech/, megyei/, idojaras/, kereses/,
          assets/, feed.xml, sitemap.xml, robots.txt, search-index.json, 404.html.
Csak a standard könyvtárat használja (a logó-képhez opcionálisan a Pillow-t). Egy ismételt futás ugyanazt
az eredményt adja, és csak a ténylegesen megváltozott fájlokat írja át.
"""
import datetime as dt
import hashlib
import html
import json
import re
import shutil
import sys
import unicodedata
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "scripts" / "site"
BASE = "https://hirpult.com"
SITE = "Hírpult"
TAGLINE = "Magyar hírek, szubjektív nézőponttal"
PER_PAGE = 24
MANAGED = ["cikk", "cikkek", "rovat", "tech", "megyei", "idojaras", "kereses"]

RUBRICS = ["Belpolitika", "Gazdaság", "Külföld", "Közélet", "Sport", "Kultúra"]
TECH_CATS = {"Tech", "Technológia", "Tudomány"}
MONTHS = {"jan.": 1, "febr.": 2, "márc.": 3, "ápr.": 4, "máj.": 5, "jún.": 6, "júl.": 7, "aug.": 8,
          "szept.": 9, "okt.": 10, "nov.": 11, "dec.": 12}
HU_MONTH = ["", "január", "február", "március", "április", "május", "június", "július", "augusztus",
            "szeptember", "október", "november", "december"]
HU_DAY = ["hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat", "vasárnap"]
COUNTIES = ["Bács-Kiskun", "Baranya", "Békés", "Borsod-Abaúj-Zemplén", "Budapest", "Csongrád-Csanád",
            "Fejér", "Győr-Moson-Sopron", "Hajdú-Bihar", "Heves", "Jász-Nagykun-Szolnok",
            "Komárom-Esztergom", "Nógrád", "Pest", "Somogy", "Szabolcs-Szatmár-Bereg", "Tolna", "Vas",
            "Veszprém", "Zala"]

esc = html.escape


def slug(s):
    s = unicodedata.normalize("NFD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def load(path, default):
    p = ROOT / path
    if not p.exists():
        return default
    return json.loads(p.read_text("utf-8"))


def url_key(u):
    u = str(u or "").strip().lower()
    u = re.sub(r"^https?://(www\.)?", "", u)
    u = re.sub(r"[?#].*$", "", u)
    return u.rstrip("/")


def parse_dt(item, now):
    pa = item.get("published_at")
    if pa:
        try:
            d = dt.datetime.fromisoformat(pa.replace("Z", "+00:00"))
            if d.tzinfo is None:
                d = d.replace(tzinfo=dt.timezone.utc)
            return d
        except ValueError:
            pass
    m = re.match(r"^(\S+)\s+(\d{1,2})", str(item.get("time") or ""))
    if m and m.group(1) in MONTHS:
        mon, day = MONTHS[m.group(1)], int(m.group(2))
        year = now.year if mon <= now.month + 1 else now.year - 1
        try:
            return dt.datetime(year, mon, day, 12, 0, tzinfo=dt.timezone.utc)
        except ValueError:
            pass
    return dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)


def https(u):
    u = str(u or "").strip()
    return u if u.startswith("https://") else ""


# ----------------------------------------------------------------------------- adatok
def collect(now):
    legacy = load("data/legacy.json", {})
    editorial = load("data/editorial.json", {}).get("items", [])
    news = load("data/news.json", {}).get("items", [])

    by_id = {}
    for i in legacy.get("items", []) + legacy.get("county", []):
        by_id[i["id"]] = dict(i)
    legacy_urls = {url_key(s[1]) for i in by_id.values() for s in (i.get("src") or []) if len(s) > 1}
    for i in editorial:
        if not isinstance(i, dict) or not i.get("id") or not i.get("t") or not i.get("src"):
            continue
        if i["id"] in by_id:  # a szerkesztett változat felülírja a régit, az üres op/cav nem töröl
            base = by_id[i["id"]]
            x = dict(i)
            for k in ("op", "cav"):
                if not x.get(k):
                    x.pop(k, None)
            by_id[i["id"]] = {**base, **x}
            continue
        if any(url_key(s[1]) in legacy_urls for s in i["src"] if len(s) > 1):
            continue
        by_id[i["id"]] = dict(i)

    articles, seen_urls = [], set()
    for i in by_id.values():
        p = [x for x in (i.get("p") or []) if isinstance(x, str) and x.strip()]
        if not p or not i.get("t") or not i.get("src"):
            continue
        county = bool(i.get("m")) or i.get("r") == "Megyei"
        if county and not i.get("m"):
            continue
        # a rövid, automatikus megyei elemek (RSS-ből) nem teljes cikkek
        if county and i.get("ai_edited") and len(" ".join(p)) < 800:
            continue
        i["p"] = p
        i["_dt"] = parse_dt(i, now)
        i["_county"] = i["m"] if county else ""
        i["_tech"] = (not county) and (i.get("c") in TECH_CATS)
        if county:
            i["_sec"] = "Megyei"
        elif i["_tech"]:
            i["_sec"] = "Tech"
        else:
            i["_sec"] = i.get("r") if i.get("r") in RUBRICS else "Közélet"
        i["_slug"] = i["id"] if re.fullmatch(r"[a-z0-9-]+", i["id"]) else slug(i["id"]) + "-" + hashlib.sha1(i["id"].encode()).hexdigest()[:6]
        i["_url"] = "/cikk/%s/" % i["_slug"]
        articles.append(i)
        for s in i["src"]:
            if len(s) > 1:
                seen_urls.add(url_key(s[1]))
    articles.sort(key=lambda a: a["_dt"], reverse=True)

    stream = []
    for n in news:
        if not isinstance(n, dict) or not n.get("t") or not n.get("src"):
            continue
        link = https(n["src"][0][1]) if n["src"] and len(n["src"][0]) > 1 else ""
        if not link or url_key(link) in seen_urls:
            continue
        stream.append({"t": n["t"], "u": link, "src": n["src"][0][0], "m": n.get("m") or "",
                       "r": n.get("r") or "", "_dt": parse_dt(n, now)})
    stream.sort(key=lambda a: a["_dt"], reverse=True)
    return articles, stream


# ----------------------------------------------------------------------------- HTML-elemek
def day_label(d):
    return "%d. %s %d., %s" % (d.year, HU_MONTH[d.month], d.day, HU_DAY[d.weekday()])


def short_date(a):
    t = a.get("time")
    if t:
        return t
    d = a["_dt"]
    return "%s %d." % ([k for k, v in MONTHS.items() if v == d.month][0], d.day)


def st_html(a):
    s = a.get("st") or ""
    cls = "c" if s == "Megerősített" else "u"
    return '<span class="st %s">%s</span>' % (cls, esc(s)) if s else ""


def thumb(a, cls="", eager=False):
    sec = a["_sec"]
    img = https(a.get("img"))
    label = a.get("_county") or sec
    inner = ""
    noimg = " noimg"
    if img:
        noimg = ""
        inner = ('<img src="%s" alt="" %s decoding="async" referrerpolicy="no-referrer" '
                 "onerror=\"this.parentNode.classList.add('noimg');this.remove()\">" % (esc(img), 'fetchpriority="high"' if eager else 'loading="lazy"'))
    return '<div class="thumb%s%s" data-label="%s">%s</div>' % (noimg, cls, esc(label), inner)


def card(a):
    return ('<a class="card" data-r="%s" href="%s">%s<span class="kicker">%s%s</span><h3>%s</h3><p>%s</p>'
            '<span class="meta"><span>%s</span>%s</span></a>') % (
        esc(a["_sec"]), a["_url"], thumb(a), esc(a["_sec"]),
        (" · " + esc(a["_county"])) if a["_county"] else (" · " + esc(a["c"]) if a.get("c") and a["c"] not in ("Hírpult",) and a["_sec"] != "Tech" else ""),
        esc(a["t"]), esc(a.get("s", "")), esc(short_date(a)), st_html(a))


def mini(a):
    return ('<a class="mini" data-r="%s" href="%s">%s<div><span class="kicker">%s</span><h3>%s</h3>'
            '<span class="meta"><span>%s</span></span></div></a>') % (
        esc(a["_sec"]), a["_url"], thumb(a), esc(a["_sec"]), esc(a["t"]), esc(short_date(a)))


def lead(a):
    return ('<a class="lead" data-r="%s" href="%s">%s<span class="kicker">%s</span><h2>%s</h2><p>%s</p>'
            '<span class="meta"><span>%s</span>%s</span></a>') % (
        esc(a["_sec"]), a["_url"], thumb(a, eager=True), esc(a["_sec"]), esc(a["t"]), esc(a.get("s", "")),
        esc(short_date(a)), st_html(a))


def stream_html(items, title="Hírfolyam", note="Más szerkesztőségek friss címei. A kattintás az eredeti cikkre visz.", limit=30):
    if not items:
        return ""
    lis = "".join(
        '<li><a href="%s" target="_blank" rel="noopener noreferrer">%s</a><span class="meta"><span>%s</span><span>%s</span></span></li>'
        % (esc(s["u"]), esc(s["t"]), esc(s["src"]), esc(clock(s["_dt"]))) for s in items[:limit])
    return '<aside class="rail" aria-label="%s"><h2>%s</h2><p class="note">%s</p><ul class="stream">%s</ul></aside>' % (
        esc(title), esc(title), esc(note), lis)


def clock(d):
    d = d.astimezone(dt.timezone(dt.timedelta(hours=1)))
    return "%s %d. %02d:%02d" % ([k for k, v in MONTHS.items() if v == d.month][0], d.day, d.hour, d.minute)


def pager(base, page, pages):
    if pages <= 1:
        return ""

    def href(n):
        return base if n == 1 else "%soldal/%d/" % (base, n)

    nums = [1] + [n for n in range(page - 2, page + 3) if 1 < n < pages] + [pages]
    out, last = [], 0
    for n in sorted(set(nums)):
        if n - last > 1:
            out.append('<span class="gap">…</span>')
        out.append('<span aria-current="page">%d</span>' % n if n == page else '<a href="%s">%d</a>' % (href(n), n))
        last = n
    prev = '<a href="%s" rel="prev">← Újabb</a>' % href(page - 1) if page > 1 else ""
    nxt = '<a href="%s" rel="next">Régebbi →</a>' % href(page + 1) if page < pages else ""
    return '<nav class="pager" aria-label="Lapozás">%s%s%s</nav>' % (prev, "".join(out), nxt)


NAV = [("/", "Országos", "home"), ("/tech/", "Tech", "tech"), ("/megyei/", "Megyei hírek", "megyei"),
       ("/idojaras/", "Időjárás", "idojaras")]


def chips(items, current):
    return '<nav class="chips" aria-label="Szűrők">%s</nav>' % "".join(
        '<a class="chip"%s href="%s">%s%s</a>' % (
            ' aria-current="page"' if key == current else "", href, esc(label),
            "<small>%s</small>" % n if n is not None else "") for key, href, label, n in items)


def page(title, desc, path, body, active, sub="", og_image=None, extra_head="", article=False, noindex=False):
    full_title = title if title == SITE else "%s – %s" % (title, SITE)
    canon = BASE + path
    og = https(og_image) or BASE + "/assets/og.png"
    nav = "".join('<a href="%s"%s>%s</a>' % (h, ' aria-current="page"' if k == active else "", esc(l)) for h, l, k in NAV)
    return """<!doctype html>
<html lang="hu"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>%(title)s</title><meta name="description" content="%(desc)s">
<link rel="canonical" href="%(canon)s">%(robots)s
<meta property="og:site_name" content="%(site)s"><meta property="og:type" content="%(otype)s"><meta property="og:locale" content="hu_HU">
<meta property="og:title" content="%(title)s"><meta property="og:description" content="%(desc)s"><meta property="og:url" content="%(canon)s"><meta property="og:image" content="%(og)s">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#1f4fe0"><link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="alternate" type="application/rss+xml" title="%(site)s" href="/feed.xml">
<script>try{var t=localStorage.getItem("hp-theme");if(!t)t=matchMedia("(prefers-color-scheme:dark)").matches?"dark":"light";document.documentElement.setAttribute("data-theme",t)}catch(e){}</script>
<link rel="stylesheet" href="/assets/site.css?v=%(cssv)s">%(extra)s</head>
<body><a class="skip" href="#main">Ugrás a tartalomra</a>
<header class="top"><div class="wrap"><div class="bar">
<a class="logo" href="/" aria-label="Hírpult – főoldal">Hír<i>pult</i></a><span class="tag-line">%(tag)s</span>
<nav class="nav" aria-label="Fő nézetek">%(nav)s</nav>
<div class="tools"><form class="sbox" action="/kereses/" role="search"><input name="q" type="search" placeholder="Keresés" aria-label="Keresés a hírekben"><button aria-label="Keresés" type="submit"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg></button></form>
<button class="ibtn" id="theme" type="button" aria-label="Sötét/világos téma"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg></button></div>
</div></div>%(sub)s</header>
<main id="main" class="wrap">%(body)s</main>
<footer><div class="wrap"><div class="cols"><span>Ahol a források eltérnek egymástól, a cikk külön jelzi. A képek jogosultja az eredeti kiadó.</span>
<span><a href="/feed.xml">RSS</a> · <a href="/kereses/">Keresés</a> · <a href="/cikkek/">Archívum</a></span></div></div></footer>
<script src="/assets/site.js?v=%(jsv)s" defer></script></body></html>
""" % dict(title=esc(full_title), desc=esc(desc), canon=esc(canon), site=SITE, og=esc(og),
           otype="article" if article else "website", cssv=ASSET_V["css"], jsv=ASSET_V["js"], extra=extra_head,
           robots='\n<meta name="robots" content="noindex">' if noindex else "", tag=esc(TAGLINE), nav=nav,
           sub=("<div class=\"sub\"><div class=\"wrap\">%s</div></div>" % sub) if sub else "", body=body)


ASSET_V = {"css": "", "js": ""}


# ----------------------------------------------------------------------------- oldalak
def home_page(arts, stream):
    nat = [a for a in arts if a["_sec"] in RUBRICS]
    tech = [a for a in arts if a["_sec"] == "Tech"]
    megy = [a for a in arts if a["_sec"] == "Megyei"]
    pick = [a for a in nat[:5] if https(a.get("img"))][:1] or nat[:1]
    lead_a = pick[0] if pick else None
    rest = [a for a in nat if a is not lead_a]
    side, grid = rest[:4], rest[4:22]
    body = ""
    if lead_a:
        body += '<section class="hero" aria-label="Kiemelt hírek">%s<div class="side">%s</div></section>' % (
            lead(lead_a), "".join(mini(a) for a in side))
    nat_stream = [s for s in stream if not s["m"]]
    body += '<div class="layout"><div><div class="sect-h"><h2>Legfrissebb</h2><a href="/cikkek/">Teljes archívum →</a></div><div class="grid">%s</div>' % "".join(card(a) for a in grid)
    if tech:
        body += '<div class="sect-h"><h2>Tech</h2><a href="/tech/">Összes tech hír →</a></div><div class="strip">%s</div>' % "".join(card(a) for a in tech[:3])
    if megy:
        body += '<div class="sect-h"><h2>Megyei hírek</h2><a href="/megyei/">Összes megyei hír →</a></div><div class="strip">%s</div>' % "".join(card(a) for a in megy[:3])
    body += "</div>%s</div>" % stream_html(nat_stream)
    return page(SITE, TAGLINE + ". Friss hírek forráscikkek alapján, külön szubjektív nézőponttal.", "/", body, "home",
                sub=rubric_chips(arts, ""),
                og_image=lead_a.get("img") if lead_a else None)


def rubric_chips(arts, current):
    items = [("all", "/cikkek/", "Mind", None)]
    for r in RUBRICS:
        n = sum(1 for a in arts if a["_sec"] == r)
        items.append((r, "/rovat/%s/" % slug(r), r, n))
    return chips(items, current)


def listing(path_base, title, intro, arts, active, sub, stream_items=None, per_page=PER_PAGE):
    pages = max(1, -(-len(arts) // per_page))
    out = {}
    for n in range(1, pages + 1):
        chunk = arts[(n - 1) * per_page:n * per_page]
        grid = '<div class="grid">%s</div>' % "".join(card(a) for a in chunk) if chunk else '<p class="empty">Még nincs ilyen hír.</p>'
        main_col = "<h1 class=\"page-h\">%s</h1>%s%s%s" % (esc(title), ('<p class="lead-p">%s</p>' % esc(intro)) if intro else "", grid, pager(path_base, n, pages))
        body = ('<div class="layout"><div>%s</div>%s</div>' % (main_col, stream_html(stream_items))) if stream_items else main_col
        path = path_base if n == 1 else "%soldal/%d/" % (path_base, n)
        t = title if n == 1 else "%s – %d. oldal" % (title, n)
        out[path] = page(t, intro or title, path, body, active, sub=sub)
    return out


def article_page(a, arts):
    sec = a["_sec"]
    img = https(a.get("img"))
    sec_url = {"Tech": "/tech/", "Megyei": "/megyei/%s/" % slug(a["_county"]) if a["_county"] else "/megyei/"}.get(sec, "/rovat/%s/" % slug(sec))
    crumb = '<a class="crumb" href="%s">← %s%s</a>' % (sec_url, esc(sec), (" · " + esc(a["_county"])) if a["_county"] else "")
    fig = ""
    if img:
        link = https(a.get("imgl")) or https(a["src"][0][1] if a["src"] and len(a["src"][0]) > 1 else "")
        cap = (esc(a["cred"]) + " · ") if a.get("cred") else "Kép: "
        fig = ('<figure class="ph"><div class="imgbox"><img src="%s" alt="%s" referrerpolicy="no-referrer" onerror="this.closest(\'figure\').remove()"></div>'
               '<figcaption>%s%s – az eredeti cikkből%s. A kép jogosultja az eredeti kiadó.</figcaption></figure>') % (
            esc(img), esc(a["t"]), cap, esc(a.get("imgs") or ""),
            (', <a href="%s" target="_blank" rel="noopener noreferrer">megtekintés a forrásnál</a>' % esc(link)) if link else "")
    paras = "".join("<p>%s</p>" % esc(p) for p in a["p"])
    op = '<div class="box op"><b>Szubjektív nézőpont</b>%s</div>' % esc(a["op"]) if a.get("op") else ""
    cav = '<div class="box cav"><b>Amit érdemes tudni</b>%s</div>' % esc(a["cav"]) if a.get("cav") else ""
    srcs = "".join('<li><a href="%s" target="_blank" rel="noopener noreferrer">%s</a></li>' % (esc(https(s[1])), esc(s[0]))
                   for s in a["src"] if len(s) > 1 and https(s[1]))
    url = BASE + a["_url"]
    share = ('<div class="share"><button class="btn" type="button" data-copy="%s">Link másolása</button>'
             '<a class="btn" target="_blank" rel="noopener noreferrer" href="https://www.facebook.com/sharer/sharer.php?u=%s">Facebook</a>'
             '<a class="btn" target="_blank" rel="noopener noreferrer" href="https://x.com/intent/post?url=%s&amp;text=%s">X</a></div>') % (
        esc(url), quote(url, safe=""), quote(url, safe=""), quote(a["t"], safe=""))
    related = [x for x in arts if x is not a and x["_sec"] == sec and (not a["_county"] or x["_county"] == a["_county"])][:3]
    rel = ('<div class="sect-h"><h2>További hírek</h2><a href="%s">Mind →</a></div><div class="strip">%s</div>' % (sec_url, "".join(card(x) for x in related))) if related else ""
    d = a["_dt"]
    jsonld = {"@context": "https://schema.org", "@type": "NewsArticle", "headline": a["t"][:110],
              "description": a.get("s", ""), "datePublished": d.isoformat(), "dateModified": d.isoformat(),
              "mainEntityOfPage": url, "inLanguage": "hu", "articleSection": sec,
              "author": {"@type": "Organization", "name": SITE},
              "publisher": {"@type": "Organization", "name": SITE, "url": BASE}}
    if img:
        jsonld["image"] = [img]
    extra = '\n<script type="application/ld+json">%s</script>' % json.dumps(jsonld, ensure_ascii=False).replace("</", "<\\/")
    body = ('<article class="art" data-r="%s">%s<div style="margin-top:14px"><span class="kicker">%s%s</span></div><h1>%s</h1>'
            '<div class="meta"><span>%s</span>%s</div><p class="lede" style="margin-top:18px">%s</p>%s<div class="body">%s</div>%s%s'
            '<div class="srcs"><b>Források</b><ul>%s</ul></div>%s</article>%s') % (
        esc(sec), crumb, esc(sec), (" · " + esc(a["_county"])) if a["_county"] else "", esc(a["t"]),
        esc(day_label(d)), st_html(a), esc(a.get("s", "")), fig, paras, op, cav, srcs, share, rel)
    return page(a["t"], a.get("s", "") or a["t"], a["_url"], body, "tech" if sec == "Tech" else "megyei" if sec == "Megyei" else "home",
                og_image=img, extra_head=extra, article=True)


def weather_page():
    body = ('<h1 class="page-h">Időjárás</h1><p class="lead-p">Élő előrejelzés az Open-Meteo szolgáltatásból; az adatok az Ön böngészőjébe töltődnek be. '
            'Hivatalos figyelmeztetésekért: <a href="https://www.met.hu/idojaras/veszelyjelzes/index.php" target="_blank" rel="noopener">HungaroMet</a>.</p>'
            '<div id="wxg" class="wxg"><p class="empty">Betöltés…</p></div>')
    return page("Időjárás", "Élő időjárás-előrejelzés nyolc magyar városra.", "/idojaras/", body, "idojaras")


def search_page():
    body = ('<h1 class="page-h">Keresés</h1><form class="bigsearch" onsubmit="return false"><input id="q" type="search" placeholder="Mit keres?" aria-label="Keresés" autocomplete="off"></form>'
            '<p id="rstatus" class="meta" style="margin-top:14px"></p><ol id="results" class="results"></ol>')
    return page("Keresés", "Keresés a Hírpult cikkeiben.", "/kereses/", body, "home", noindex=True)


def not_found():
    body = '<h1 class="page-h">Nincs ilyen oldal</h1><p class="lead-p">A keresett oldal nem található. <a href="/">Vissza a főoldalra</a> vagy <a href="/kereses/">keresés</a>.</p>'
    return page("Nem található", "A keresett oldal nem található.", "/404.html", body, "home", noindex=True)


def feed_xml(arts, now):
    items = []
    for a in arts[:40]:
        items.append("<item><title>%s</title><link>%s</link><guid isPermaLink=\"true\">%s</guid><pubDate>%s</pubDate><category>%s</category><description>%s</description></item>" % (
            esc(a["t"]), BASE + a["_url"], BASE + a["_url"], format_datetime(a["_dt"]), esc(a["_sec"]), esc(a.get("s", ""))))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel><title>%s</title><link>%s/</link><description>%s</description>'
            '<language>hu</language><lastBuildDate>%s</lastBuildDate>%s</channel></rss>\n') % (
        SITE, BASE, esc(TAGLINE), format_datetime(arts[0]["_dt"] if arts else now), "".join(items))


def sitemap_xml(paths_dates):
    rows = "".join("<url><loc>%s%s</loc>%s</url>" % (BASE, quote(p, safe="/%"), ("<lastmod>%s</lastmod>" % d) if d else "") for p, d in paths_dates)
    return '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">%s</urlset>\n' % rows


def make_og(path):
    if path.exists():
        return
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return
    w, h = 1200, 630
    im = Image.new("RGB", (w, h), "#0c0f15")
    dr = ImageDraw.Draw(im)
    for y in range(h):
        c = int(15 + 40 * y / h)
        dr.line([(0, y), (w, y)], fill=(12, c, 40 + int(70 * y / h)))
    dr.ellipse((820, -180, 1380, 380), fill=(31, 79, 224))
    font = None
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"):
        if Path(f).exists():
            font = ImageFont.truetype(f, 150)
            small = ImageFont.truetype(f, 44)
            break
    if font is None:
        font = small = ImageFont.load_default()
    dr.text((80, 210), "Hír", font=font, fill="white")
    wd = dr.textlength("Hír", font=font)
    dr.text((80 + wd, 210), "pult", font=font, fill=(126, 162, 255))
    dr.text((84, 420), TAGLINE, font=small, fill=(210, 216, 230))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, "PNG")


# ----------------------------------------------------------------------------- build
def main():
    now = dt.datetime.now(dt.timezone.utc)
    arts, stream = collect(now)
    if not arts:
        print("Nincs cikk, a generálás leáll.", file=sys.stderr)
        return 1

    (ROOT / "assets").mkdir(exist_ok=True)
    css = (SRC / "style.css").read_text("utf-8")
    js = (SRC / "app.js").read_text("utf-8")
    ASSET_V["css"] = hashlib.sha1(css.encode()).hexdigest()[:8]
    ASSET_V["js"] = hashlib.sha1(js.encode()).hexdigest()[:8]

    files = {}  # relatív út -> tartalom
    files["assets/site.css"] = css
    files["assets/site.js"] = js
    files["assets/favicon.svg"] = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="#1f4fe0"/>'
                                   '<text x="32" y="46" text-anchor="middle" font-family="Arial,sans-serif" font-weight="800" font-size="40" fill="#fff">H</text></svg>')
    files[".nojekyll"] = ""
    files["robots.txt"] = "User-agent: *\nAllow: /\nSitemap: %s/sitemap.xml\n" % BASE

    nat = [a for a in arts if a["_sec"] in RUBRICS]
    tech = [a for a in arts if a["_sec"] == "Tech"]
    megy = [a for a in arts if a["_sec"] == "Megyei"]
    sitemap = [("/", arts[0]["_dt"].date().isoformat())]

    files["index.html"] = home_page(arts, stream)

    def add(pages, lastmod=None):
        for p, h in pages.items():
            files[p.lstrip("/") + "index.html"] = h
            sitemap.append((p, lastmod))

    add(listing("/cikkek/", "Archívum", "Az összes országos cikk, a legfrissebbtől.", nat, "home", rubric_chips(arts, "all")))
    for r in RUBRICS:
        sel = [a for a in nat if a["_sec"] == r]
        add(listing("/rovat/%s/" % slug(r), r, "", sel, "home", rubric_chips(arts, r)), sel[0]["_dt"].date().isoformat() if sel else None)
    add(listing("/tech/", "Tech", "Technológia, tudomány, mesterséges intelligencia, kiberbiztonság.", tech, "tech", ""))

    counts = {c: sum(1 for a in megy if a["_county"] == c) for c in COUNTIES}
    def county_chips(cur):
        items = [("all", "/megyei/", "Mind", len(megy))] + [(c, "/megyei/%s/" % slug(c), c, counts[c]) for c in COUNTIES]
        return chips(items, cur)
    add(listing("/megyei/", "Megyei és helyi hírek", "Vármegyénként szűrhető helyi hírek.", megy, "megyei", county_chips("all"),
                stream_items=[s for s in stream if s["m"]]))
    for c in COUNTIES:
        sel = [a for a in megy if a["_county"] == c]
        add(listing("/megyei/%s/" % slug(c), c, "Helyi hírek: %s." % c, sel, "megyei", county_chips(c),
                    stream_items=[s for s in stream if s["m"] == c]))
    files["idojaras/index.html"] = weather_page(); sitemap.append(("/idojaras/", None))
    files["kereses/index.html"] = search_page()
    for a in arts:
        files["cikk/%s/index.html" % a["_slug"]] = article_page(a, arts)
        sitemap.append((a["_url"], a["_dt"].date().isoformat()))
    files["404.html"] = not_found()
    files["feed.xml"] = feed_xml(arts, now)
    files["sitemap.xml"] = sitemap_xml(sitemap)
    files["search-index.json"] = json.dumps(
        [{"t": a["t"], "s": a.get("s", ""), "r": a["_sec"] if not a["_county"] else "Megyei · " + a["_county"], "k": a["_sec"],
          "d": short_date(a), "u": a["_url"]} for a in arts], ensure_ascii=False, separators=(",", ":"))

    make_og(ROOT / "assets" / "og.png")

    # kiírás: csak a változott fájlok; a már nem létező generált oldalak törlése
    written = removed = 0
    for rel, content in files.items():
        p = ROOT / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists() and p.read_text("utf-8") == content:
            continue
        p.write_text(content, "utf-8")
        written += 1
    keep = {ROOT / r for r in files}
    for d in MANAGED:
        base = ROOT / d
        if base.exists():
            for f in base.rglob("*"):
                if f.is_file() and f not in keep:
                    f.unlink()
                    removed += 1
            for sub in sorted((x for x in base.rglob("*") if x.is_dir()), reverse=True):
                if not any(sub.iterdir()):
                    sub.rmdir()
    print("Cikk: %d (országos %d, tech %d, megyei %d), hírfolyam: %d, oldal: %d, írt: %d, törölt: %d" % (
        len(arts), len(nat), len(tech), len(megy), len(stream), len(files), written, removed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
