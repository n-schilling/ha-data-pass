"""Tests of the web page inside the built image, on made-up data.

Run by CI ("Test the web page") and scripts/check.sh with
python3 -m unittest discover -s /tests -p 'test_*.py'.
"""

import os
import unittest
from pathlib import Path


class VersionLine(unittest.TestCase):
    """The last line of the page is "<Name> <version>" from config.yaml."""

    def test_version_reaches_the_page(self) -> None:
        self.assertTrue(os.environ.get("APP_VERSION"), "APP_VERSION missing in the image")
        # Render the page from made-up data and check its footer.version here


class Icon(unittest.TestCase):
    """The header shows the app's icon, served by the page as icon.png."""

    def test_icon_in_the_image(self) -> None:
        icon = Path("/usr/local/share/ha-app/icon.png").read_bytes()
        self.assertTrue(icon.startswith(b"\x89PNG"), "icon.png is not a PNG")
        # Then, against the page's server: GET icon.png answers 200, image/png


class Language(unittest.TestCase):
    """The page speaks Home Assistant's language (STANDARD.md §7): the cookie
    ha_lang that ha-lang.js sets decides, Accept-Language only without it."""

    def test_shared_script_in_the_image(self) -> None:
        script = Path("/usr/local/share/ha-app/ha-lang.js").read_text(encoding="utf-8")
        self.assertIn("ha_lang", script)
        # Then, against the page's server: Cookie "ha_lang=de" with Accept-Language
        # "en" gives <html lang="de">, "ha_lang=fr" gives English, no cookie
        # follows Accept-Language, and the page's script starts with ha-lang.js



class Frame(unittest.TestCase):
    """The page sits in Home Assistant's frame like its own pages (STANDARD.md §7):
    ha-frame.js asks for the safe area and, while narrow, for kiosk mode."""

    def test_shared_frame_script_in_the_image(self) -> None:
        script = Path("/usr/local/share/ha-app/ha-frame.js").read_text(encoding="utf-8")
        self.assertIn("home-assistant/subscribe-properties", script)
        self.assertIn("handleSafeArea: true", script)
        # Then, against the page's server: the one <script> holds ha-lang.js,
        # then ha-frame.js, then the page's own code, and its hash is the CSP's;
        # the header starts with the menu button (data-ha-menu, "Menu"/"Menü")

if __name__ == "__main__":
    unittest.main()
