"""Run from the project root with python3 -m unittest discover -s _tools."""
import base64
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import optimize_homepage as opt


class HomepageImages(unittest.TestCase):
    def setUp(self):
        self.fold = tempfile.TemporaryDirectory()
        self.addCleanup(self.fold.cleanup)
        self.root = Path(self.fold.name)
        self.images = self.root / "assets/images"
        self.photo = self.images / "hero-sample.png"
        (self.root / "_tools").mkdir()
        (self.images / "sections").mkdir(parents=True)
        for path in (opt.FALLBACK, opt.BRAND, opt.PLACEHOLDER):
            shutil.copyfile(opt.ROOT / path[1:], self.root / path[1:])
        shutil.copyfile(opt.ROOT / opt.BRAND[1:], self.photo)
        root_patch = patch.object(opt, "ROOT", self.root)
        root_patch.start()
        self.addCleanup(root_patch.stop)

    def page(self, src=opt.PLACEHOLDER, attrs=""):
        return (f'<meta property="og:image" content="{src}">'
                f'<meta name="twitter:image" content="{src}">'
                '<div id="croSiteHeader"></div><div id="croTop"></div>'
                '<style id="autointel-home-fonts"></style>'
                '<img src="/assets/images/weekly-governing-signal.webp">'
                '<div class="source-strip"><a href="https://test.invalid/this">Story</a></div>'
                f'<div class="hero-media"><img src="{src}" alt="This &amp; that" {attrs}></div>')

    def test_original_and_variants(self):
        original = self.photo.read_bytes()
        page = opt.optimize(self.page("/assets/images/hero-sample.png"))
        self.assertEqual(page, opt.optimize(page))
        self.assertEqual(page.count(opt.ORIGIN+"/assets/images/hero-sample.png"), 2)
        self.assertIn('alt="This &amp; that"', page)
        self.assertIn('src="/assets/images/weekly-governing-signal.webp"', page)
        tag = opt.MEDIA.search(page)["tag"]
        sizes = opt.attribute(tag, "srcset").split(", ")
        self.assertTrue(sizes)
        for item in sizes:
            url, width = item.split()
            self.assertEqual(str(opt.measure(self.root / url[1:])[0])+"w", width)
            self.assertLessEqual(int(width[:-1]), opt.measure(self.photo)[0])
        self.assertEqual(original, self.photo.read_bytes())
        derived = self.root / opt.attribute(tag, "src")[1:]
        derived.write_bytes(b"RIFF"+bytes(2400))
        self.assertEqual(opt.optimize(page), page)
        self.assertTrue(opt.measure(derived))

    def test_missing_corrupt_and_blank(self):
        self.photo.write_bytes(b"\x89PNG\r\n\x1a\n"+bytes(2048))
        for source in (opt.PLACEHOLDER, "/assets/images/hero-other.png",
                       "/assets/images/hero-sample.png", ""):
            with self.subTest(source=source):
                page = opt.optimize(self.page(source, 'srcset="/invalid 800w" sizes="100vw"'))
                self.assertIn(opt.FALLBACK, page)
                self.assertNotIn("srcset", page)
                self.assertEqual(page.count(opt.ORIGIN+opt.BRAND), 2)
                self.assertEqual(opt.optimize(page), page)

    def test_missing_tag_and_unrelated_images(self):
        page = self.page().replace(f'<img src="{opt.PLACEHOLDER}" alt="This &amp; that" >', "")
        self.assertIn(opt.FALLBACK, opt.optimize(page))
        for url in ("https://test.invalid/hero.png", "/assets/images/weekly-governing-signal.webp"):
            self.assertEqual(self.page(url), opt.optimize(self.page(url)))
        custom = self.page("/assets/images/hero-sample.png", 'srcset="https://test.invalid/a.webp 900w"')
        self.assertEqual(opt.optimize(custom), custom)

    def test_manual_art_stays_with_exact_article(self):
        overrides = self.root / "_tools/daily_overrides.json"
        overrides.write_text(json.dumps({"https://test.invalid/this": "/assets/images/hero-sample.png"}))
        self.assertIn("hero-sample", opt.optimize(self.page()))
        self.assertNotIn("hero-sample", opt.optimize(self.page().replace("/this", "/other")))
        self.photo.unlink()
        self.assertIn(opt.FALLBACK, opt.optimize(self.page()))

    def test_encoder_failure_keeps_original(self):
        with patch.object(opt, "version", side_effect=OSError):
            page = opt.optimize(self.page("/assets/images/hero-sample.png"))
        self.assertIn('src="/assets/images/hero-sample.png"', page)
        self.assertNotIn("srcset", page)

    def test_placeholder_is_self_contained(self):
        svg = ET.parse(self.root / opt.PLACEHOLDER[1:])
        encoded = svg.find("{http://www.w3.org/2000/svg}image").get("{http://www.w3.org/1999/xlink}href")
        body = base64.b64decode(encoded.split(",")[1], validate=True)
        self.assertEqual(body, (self.root / opt.FALLBACK[1:]).read_bytes())


if __name__ == "__main__":
    unittest.main()
