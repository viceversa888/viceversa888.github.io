"""Refresh the note and blog articles and render their homepage cards."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from html import escape, unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree

JST = timezone(timedelta(hours=9))
FEEDS = {
    "note": "https://note.com/md_dilemma/rss",
    "blog": "https://viceversa888.exblog.jp/index.xml",
}
LABELS = {"note": "note", "blog": "ブログ"}
POST_PATHS = {
    "note": ("note.com", r"/md_dilemma/n/n[a-z0-9]+/?"),
    "blog": ("viceversa888.exblog.jp", r"/[0-9]+/?"),
}
START = "<!-- ACTIVITY START -->"
END = "<!-- ACTIVITY END -->"
SOURCE_ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, ElementTree.ParseError)


def fetch(url, *, limit=3_000_000):
    headers = {"User-Agent": "NaikaiNoDilemma/1.0 (+https://note.com/md_dilemma)"}
    with urlopen(Request(url, headers=headers), timeout=12) as response:
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("response exceeds size limit")
    return raw


def clean_post(source, value):
    parts = urlsplit((value or "").strip())
    host, pattern = POST_PATHS[source]
    if parts.scheme in ("http", "https") and parts.netloc.lower() == host and re.fullmatch(pattern, parts.path):
        return urlunsplit(("https", host, parts.path, "", ""))
    return ""


def clean_image(source, value, base):
    if not value:
        return ""
    parts = urlsplit(urljoin(base, unescape(value.strip())))
    host = parts.netloc.lower()
    allowed = {
        "note": host == "assets.st-note.com",
        "blog": bool(re.fullmatch(r"pds[0-9]*\.exblog\.jp", host) and parts.path.startswith("/pds/")),
    }
    if parts.scheme in ("http", "https") and allowed[source]:
        return urlunsplit(("https", host, parts.path, parts.query, ""))
    return ""


class PreviewImages(HTMLParser):
    def __init__(self):
        super().__init__()
        self.social = []
        self.images = []

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "meta" and (attrs.get("property") or attrs.get("name")) in ("og:image", "twitter:image"):
            self.social.append(attrs.get("content"))
        if tag == "img":
            self.images.append(attrs.get("data-src") or attrs.get("src"))


def first_image(source, values, base):
    return next((url for v in values if (url := clean_image(source, v, base))), "")


def when(value):
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        result = parsedate_to_datetime(value)
    if result.tzinfo is None:
        result = result.replace(tzinfo=JST)
    return result.astimezone(JST)


def tag_name(element):
    return element.tag.rsplit("}", 1)[-1]


def read_feed(source, payload):
    items = []
    for entry in ElementTree.fromstring(payload).iter():
        if tag_name(entry) not in ("item", "entry"):
            continue
        fields = {tag_name(child): child.text.strip() for child in entry if child.text and child.text.strip()}
        links = [child for child in entry if tag_name(child) == "link" and child.get("rel", "alternate") == "alternate"]
        url = next((link for node in links if (link := clean_post(source, node.get("href") or node.text))), "")
        if not url:
            url = clean_post(source, entry.get("{http://www.w3.org/1999/02/22-rdf-syntax-ns#}about") or fields.get("guid"))
        title = " ".join(unescape(fields.get("title", "")).split())
        published = next((fields[k] for k in ("pubDate", "published", "date", "updated") if k in fields), "")
        try:
            stamp = when(published)
        except (ValueError, TypeError, OverflowError):
            continue
        if not url or not title:
            continue
        images = []
        for node in entry.iter():
            tag = tag_name(node)
            if tag == "thumbnail" or (tag in ("content", "enclosure") and
                    (node.get("medium") == "image" or node.get("type", "").startswith("image/"))):
                images.append(node.get("url") or node.text)
        embedded = PreviewImages()
        for key in ("description", "encoded", "summary", "content"):
            embedded.feed(fields.get(key, ""))
        cover = first_image(source, images + embedded.images, url)
        items.append({"title": title, "url": url, "published": stamp.isoformat(), "remote_image": cover})
    if not items:
        raise ValueError("feed contains no dated articles for this author")
    return max(items, key=lambda item: when(item["published"]))


def image_extension(data):
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    raise ValueError("unrecognized image format")


def optimize_image(data, ext):
    converter = shutil.which("magick") or shutil.which("convert")
    if not converter:
        return data, ext
    try:
        run = subprocess.run(
            [converter, f"{ext}:-[0]", "-auto-orient", "-thumbnail", "960x800>",
             "-strip", "-quality", "82", "webp:-"],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10, check=True,
        )
        if image_extension(run.stdout) == "webp" and len(run.stdout) < len(data):
            return run.stdout, "webp"
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return data, ext


def local_asset(item, root, cache):
    name = item.get("image", "")
    if not re.fullmatch(r"assets/[\w-]+\.(?:jpg|png|gif|webp)", name):
        return None
    for path in (root / name, cache / Path(name).name):
        if path.is_file():
            return path
    return None


def apply_cover(source, item, old, root, cache):
    same = old["url"] == item["url"] and local_asset(old, root, cache)
    remote = item.pop("remote_image", "")
    if same:
        item["image"] = old["image"]
        if old.get("remote_image"):
            item["remote_image"] = old["remote_image"]
        if not remote or remote == old.get("remote_image"):
            return
    if not remote:
        parser = PreviewImages()
        parser.feed(fetch(item["url"]).decode("utf-8", "replace"))
        remote = first_image(source, parser.social + parser.images, item["url"])
    if remote:
        data = fetch(remote, limit=6_000_000)
        data, ext = optimize_image(data, image_extension(data))
        filename = f'feed-{source}-{hashlib.sha256(data).hexdigest()[:16]}.{ext}'
        (cache / filename).write_bytes(data)
        item.update(image="assets/" + filename, remote_image=remote)


def render(items):
    cards = []
    for source, outlet in LABELS.items():
        item = items[source]
        title, url = escape(item["title"]), escape(item["url"], quote=True)
        date = when(item["published"]).date().isoformat()
        if item.get("image"):
            cover = f'<span class="post-cover"><img src="{escape(item["image"], quote=True)}" alt="" width="800" height="412" decoding="async"></span>'
        else:
            cover = f'<span class="post-cover post-cover--type" aria-hidden="true"><span class="cover-monogram">{outlet}</span></span>'
        cards.append(f'''        <a class="post-card post-{source}" href="{url}">
          {cover}
          <div class="post-copy"><div class="post-meta"><span class="post-source">{outlet}</span><time datetime="{date}">{date.replace("-", ".")}</time></div>
            <h3>{title}</h3></div>
        </a>''')
    return "\n".join(cards)


def fill_home(markup, items):
    above, marker, rest = markup.partition(START)
    _, end, below = rest.partition(END)
    if not marker or not end:
        raise ValueError("homepage activity markers are missing")
    return above + START + "\n" + render(items) + "\n        " + END + below


def refresh(root, output, *, online=True):
    cache = root / ".activity-cache"
    cache.mkdir(exist_ok=True)
    state = cache / "activity.json"
    seeds = json.loads((root / "tools/activity-seed.json").read_text(encoding="utf-8"))
    items = {source: seeds[source] for source in FEEDS}
    if state.exists():
        try:
            saved = json.loads(state.read_text(encoding="utf-8"))
            for source in items:
                entry = saved.get(source, {})
                if not clean_post(source, entry.get("url")) or not entry.get("title"):
                    continue
                when(entry["published"])
                items[source] = entry
        except (ValueError, KeyError, TypeError):
            print("Ignoring unreadable activity cache.", file=sys.stderr)
    for source, old in list(items.items()):
        if online:
            try:
                item = read_feed(source, fetch(FEEDS[source]))
                try:
                    apply_cover(source, item, old, root, cache)
                except SOURCE_ERRORS as exc:
                    print(f"{source}: cover unavailable ({type(exc).__name__})", file=sys.stderr)
                items[source] = item
            except SOURCE_ERRORS as exc:
                print(f"{source}: using saved item ({type(exc).__name__})", file=sys.stderr)
        item = items[source]
        asset = local_asset(item, root, cache)
        if asset:
            shutil.copyfile(asset, output / item["image"])
        else:
            item.pop("image", None)
    serialized = json.dumps(items, ensure_ascii=False, indent=2) + "\n"
    old_state = state.read_text(encoding="utf-8") if state.exists() else ""
    temporary = cache / "activity.tmp"
    temporary.write_text(serialized, encoding="utf-8")
    temporary.replace(state)
    keep = {Path(item.get("image", "")).name for item in items.values()}
    for image in cache.glob("feed-*"):
        if image.is_file() and image.name not in keep:
            image.unlink()
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as log:
            log.write("activity_changed=" + str(serialized != old_state).lower() + "\n")
    return items
