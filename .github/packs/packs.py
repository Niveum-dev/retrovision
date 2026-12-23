#!/usr/bin/env python3
"""Build Retrovision's channel packs (site/packs/) from tools/packs.json and refresh the table in docs/channel-packs.md.

    python3 tools/packs.py            # build every pack, print the report, rewrite the table
    python3 tools/packs.py usa        # try one pack: print only, write nothing
    python3 tools/packs.py --look usa # a picture of every channel in the built playlist (needs ffmpeg), to look at
    python3 tools/packs.py --refresh  # what the site does by itself every day: new guides, moved addresses, no new names

A pack = a Free-TV/IPTV country list ("base"), whole groups of other official lists ("lists"), channels named one by
one from iptv-org ("take") and our own entries ("add"), minus skipNames / skipHosts / "skip", doubles and channels that
don't play. Kept though they don't play here: region-only ones, ones that played in the last 30 days
(tools/packs-seen.json), ones named in "keep". Out come our own playlist (site/packs/<id>.m3u), its programme guide
(<id>.xml.gz, from the "guide" sources; "guideMap" pins a channel to its guide, "" = it has none) and the pack file.
docs/channel-packs.md has the rules. Needs the network; not part of ./check.sh.
"""
import concurrent.futures as cf, datetime, gzip, html, json, os, re, sys, unicodedata, urllib.error, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = os.environ.get("PACKS_DIR") or os.path.join(ROOT, "site", "packs")  # the site's own daily run sets PACKS_DIR
DOC = os.path.join(ROOT, "docs", "channel-packs.md")
CFG = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "packs.json")))
FREETV = "https://raw.githubusercontent.com/Free-TV/IPTV/master/playlists/playlist_%s.m3u8"
IPTVORG = "https://iptv-org.github.io/iptv/countries/%s.m3u"
REGION = set()  # stream urls a list marks as playing only in its own country (Free-TV Ⓖ, iptv-org [Geo-blocked], TDTChannels GEO)
SEEN_FILE, GRACE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "packs-seen.json"), 30  # days a silent channel stays in its pack
SEEN = json.load(open(SEEN_FILE)) if os.path.exists(SEEN_FILE) else {}
WEB = re.compile(r"youtube\.com|youtu\.be|dailymotion\.com|twitch\.tv")


LABEL = {}  # stream address -> what its list says after the name, "(1080p) [Not 24/7]": shown in the app (owner, 2026-12-16)
HEIGHT = {}  # stream address -> its best picture, read while testing it, for lists that don't say
PARTTIME = set()  # channels their list marks "[Not 24/7]": silence proves nothing


def get(url, n=4096, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Retrovision pack check)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(n)


def opened(url):
    """(where it ended up, the start of it): a playlist whole, a piece of video just its beginning."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Retrovision pack check)"})
    with urllib.request.urlopen(req, timeout=8) as r:
        body = r.read(2048)
        if body.lstrip(b"\xef\xbb\xbf").startswith(b"#EXTM3U"):
            body += r.read(3 * 10 ** 6)  # a long rewind window makes a long list
        return r.geturl(), body.decode("utf8", "ignore")


def fold(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if c.isalnum())


def clean(name):  # iptv-org adds "(1080p) [Geo-blocked]"; Free-TV adds Ⓖ Ⓨ Ⓢ marks; TDTChannels " GEO"
    return re.sub(r"\s*(\(\d+p\)|\[[^\]]*\]|[ⒼⓎⓈ]|\bGEO$)", "", name).strip()


def details(name):
    """What clean() takes off, in iptv-org's own words: "(1080p) [Not 24/7]"."""
    return " ".join(re.findall(r"\(\d+p\)|\[[^\]]*\]", name) + (["[Geo-blocked]"] if re.search(r"Ⓖ|\bGEO$", name) else []))


def shown(name, url):
    d = LABEL.get(url, "")
    if not re.search(r"\(\d+p\)", d) and HEIGHT.get(url):
        d = ("(%dp) %s" % (HEIGHT[url], d)).strip()
    return (name + " " + d).strip()


def regional(name):
    return bool(re.search(r"Ⓖ|\[Geo-blocked\]|\bGEO$", name))


def channels(url):
    """[(name, extinf line without its name, extra lines, stream url)]"""
    out, cur = [], None
    for line in get(url, 10 ** 7, 25).decode("utf8", "ignore").splitlines():
        line = line.strip()
        if line.startswith("#EXTINF"):
            head, _, name = line.rpartition(",")
            name, geo = name.strip(), regional(name.strip())
            if "[Not 24/7]" in name:
                PARTTIME.add(fold(clean(name)))
            # the lists we mix number and group their channels differently: ours are in packs.json (groups)
            label = details(name)
            cur = [clean(name), re.sub(r'\s(tvg-chno|group-title|tvg-country)="[^"]*"', "", head), []]
        elif cur and line.startswith("#EXT"):
            cur[2].append(line)
        elif cur and line.startswith("http"):
            out.append((cur[0], cur[1], cur[2], line))
            if len(label) > len(LABEL.get(line, "")):
                LABEL[line] = label
            if geo:
                REGION.add(line)
            cur = None
    return out


def plays(url):
    if WEB.search(url):
        return "web"
    a = once(url)
    return a if a != "no" else once(url)  # a second try: one slow answer isn't a dead channel


def once(url):
    """ok = plays here; refused = its server answers but turns this country away (401 / 403 / 451); no = dead."""
    inside = False
    try:
        at, body = opened(url)
        inside = True
        for _ in range(3):  # the list of qualities, then the list of pieces, then a piece of video: each must be there
            if "#EXTM3U" not in body:
                break
            sizes = [int(h) for h in re.findall(r"RESOLUTION=\d+x(\d+)", body)]
            if sizes:
                HEIGHT[url] = max(sizes)
            parts = [l.strip() for l in body.splitlines() if l.strip() and not l.startswith("#")]
            if not parts:
                return "no"
            at, body = opened(urllib.parse.urljoin(at, parts[0] if "#EXT-X-STREAM-INF" in body else parts[-1]))
        return "ok" if body else "no"
    except urllib.error.HTTPError as e:
        if e.code not in (401, 403, 451):
            return "no"
        if inside:  # the list is open to everyone and the video isn't: how RTVE, Canal 13 (Chile) keep a channel at home
            REGION.add(url)
        return "refused"
    except Exception:
        return "no"


def allowed(c, named=False):
    return (named or not re.search(CFG["skipNames"], c[0], re.I)) and not re.search(CFG["skipHosts"], urllib.parse.urlparse(c[3]).netloc, re.I) and not re.search(CFG["skipUrls"], c[3], re.I)


def gather(p):
    found, missing, picked = [], [], set()  # picked = chosen by name by a person: the name filter isn't for them
    if p.get("base"):
        found += channels(FREETV % p["base"])
    for lst in p.get("lists", []):  # a whole list that carries only official streams (TDTChannels), by its groups
        raw = get(lst["url"], 10 ** 7, 25).decode("utf8", "ignore")
        groups = {}
        for head in re.findall(r"^#EXTINF[^\n]*", raw, re.M):
            g = re.search(r'group-title="([^"]*)"', head)
            groups[head.rpartition(",")[2].strip()] = g.group(1) if g else ""
        found += [c for c in channels(lst["url"]) if groups.get(c[0]) in lst["groups"] or
                  any(groups.get(k) in lst["groups"] for k in groups if clean(k) == c[0])]
    for a in p.get("add", []):  # the broadcaster's own address, when no list has it
        found.append((a["name"], '#EXTINF:-1 tvg-id="%s" tvg-logo="%s"' % (a["id"], a.get("logo", "")), [], a["url"]))
    for cc, names in p.get("take", {}).items():
        src = channels(IPTVORG % cc)
        for want in names:
            hits = [c for c in src if fold(c[0]) == fold(want)] or [c for c in src if fold(c[0]).startswith(fold(want))]
            hits = [c for c in hits if allowed(c)] or hits  # the broadcaster's own stream before a relay's
            picked.update(c[3] for c in hits[:1] if allowed(c, named=True) or want in p.get("anyway", []))
            (found.append(hits[0]) if hits else missing.append(want))
    ok = lambda c: allowed(c) or c[3] in picked
    return [c for c in found if ok(c)], [c[0] for c in found if not ok(c)], missing


def build(p):
    cand, skipped, missing = gather(p)
    with cf.ThreadPoolExecutor(16) as ex:
        res = list(ex.map(plays, [c[3] for c in cand]))
    keep, seen, dead, quiet = [], set(), [], []
    played = {fold(c[0]) for c, r in zip(cand, res) if r == "ok"}
    region = []
    for c, r in zip(cand, res):
        if r != "ok" and fold(c[0]) in played:
            continue  # the same channel from the other list plays: that one
        if r == "refused" and c[3] in REGION and not p.get("everywhere"):  # alive, only for viewers in its own country: they're who the pack is for
            region.append(c[0])
        elif r != "ok" and not recent(p, c[0]):
            dead.append(c[0])
            continue
        elif r != "ok":
            quiet.append(c[0])
        if fold(c[0]) not in seen and c[3] not in seen:
            seen.update([fold(c[0]), c[3]]); keep.append(c)
    if p.get("skip"):
        keep = [c for c in keep if not re.search(p["skip"], c[0], re.I)]
    first = [fold(n) for n in p.get("first", [])]  # the channels people look for, on the lowest numbers
    rank = lambda c: next((i for i, n in enumerate(first) if fold(c[0]).startswith(n)), len(first))
    names = p.get("names", {})  # what people call it, when the lists call it something else
    keep = [(names.get(c[0], c[0]), logo(c[1]), c[2], c[3]) for c in keep]
    region, quiet = [names.get(n, n) for n in region], [names.get(n, n) for n in quiet]
    keep.sort(key=rank)  # stable: the rest stay in the lists' order
    return dict(p=p, keep=keep, dead=dead, skipped=skipped, missing=missing, played=played,
                region=[n for n in region if any(c[0] == n for c in keep)],
                quiet=[n for n in quiet if any(c[0] == n for c in keep)])


def logo(head):
    """The apps can't draw SVG logos: Wikimedia makes the PNG of its own."""
    return re.sub(r"(upload\.wikimedia\.org/wikipedia/\w+)/(\w/\w\w)/([^\"/]+\.svg)(?=\")", r"\1/thumb/\2/\3/250px-\3.png", head)


def recent(p, name):
    """Silent now, but not gone: it played on a run in the last GRACE days, or the pack says to keep it."""
    if p.get("keep") and re.search(p["keep"], name, re.I):
        return True
    if fold(name) in PARTTIME and any(fold(n) == fold(name) for names in p.get("take", {}).values() for n in names):
        return True  # picked by name and not on all day
    if p["id"] not in SEEN:  # first run with this file: what the playlist has now played when it was built
        m3u = os.path.join(PACKS, p["id"] + ".m3u")
        if os.path.exists(m3u):
            day = datetime.date.fromtimestamp(os.path.getmtime(m3u)).isoformat()
            SEEN[p["id"]] = {fold(clean(l.rpartition(",")[2])): day for l in open(m3u) if l.startswith("#EXTINF")}
    day = SEEN.get(p["id"], {}).get(fold(name))
    return bool(day) and (datetime.date.today() - datetime.date.fromisoformat(day)).days <= GRACE


def remember(r):
    today, mine = datetime.date.today(), SEEN.setdefault(r["p"]["id"], {})
    for name in r["played"]:
        mine[name] = today.isoformat()
    for k in [k for k, d in mine.items() if (today - datetime.date.fromisoformat(d)).days > 3 * GRACE]:
        del mine[k]


EPG = "https://epgshare01.online/epgshare01/epg_ripper_%s.xml.gz"
_guides = {}


def guide_file(url):
    """{normalised name: (channel id, [programme xml])} of one XMLTV file (epgshare01 / TDTChannels), read once per run."""
    if url not in _guides:
        try:
            raw = get(url, 10 ** 9, 240)
            text = (gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw).decode("utf8", "ignore")
        except Exception as e:
            print("    guide %s: %s" % (url.rsplit("/", 1)[-1], e)); _guides[url] = {}; return {}
        # one file for every local station in the US is half a gigabyte: only the stations named in a guideMap are kept
        named = {v for p in CFG["packs"] for v in p.get("guideMap", {}).values()} if "US_LOCALS" in url else None
        progs = {}
        for m in re.finditer(r'<programme\b[^>]*\bchannel="([^"]+)"[^>]*>.*?</programme>', text, re.S):
            if named is None or m.group(1) in named:
                progs.setdefault(m.group(1), []).append(m.group(0))
        names = {}
        for cid, body in re.findall(r'<channel id="([^"]+)"[^>]*>(.*?)</channel>', text, re.S):
            if cid in progs:
                for n in [cid] + re.findall(r"<display-name[^>]*>([^<]+)<", body):
                    names.setdefault(gnorm(n), (cid, progs[cid]))
        _guides[url] = names
    return _guides[url]


def gnorm(s):
    """A guide's channel name and ours compared: "Canal.Mega.(Chile).cl" / "Mega.cl" / "Mega" all become "mega"."""
    s = html.unescape(s)
    s = re.sub(r"\.(us2|us|es|mx|cl|co|pe|do|ar|TV)$", "", s)
    s = re.sub(r"@\w+$", "", s).replace(".", " ")
    s = re.sub(r"^Canal\s+(?=\S+\s)", "", s)  # "Canal Mega" → "Mega", but "Canal 13" stays
    s = re.sub(r"\((Chile|M[ée]xico|CHV|Latinoam[ée]rica|Pacific|Internacional)\)|\b(HD|SD|Stream)\b", "", s, flags=re.I)
    return fold(s)


def epg_key(head, name):
    m = re.search(r'tvg-id="([^"]+)"', head) or re.search(r'tvg-name="([^"]+)"', head)
    return m.group(1) if m else name


def titles(x, key):
    """One programme with what the apps show: its times, title, episode title and number. No descriptions or pictures:
    they are somebody's writing, and most of the size."""
    when = re.search(r'start="([^"]+)"', x), re.search(r'stop="([^"]+)"', x)
    if not all(when):
        return ""
    body = "".join(re.findall(r"<(?:title|sub-title)\b[^>]*>[^<]+</(?:title|sub-title)>", x)[:2] +
                   re.findall(r'<episode-num system="(?:xmltv_ns|onscreen)">[^<]+</episode-num>', x)[:1])
    return '<programme start="%s" stop="%s" channel="%s">%s</programme>' % (when[0].group(1), when[1].group(1), html.escape(key), body)


def build_guide(p, keep):
    """The pack's own guide: only its channels, from 3 h ago on, ids = the playlist's tvg-ids. → xml, {name: guide id}, names without"""
    files = [EPG % g if not g.startswith("http") else g for g in p.get("guide", [])]
    lo = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=3)).strftime("%Y%m%d%H%M%S")
    pins = p.get("guideMap", {})
    out, has, none, last = [], {}, [], ""
    for name, head, extra, url in keep:
        key = epg_key(head, name)
        tid = re.sub(r"\.\w+$", "", key.split("@")[0])
        hit = None
        for f in files if pins.get(name) != "" else []:
            g = guide_file(f)
            hit = next((v for v in g.values() if v[0] == pins[name]), None) if name in pins else g.get(gnorm(name)) or g.get(gnorm(tid))
            rows = [x for x in hit[1] if (re.search(r'stop="(\d{14})', x) or [0, ""])[1] > lo] if hit else []
            only = p.get("guideOnly", {}).get(name)  # its free stream carries just these shows (WAPA: the newscasts, refused the rest of the day)
            rows = [x for x in rows if not only or re.search(only, "".join(re.findall(r"<title[^>]*>([^<]*)", x)))]
            if rows:
                break
            hit = None
        if not hit:
            none.append(name)
            continue
        has[name] = hit[0]
        out.append('<channel id="%s"><display-name>%s</display-name></channel>' % (html.escape(key), html.escape(name)))
        out += [t for t in (titles(x, key) for x in rows) if t]
    out.sort(key=lambda l: not l.startswith("<channel"))
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="Retrovision packs">\n' + "\n".join(out) + "\n</tv>\n"
    return (xml if has else None), has, none


def put_guide(pid, xml):
    """Writes the guide, unless it covers far less than the one there is and that one still has shows to come."""
    path = os.path.join(PACKS, pid + ".xml.gz")
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d%H%M%S")
    ahead = lambda t: len({c for e, c in re.findall(r'stop="(\d{14})[^"]*" channel="([^"]+)"', t) if e > now})
    if os.path.exists(path):
        old = gzip.decompress(open(path, "rb").read()).decode("utf8")
        if ahead(xml or "") * 2 < ahead(old):
            return "kept the old guide (%d channels have shows to come, the new one %d)" % (ahead(old), ahead(xml or ""))
    if xml:
        open(path, "wb").write(gzip.compress(xml.encode("utf8"), mtime=0))


def playlist(p, keep, guide):
    lines = ["#EXTM3U" + (' url-tvg="%s%s.xml.gz"' % (CFG["site"], p["id"]) if guide else "")]
    tab = {fold(n): g for g, names in p.get("groups", {}).items() for n in names}  # the guide's tabs: our own categories
    missing = [c[0] for c in keep if fold(c[0]) not in tab]
    if missing:
        print("⚠ %s: no category in packs.json's groups, General used: %s" % (p["id"], ", ".join(missing)))
    rename = p.get("names", {})  # also on the daily refresh, which reads the names back from the playlist
    keep = numbered(p, [(rename.get(c[0], c[0]),) + tuple(c[1:]) for c in keep])
    logos = {fold(k): v for k, v in p.get("logos", {}).items()}  # a logo the lists have wrong or unreadable on black
    for name, head, extra, url, num in keep:
        if fold(name) in logos:
            head = re.sub(r'tvg-logo="[^"]*"', 'tvg-logo="%s"' % logos[fold(name)], head)
        head = re.sub(r'\s(group-title|tvg-chno)="[^"]*"', "", head) + (' tvg-chno="%s"' % num if num else "") + ' group-title="%s"' % tab.get(fold(name), "General")
        lines += [head + "," + shown(name, url)] + extra + [url]
    return "\n".join(lines) + "\n"


def numbered(p, keep):
    """The number each channel has in its own country (feedback 2026-12-16: "channel packs should have the channel
    number they have in their respective countries"): packs.json "numbers" {name as shown: "4.1"}, exact names (a
    prefix gave Chilevisión's news and sports channels its 11); the rest, internet-only channels with no number on the air,
    get a block from "rest" (100) in the lists' order. Sorted by number, as the apps do. No "numbers" = as before."""
    nums = p.get("numbers")
    if not nums:
        return [c + ("",) for c in keep]
    keys = sorted(((fold(k), v) for k, v in nums.items()), key=lambda kv: -len(kv[0]))
    out, nxt = [], int(p.get("rest", 100))
    for c in keep:
        n = next((v for k, v in keys if fold(c[0]) == k), None)
        if n is None:
            n, nxt = str(nxt), nxt + 1
        out.append(c + (n,))
    unused = [k for k in nums if not any(fold(c[0]) == fold(k) for c in keep)]
    if unused:
        print("⚠ %s: numbers for channels not in the pack: %s" % (p["id"], ", ".join(unused)))
    key = lambda c: tuple(int(x) for x in c[4].split("."))
    return sorted(out, key=key)


def built(p):
    """The pack as it was last built: [(name, head, extra, url)]"""
    out, cur = [], None
    for l in open(os.path.join(PACKS, p["id"] + ".m3u")).read().splitlines():
        if l.startswith("#EXTINF"):
            head, _, name = l.rpartition(",")
            cur, label = (clean(name), head, []), details(name)
        elif cur and l.startswith("#"):
            cur[2].append(l)
        elif cur and l:
            LABEL[l] = label
            out.append(cur + (l,)); cur = None
    return out


def refresh():
    """Every day, by itself: new guides, and a channel whose address died gets the one its list has now. Never a new
    channel and never one less: that takes a person looking at it."""
    for p in CFG["packs"]:
        try:
            keep = built(p)
            with cf.ThreadPoolExecutor(16) as ex:
                dead = [c for c, r in zip(keep, ex.map(lambda c: plays(c[3]), keep)) if r == "no"]
            moved = {}
            if dead:
                cand = gather(p)[0]
                for c in dead:
                    new = next((x for x in cand if fold(p.get("names", {}).get(x[0], x[0])) == fold(c[0]) and x[3] != c[3] and plays(x[3]) == "ok"), None)
                    if new:
                        moved[c[0]] = new
            keep = [(c[0], c[1], moved[c[0]][2], moved[c[0]][3]) if c[0] in moved else c for c in keep]
            xml, has, none = build_guide(p, keep)
            held = put_guide(p["id"], xml)
            open(os.path.join(PACKS, p["id"] + ".m3u"), "w").write(playlist(p, keep, os.path.exists(os.path.join(PACKS, p["id"] + ".xml.gz"))))
            print("%-12s %d channels, %d with a guide%s; moved: %s; silent: %s" % (p["id"], len(keep), len(has), " · " + held if held else "",
                  ", ".join(moved) or "none", ", ".join(c[0] for c in dead if c[0] not in moved) or "none"))
        except Exception as e:  # one pack's trouble leaves its files as they are
            print("%-12s left as it was: %s" % (p["id"], e))


def look(ids):
    """One picture of every channel, in sheets of 20: a person checks that each is what its name says."""
    import subprocess, tempfile
    out = tempfile.mkdtemp(prefix="packs-look-")
    for p in [p for p in CFG["packs"] if p["id"] in ids or not ids]:
        keep, d = built(p), os.path.join(out, p["id"])
        os.mkdir(d)
        def shot(ic):
            i, c = ic
            jpg = os.path.join(d, "%03d.jpg" % i)
            try:
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-user_agent", "Mozilla/5.0", "-i", c[3], "-ss", "2", "-frames:v", "1", "-vf",
                                "scale=384:216:force_original_aspect_ratio=decrease,pad=384:216:(ow-iw)/2:(oh-ih)/2", jpg], timeout=60, capture_output=True, stdin=subprocess.DEVNULL)
            except subprocess.TimeoutExpired:
                pass
            return os.path.exists(jpg)
        with cf.ThreadPoolExecutor(6) as ex:
            ok = list(ex.map(shot, enumerate(keep)))
        for i, (c, o) in enumerate(zip(keep, ok)):
            if not o:
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x402020:s=384x216", "-frames:v", "1", os.path.join(d, "%03d.jpg" % i)])
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", os.path.join(d, "%03d.jpg"), "-vf", "tile=4x5:padding=6", os.path.join(out, p["id"] + "-%d.jpg")])
        print(p["id"], out)
        for i, c in enumerate(keep):
            print("  sheet %d row %d col %d%s  %s" % (i // 20 + 1, i % 20 // 4 + 1, i % 4 + 1, "" if ok[i] else "  NO PICTURE", c[0]))


def write(r):
    p, pid = r["p"], r["p"]["id"]
    m3u = os.path.join(PACKS, pid + ".m3u")
    old = len(re.findall(r"^#EXTINF", open(m3u).read(), re.M)) if os.path.exists(m3u) else 0
    remember(r)
    if len(r["keep"]) * 2 < old:
        r["held"] = "kept the old playlist (%d channels): this run found only %d" % (old, len(r["keep"]))
        return
    r["heldguide"] = put_guide(pid, r["guide"])
    guide = os.path.exists(os.path.join(PACKS, pid + ".xml.gz"))
    open(m3u, "w").write(playlist(p, r["keep"], guide))
    f = {"retrotv_pack": 1, "name": p["name"], "emoji": p["emoji"], "about": p["about"], "url": CFG["site"] + pid + ".m3u"}
    if guide:
        f["guide"] = CFG["site"] + pid + ".xml.gz"
    open(os.path.join(PACKS, pid + ".json"), "w").write(json.dumps(f, ensure_ascii=False, indent=2) + "\n")


def shelf():
    """all.json: what the apps' Free TV screen and the site's packs page show, in one request."""
    out = []
    for p in CFG["packs"]:
        f = json.load(open(os.path.join(PACKS, p["id"] + ".json")))
        keep = built(p)
        out.append({"id": p["id"], "name": f["name"], "emoji": p["emoji"], "country": p.get("country", ""), "about": f["about"], "url": f["url"],
                    "guide": f.get("guide", ""), "channels": len(keep), "flag": CFG["site"] + "flags/" + p["id"] + ".png"})
    open(os.path.join(PACKS, "all.json"), "w").write(json.dumps({"packs": out}, ensure_ascii=False, indent=1) + "\n")


def table(results):
    today = datetime.date.today().isoformat()
    rows = ["| Pack | Made from | Channels | With a guide | Dropped: no answer | Checked |", "|---|---|---|---|---|---|"]
    for r in results:
        p = r["p"]
        src = " + ".join((["Free-TV " + p["base"]] if p.get("base") else []) + ["TDTChannels" for _ in p.get("lists", [])[:1]] +
                         ["iptv-org " + cc for cc in p.get("take", {})] + ["ours" for _ in p.get("add", [])[:1]])
        rows.append("| %s %s | %s | %d%s | %d | %d | %s |" % (p["emoji"], p["name"], src, len(r["keep"]),
                    " ⚠ " + r["held"] if r.get("held") else "", len(r["has"]), len(r["dead"]), today))
    return "\n".join(rows)


def main():
    if sys.argv[1:2] == ["--refresh"]:
        return refresh()
    if sys.argv[1:2] == ["--look"]:
        return look(sys.argv[2:])
    only = sys.argv[1:]
    todo = [p for p in CFG["packs"] if not only or p["id"] in only]
    results = []
    for p in todo:
        r = build(p)
        r["guide"], r["has"], r["noguide"] = build_guide(p, r["keep"])
        results.append(r)
        print("%s %-20s %d channels" % (p["emoji"], r["p"]["name"], len(r["keep"])))
        print("    in:      " + "; ".join(c[0] for c in r["keep"]))
        print("    guides:  " + "; ".join("%s = %s" % kv for kv in r["has"].items()))
        for label, key in (("no guide for", "noguide"), ("only in its country, kept", "region"), ("silent now, kept", "quiet"), ("no answer", "dead"), ("left out ", "skipped"), ("NOT FOUND", "missing")):
            if r.get(key):
                print("    %s: %s" % (label, "; ".join(r[key])))
    if only:
        return
    for r in results:
        write(r)
        for k in ("held", "heldguide"):
            if r.get(k):
                print("⚠ %s: %s" % (r["p"]["name"], r[k]))
    open(SEEN_FILE, "w").write(json.dumps(SEEN, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    shelf()
    open(os.path.join(PACKS, "index.json"), "w").write(json.dumps([p["id"] for p in CFG["packs"]], indent=2) + "\n")
    doc = open(DOC).read()
    a, b = "<!-- BEGIN PACK TABLE (tools/packs.py) -->", "<!-- END PACK TABLE -->"
    open(DOC, "w").write(doc[:doc.index(a) + len(a)] + "\n" + table(results) + "\n" + doc[doc.index(b):])
    print("\nwrote site/packs/ and the table in docs/channel-packs.md")


if __name__ == "__main__":
    main()
