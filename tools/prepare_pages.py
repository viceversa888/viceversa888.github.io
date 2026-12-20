"""Stage the static pages and write metadata for their configured public URL."""
from html import escape
from pathlib import Path
from shutil import copytree
from urllib.parse import urlsplit
import os

from activity import fill_home, refresh


def main():
    base = os.environ["PAGES_BASE_URL"].rstrip("/")
    parts = urlsplit(base)
    if parts.scheme != "https" or not parts.netloc or parts.query or parts.fragment:
        raise ValueError("PAGES_BASE_URL must be an absolute HTTPS website URL")

    root = Path(__file__).resolve().parents[1]
    output = root / "_site"
    output.mkdir(exist_ok=True)
    copytree(root / "assets", output / "assets", dirs_exist_ok=True)
    items = refresh(root, output, online=os.environ.get("ACTIVITY_OFFLINE") != "1")
    share_url = escape(f"{base}/assets/share.jpg", quote=True)

    for page in sorted(root.glob("*.html")):
        public_path = "" if page.name == "index.html" else page.name
        canonical = escape(f"{base}/{public_path}", quote=True)
        markup = page.read_text(encoding="utf-8")
        if page.name == "index.html":
            markup = fill_home(markup, items)
        markup = markup.replace(
            'property="og:image" content="assets/share.jpg"',
            f'property="og:image" content="{share_url}"',
        )
        metadata = (
            f'  <link rel="canonical" href="{canonical}">\n'
            f'  <meta property="og:url" content="{canonical}">\n'
            f'  <meta name="twitter:image" content="{share_url}">\n'
        )
        (output / page.name).write_text(markup.replace("</head>", metadata + "</head>"), encoding="utf-8")


if __name__ == "__main__":
    main()
