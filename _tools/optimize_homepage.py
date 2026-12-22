"""Prepare an AutoIntel homepage for Pages with ImageMagick 6 or 7."""
from hashlib import sha256
from html import escape, unescape
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "_includes/home-fonts.html"
LOGO = "/assets/images/autointel-logo-mark-264.webp"
FALLBACK = "/assets/images/sections/section-autointel-picks.webp"
BRAND = "/assets/images/autointel-logo-mark.png"
PLACEHOLDER = "/assets/hero-placeholder.svg"
WIDTHS = (600, 900, 1200, 1536)
QUALITY = 86
# Match the card's cover crop at desktop size and its two full-width breakpoints.
SIZES = "(max-width: 760px) calc(100vw - 30px), (max-width: 880px) calc(100vw - 42px), 600px"
ORIGIN = "https://autointel.news"
HERO = re.compile(r"/assets/images/(hero-[A-Za-z0-9_-]+)\.(png|webp|jpe?g)")
MEDIA = re.compile(r"""<div\s+class=["']hero-media["'][^>]*>\s*(?P<tag><img\b[^>]*>|)\s*</div>""", re.I)
SOCIAL = re.compile(r"""<meta\b(?=[^>]*\b(?:property|name)=["'](?:og|twitter):image["'])[^>]*>""", re.I)
TOOL = shutil.which("magick") or shutil.which("convert")


def warn(message):
    print(f"::warning title=Daily artwork::{message}")


def measure(path):
    """Force a decode, including pixel data. A plausible header alone is insufficient."""
    if not path.is_file() or path.is_symlink() or path.stat().st_size == 0:
        return None
    try:
        out = subprocess.run([TOOL, "-regard-warnings", str(path), "-format", "%m %w %h",
                              "-write", "info:", "-scale", "1x1", "null:"],
                             capture_output=True, text=True, check=True, timeout=20)
        kind, width, height = out.stdout.split()
        if kind in {"WEBP", "JPEG", "PNG"} and min(int(width), int(height)) >= 100:
            return int(width), int(height)
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
    warn(f"Invalid image {path.name} was skipped.")
    return None


def version(path, width, size, fingerprint):
    """Content-specific paths keep re-renders cheap and stale copies out of caches."""
    target = path.with_name(f"{path.stem}-web-{fingerprint}-{width}.webp")
    height = round(size[1] * width / size[0])
    current = measure(target)
    if not current or current[0] != width or abs(current[1] - height) > 1:
        with tempfile.TemporaryDirectory(dir=path.parent) as folder:
            tmp = Path(folder) / "image.webp"
            subprocess.run([TOOL, str(path), "-resize", f"{width}x>", "-strip",
                            "-quality", str(QUALITY), "-define", "webp:method=6", str(tmp)],
                           capture_output=True, timeout=45, check=True)
            decoded = measure(tmp)
            if not decoded or decoded[0] != width or abs(decoded[1] - height) > 1:
                raise ValueError("incorrect output dimensions")
            if tmp.stat().st_size >= path.stat().st_size:
                return None
            tmp.replace(target)
    return "/" + target.relative_to(ROOT).as_posix()


def responsive(path, size):
    # Keep full originals for archives, collage input and link previews.
    url = "/" + path.relative_to(ROOT).as_posix()
    if path.suffix == ".webp":
        return url, ""
    key = sha256(path.read_bytes() + f"/webp/{QUALITY}".encode()).hexdigest()[:12]
    choices = {}
    for width in sorted({min(size[0], w) for w in WIDTHS}):
        try:
            candidate = version(path, width, size, key)
            if candidate:
                choices[width] = candidate
        except (OSError, ValueError, subprocess.SubprocessError):
            warn(f"Could not encode {width}px. Keeping the available sizes.")
    if not choices:
        return url, ""
    src = choices.get(900, choices[max(choices)])
    srcset = ", ".join(f"{v} {w}w" for w, v in choices.items())
    return src, f' srcset="{srcset}" sizes="{SIZES}"' if len(choices) > 1 else ""


def attribute(tag, name):
    found = re.search(rf"""\s{name}\s*=\s*(["'])(.*?)\1""", tag, re.I | re.S)
    return unescape(found[2]) if found else ""


def local_hero(url):
    """Only use files with the requested story stem, never the newest other photo."""
    match = HERO.fullmatch(url)
    if not match:
        return None
    stem = re.sub(r"-web-[0-9a-f]{12}-\d+$", "", match[1])
    folder = ROOT / "assets/images"
    for name in dict.fromkeys((stem+".png", Path(url).name, stem+".webp", stem+".jpg", stem+".jpeg")):
        path = folder / name
        size = measure(path)
        if size:
            return path, size
    return None


def manual_artwork(html):
    # A re-publish of the same story can reuse a human-approved replacement.
    link = re.search(r"""<div class=["']source-strip["']>.*?(<a\s[^>]+>)""", html, re.S)
    overrides = ROOT / "_tools/daily_overrides.json"
    if link and overrides.is_file():
        try:
            artwork = json.loads(overrides.read_text(encoding="utf-8"))
            candidate = artwork.get(attribute(link[1], "href")) if isinstance(artwork, dict) else None
            return local_hero(candidate) if isinstance(candidate, str) else None
        except (OSError, ValueError):
            warn("Manual artwork list was unreadable.")
    return None


def daily_image(html):
    media = MEDIA.search(html)
    if not media:
        return html
    tag = media["tag"]
    src = attribute(tag, "src").removeprefix(ORIGIN).split("?")[0]
    if src not in ("", PLACEHOLDER, FALLBACK) and not HERO.fullmatch(src):
        return html  # Leave unrelated media and custom CDN templates untouched.
    if not TOOL:
        raise RuntimeError("ImageMagick is required for image validation")
    source = local_hero(src)
    if source and attribute(tag, "srcset"):
        urls = [part.strip().split()[0] for part in attribute(tag, "srcset").split(",") if part.strip()]
        if any(not HERO.fullmatch(url) for url in urls):
            return html  # Respect responsive artwork supplied by other templates.
    if not source:
        source = manual_artwork(html)
    if source:
        path, size = source
        image, responsive_attrs = responsive(path, size)
        social = "/" + path.relative_to(ROOT).as_posix()
        alt = attribute(tag, "alt") or "AutoIntel featured story"
    else:
        # Both are permanent site assets. No API call, stale srcset or unrelated story.
        size = measure(ROOT / FALLBACK[1:])
        if size:
            image = FALLBACK
        else:
            size, image = (640, 360), PLACEHOLDER
            if not (ROOT / PLACEHOLDER[1:]).is_file():
                raise FileNotFoundError("No usable daily fallback artwork")
        responsive_attrs, social = "", BRAND if measure(ROOT / BRAND[1:]) else image
        alt = "AutoIntel automotive coverage"
        warn("Using the permanent AutoIntel fallback. Check the generator's image log.")
    rest = re.sub(r"""\s+(?:src|srcset|sizes|width|height|alt|decoding)\s*=\s*(["']).*?\1""",
                  "", tag[4:-1].rstrip("/"), flags=re.S | re.I).strip()
    if not attribute(tag, "loading"):
        rest += ' loading="lazy"'
    new = (f'<img src="{image}" width="{size[0]}" height="{size[1]}"{responsive_attrs}'
           f' alt="{escape(alt, quote=True)}" decoding="async" {rest.strip()}>')
    html = html[:media.start("tag")] + new + html[media.end("tag"):]
    return SOCIAL.sub(lambda m: re.sub(r"""\bcontent=(["']).*?\1""",
                                       f'content="{ORIGIN}{social}"', m[0], count=1), html)


def optimize(html):
    if 'id="croSiteHeader"' not in html or 'id="croTop"' not in html:
        return html
    # Apply the existing layout before the first paint. Legacy scripts still use publishDate.
    html = html.replace("<body>", '<body class="cro-aligned-homepage">', 1)
    html = html.replace('<header class="masthead">', '<header class="masthead" hidden>', 1)
    for element in ("cro-hero-copy", "cro-decision-card"):
        html = html.replace(f'class="{element} cro-reveal"', f'class="{element}"', 1)
    if 'id="autointel-home-fonts"' not in html:
        fonts = FONTS.read_text(encoding="utf-8").strip()
        for path in re.findall(r"url\(/(assets/fonts/[^)]+)\)", fonts):
            if not (ROOT / path).is_file():
                raise FileNotFoundError(path)
        html = re.sub(r'<link rel="preconnect" href="https://fonts\.(?:googleapis|gstatic)\.com"[^>]*>\s*', "", html)
        html = re.sub(r'<link href="https://fonts\.googleapis\.com/css2\?family=Space\+Grotesk:[^>]+>',
                      lambda _: fonts, html, count=1)
    if (ROOT / LOGO.lstrip("/")).is_file():
        html = html.replace('src="/assets/images/autointel-logo-mark.png" width="1100" height="1100"',
                            f'src="{LOGO}" width="264" height="264"', 1)
    return daily_image(html)


if __name__ == "__main__":
    page = ROOT / "index.html"
    current = page.read_text(encoding="utf-8")
    updated = optimize(current)
    if current != updated:
        page.write_text(updated, encoding="utf-8")
