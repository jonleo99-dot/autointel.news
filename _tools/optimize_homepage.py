"""Optimize the generated AutoIntel homepage. Run from a site checkout with ImageMagick."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "_includes/home-fonts.html"
LOGO = "/assets/images/autointel-logo-mark-264.webp"
DAILY = re.compile(r'<img src="(/assets/images/hero-[A-Za-z0-9_-]+\.(?:png|webp))"([^>]*)>')


def daily_image(match):
    """Keep the archival/social PNG. Only rewrite the visible story image."""
    src, attrs = match.groups()
    png = (ROOT / src.lstrip("/")).with_suffix(".png")
    if not png.is_file() or png.is_symlink():
        return match[0]
    webp = png.with_suffix(".webp")
    smaller = png.with_name(png.stem + "-900.webp")
    command = shutil.which("magick") or shutil.which("convert")
    if not command:
        raise RuntimeError("ImageMagick with WebP support is required")
    size = subprocess.check_output([command, str(png), "-format", "%w %h", "info:"], text=True)
    width, height = map(int, size.split())
    for target, options, quality in [(webp, [], "91"), (smaller, ["-resize", "900x>"], "90")]:
        if target.exists() or (target == smaller and width <= 900):
            continue
        with tempfile.TemporaryDirectory(dir=png.parent) as tmp:
            out = Path(tmp) / "copy.webp"
            subprocess.run([command, str(png), *options, "-strip", "-quality", quality,
                            "-define", "webp:method=6", str(out)], check=True)
            if out.stat().st_size < png.stat().st_size:
                out.replace(target)
    if not webp.is_file():
        return match[0]
    # Preserve any custom responsive markup supplied by a different template.
    if ' srcset=' in attrs and f'/{smaller.name} 900w,' not in attrs:
        return match[0]
    attrs = re.sub(r' (?:srcset|sizes|width|height)="[^"]*"', "", attrs)
    result = f'<img src="/assets/images/{webp.name}" width="{width}" height="{height}"'
    if width > 900 and smaller.is_file():
        auto = "auto, " if 'loading="lazy"' in attrs else ""
        result += (f' srcset="/assets/images/{smaller.name} 900w, /assets/images/{webp.name} {width}w"'
                   f' sizes="{auto}(max-width: 760px) calc(100vw - 30px), '
                   '(max-width: 880px) calc(100vw - 42px), 464px"')
    return result + attrs + ">"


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
    return DAILY.sub(daily_image, html, count=1)


if __name__ == "__main__":
    page = ROOT / "index.html"
    current = page.read_text(encoding="utf-8")
    updated = optimize(current)
    if current != updated:
        page.write_text(updated, encoding="utf-8")
