"""Static checks for the Slice C demo (no browser needed)."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as fh:
        return fh.read()


class DemoFiles(unittest.TestCase):
    def test_demo_files_exist(self):
        for name in ("index.html", "sonar.js", "style.css"):
            self.assertTrue(os.path.exists(os.path.join(WEB, name)), name)
        self.assertTrue(os.path.exists(os.path.join(ROOT, "index.html")))

    def test_root_redirects_to_web(self):
        html = read(ROOT, "index.html")
        self.assertIn("url=web/", html)
        self.assertIn('href="web/"', html)


class NoExternalResources(unittest.TestCase):
    def test_no_external_src_or_href(self):
        for path in (os.path.join(WEB, "index.html"),
                     os.path.join(ROOT, "index.html")):
            html = read(path)
            for attr in re.findall(r'(?:src|href)\s*=\s*"([^"]*)"', html):
                self.assertFalse(
                    attr.startswith(("http://", "https://", "//")),
                    f"external resource {attr!r} in {path}",
                )

    def test_no_external_urls_anywhere_in_demo(self):
        for name in ("index.html", "sonar.js", "style.css"):
            text = read(WEB, name)
            self.assertNotIn("http://", text, name)
            self.assertNotIn("https://", text, name)
            self.assertNotIn("@import", text, name)
            self.assertNotIn("url(", text, name)


class HonestLabelling(unittest.TestCase):
    def test_simulation_label_present(self):
        html = read(WEB, "index.html").lower()
        self.assertIn("simulation", html)
        self.assertIn("not a real network", html)

    def test_compromised_warning_in_words(self):
        html = read(WEB, "index.html")
        self.assertIn("Compromised", html)
        self.assertIn("firing-quality fix", html)
        js = read(WEB, "sonar.js")
        self.assertIn("compromised", js.lower())
        self.assertIn("0.9", js)  # compromised threshold from the contract

    def test_counters_in_words(self):
        html = read(WEB, "index.html")
        for phrase in ("Coverage:", "Exposure:", "Mean position error",
                       "Pings sent", "exposure-meter"):
            self.assertIn(phrase, html)


class ControlsPresent(unittest.TestCase):
    def test_all_six_strategies(self):
        html = read(WEB, "index.html")
        for strategy in ("active", "passive", "mixed", "silent",
                         "gossip", "registry"):
            self.assertIn(f'data-strategy="{strategy}"', html)
            self.assertIn(strategy, read(WEB, "sonar.js"))

    def test_controls_present(self):
        html = read(WEB, "index.html")
        for element_id in ("field", "play", "step", "ping", "reset",
                           "power", "seed", "loading"):
            self.assertIn(f'id="{element_id}"', html)

    def test_canvas_and_thermocline(self):
        html = read(WEB, "index.html")
        self.assertIn("<canvas", html)
        self.assertIn("thermocline", html.lower())
        js = read(WEB, "sonar.js")
        for token in ("thermocline", "observer", "adversary",
                      "surface", "deep", "echo"):
            self.assertIn(token, js.lower())

    def test_keyboard_and_reduced_motion(self):
        js = read(WEB, "sonar.js")
        self.assertIn("keydown", js)
        self.assertIn("prefers-reduced-motion", js)
        self.assertIn("prefers-reduced-motion", read(WEB, "style.css"))

    def test_seeded_deterministic_world(self):
        js = read(WEB, "sonar.js")
        self.assertIn("mulberry32", js)
        self.assertNotIn("Math.random", js)


if __name__ == "__main__":
    unittest.main()
