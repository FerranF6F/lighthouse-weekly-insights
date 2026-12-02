"""The pages of the Marketing OS and the brand they wear (NFR-07, FR-27, FR-28, FR-29), task W4.0.

The brand is read from the brand file on every request, so a test points the routes at a copy and changes it. The
pages are plain HTML and JavaScript, which only a browser runs: what can be checked without one is checked here (what
each page shows as text, what it loads, which API it reads, that data is only ever inserted as text), and the rest
was checked in headless Chrome. Contrast is computed here with the WCAG 2.1 formula, written again from the
definition rather than taken from the code under test.
"""

from __future__ import annotations

import colorsys
import datetime as dt
import importlib.util
import json
import re
import shutil
import socket
import subprocess
import threading
import time
import tomllib
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, get_args

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.checks import make_check
from app.checks.parts import Part, whole_draft
from app.contracts import (
    ApprovalRequest,
    Asset,
    AssetRole,
    CheckResult,
    CheckStatus,
    Evidence,
    Freshness,
    Section,
    Signal,
    SignalKind,
)
from app.ingest import AssetsNotReadyError, require_assets
from app.knowledge.answer import BlogAnswer, DocumentFacts, ProductFactAnswer
from app.knowledge.facts import compile_facts
from app.knowledge.sources import compile_source
from app.knowledge.verify import Document, Verifier
from app.web import pages
from app.web.export import DEFAULT_BUTTON, hubspot_export
from app.web.server import create_app
from app.web.sources import NEXT_STEPS, OUTDATED_WITHOUT_DATE, next_step
from app.web.view import checks_view, evidence_label
from app.weekly_email import pipeline

from .checks_kit import example_draft
from .conftest import KIT_DIR, REPO_ROOT, fast_settings

WEB = REPO_ROOT / "app" / "web"
BRAND = REPO_ROOT / "config" / "brand.toml"
FONTS = REPO_ROOT / "config" / "brand" / "fonts"
PAGES = {
    "/": "Weekly Insights",
    "/inbox": "Approvals",
    "/my-work": "My work",
    "/sources": "Sources",
    "/signals": "Signals",
}
PAGE_FILES = ("page.html", "inbox.html", "my_work.html", "sources.html", "signals.html")
REQUIREMENT_ID = re.compile(r"\b(?:N?FR|US|D)-\d+\b")
CLAIM_ID = re.compile(r"\b(?:PP|KM|PF)\d+\b")  # the ids code gives the brief's claims and the product facts
TONES = {"red", "amber", "warning", "green", "neutral"}  # the tones common.css draws
CODE_WORDS = re.compile(r"\b(?:[Cc]ode (?:is|was|suggests|knows|could|cannot|can|did|does)|by code)\b")
LINK = "https://example.com/blog/this-week"


@pytest.fixture
def client(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.chdir(REPO_ROOT)  # the brand file names its logos from the repository folder, like every config path
    return TestClient(create_app(fast_settings(data_dir=tmp_path / "data", cache_dir=tmp_path / "cache")))


@pytest.fixture(scope="module")
def kit_client(tmp_path_factory) -> TestClient:
    """The app after one kit run, shared by the tests that only read what it shows."""
    folder = tmp_path_factory.mktemp("kit")
    settings = fast_settings(data_dir=folder / "data", cache_dir=folder / "cache", sample_folders=(KIT_DIR,))
    client = TestClient(create_app(settings))
    client.post("/api/runs", data={"folder": "sample:kit", "cta_url": LINK})
    return client


def brand_client(brand: Path, fonts: Path = FONTS) -> TestClient:
    """Only this module's routes, on a brand file of the test's own."""
    app = FastAPI()
    app.include_router(pages.routes(fast_settings(), brand=brand, fonts=fonts))
    return TestClient(app)


def custom_properties(css: str) -> dict[str, str]:
    return dict(re.findall(r"--([a-z0-9-]+):\s*([^;]+);", css))


# ---------------------------------------------------------------- contrast, from the WCAG 2.1 definition


def relative_luminance(colour: str) -> float:
    digits = colour.strip().lstrip("#")
    digits = "".join(c * 2 for c in digits) if len(digits) == 3 else digits
    linear = []
    for i in (0, 2, 4):
        c = int(digits[i : i + 2], 16) / 255
        linear.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def ratio(one: str, other: str) -> float:
    a, b = sorted((relative_luminance(one), relative_luminance(other)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def hue(colour: str) -> float:
    digits = colour.lstrip("#")
    red, green, blue = (int(digits[i : i + 2], 16) / 255 for i in (0, 2, 4))
    return colorsys.rgb_to_hsv(red, green, blue)[0] * 360


def hue_distance(one: str, other: str) -> float:
    """How far apart two hues are on the colour wheel, which wraps at 360 degrees."""
    distance = abs(hue(one) - hue(other)) % 360
    return min(distance, 360 - distance)


# ---------------------------------------------------------------- what common.js holds as data


def js_data(name: str) -> Any:
    """A table common.js writes as data, `const NAME = {...};` or `[...]`, read as JSON."""
    common = (WEB / "common.js").read_text(encoding="utf-8")
    return json.loads(re.search(rf"^const {name} = (.*?);$", common, re.MULTILINE | re.DOTALL).group(1))


def js_icons() -> dict[str, tuple[str, list[list[Any]]]]:
    """The icon table of common.js: each name with the Lucide icon it copies and its shapes."""
    common = (WEB / "common.js").read_text(encoding="utf-8")
    rows = re.findall(r'^  "([a-z-]+)": (\[.*\]),  // ([a-z-]+)$', common, re.MULTILINE)
    return {name: (lucide, json.loads(shapes)) for name, shapes, lucide in rows}


def svg_shapes(path: Path) -> list[list[Any]]:
    """The shapes of an SVG file, as the icon table writes them: [tag, attributes]."""
    return [[child.tag.split("}")[-1], dict(child.attrib)] for child in ET.parse(path).getroot()]


# ---------------------------------------------------------------- what a page shows


class Shown(HTMLParser):
    """The text a page shows a person: its text outside scripts, styles and comments, and the attributes a screen
    reader reads aloud."""

    SPOKEN = {"alt", "title", "placeholder", "aria-label"}

    def __init__(self, page: str) -> None:
        super().__init__()
        self.text: list[str] = []
        self.hidden = 0
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.feed(page)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))
        if tag in ("script", "style"):
            self.hidden += 1
        self.text += [value for name, value in attrs if name in self.SPOKEN and value]

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self.hidden -= 1

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.text.append(data)


def page_script(page: str) -> str:
    return page.split("<script>", 1)[1]


def strings_shown(screen: Any, key: str = "") -> list[str]:
    """Every string of a screen's JSON that the page can show: all of them but the ids it only sends back."""
    if key in {"requirement", "id", "run_id", "check_id", "key", "angle_id", "draft_key", "ref", "source_ids"}:
        return []
    if isinstance(screen, str):
        return [screen]
    if isinstance(screen, dict):
        return [text for name, value in screen.items() for text in strings_shown(value, name)]
    if isinstance(screen, list):
        return [text for value in screen for text in strings_shown(value, key)]
    return []


# ---------------------------------------------------------------- NFR-07: the brand comes from its file


def test_nfr07_a_colour_changed_in_the_brand_file_changes_the_screens(tmp_path):
    brand = tmp_path / "brand.toml"
    brand.write_text(BRAND.read_text(encoding="utf-8").replace('primary = "#ff5a06"', 'primary = "#2255aa"'))
    before = custom_properties(brand_client(BRAND).get("/brand.css").text)

    response = brand_client(brand).get("/brand.css")

    after = custom_properties(response.text)
    assert response.headers["content-type"].startswith("text/css") and response.headers["cache-control"] == "no-cache"
    assert (before["brand-primary"], after["brand-primary"]) == ("#ff5a06", "#2255aa")
    assert after["brand-primary-text"] != before["brand-primary-text"]
    common = (WEB / "common.css").read_text(encoding="utf-8")
    assert "--accent: var(--brand-primary," in common and "--accent-text: var(--brand-primary-text," in common
    assert "#ff5a06" not in common.lower()  # the screens never write the brand's colour themselves


def test_nfr07_every_value_of_the_brand_file_becomes_a_custom_property():
    raw = tomllib.loads(BRAND.read_text(encoding="utf-8"))

    css = custom_properties(brand_client(BRAND).get("/brand.css").text)

    assert all(css[f"brand-{key.replace('_', '-')}"] == value for key, value in raw["colours"].items())
    assert (css["brand-button-radius"], css["brand-card-radius"]) == (raw["shape"]["button_radius"], "16px")
    assert [css[f"brand-space-{n}"] for n in range(1, 8)] == [f"{step}px" for step in raw["shape"]["spacing"]]
    assert css["brand-font-body"].startswith('"Degular", "DM Sans"') and css["brand-font-body"].endswith("sans-serif")


def test_nfr07_the_name_and_the_logo_come_from_the_brand_file(tmp_path, monkeypatch):
    monkeypatch.chdir(REPO_ROOT)
    brand = tmp_path / "brand.toml"
    brand.write_text(
        '[company]\nname = "Example Hotels"\nproduct = "Example OS"\n[logo]\nmain = "config/brand/logo.svg"\n'
    )

    names = brand_client(brand).get("/api/brand").json()
    logo = brand_client(brand).get("/brand/logo/main")

    assert names == {"name": "Example Hotels", "product": "Example OS", "logos": {"main": "/brand/logo/main"}}
    assert logo.status_code == 200 and logo.headers["content-type"] == "image/svg+xml"
    assert brand_client(brand).get("/brand/logo/light_background").status_code == 404  # only what the file names


def test_nfr07_logos_and_fonts_are_served_by_their_name_never_by_a_path(client):
    assert client.get("/brand/logo/light_background").status_code == 200
    font = client.get("/brand/fonts/DMSans-Variable.woff2")
    assert font.status_code == 200 and font.headers["content-type"] == "font/woff2"
    for path in ("/brand/logo/unknown", "/brand/logo/..%2Fbrand.toml", "/brand/fonts/fonts.toml",
                 "/brand/fonts/OFL.txt", "/brand/fonts/..%2F..%2Fbrand.toml", "/brand/fonts/x.woff2"):  # fmt: skip
        assert client.get(path).status_code == 404, path


def test_nfr07_a_value_css_cannot_take_safely_is_left_out_and_named(tmp_path):
    brand = tmp_path / "brand.toml"
    brand.write_text(
        '[colours]\nprimary = "red; } body { display: none"\ncharcoal = "#333645"\n'
        '[shape]\ncard_radius = "16px */ body {"\n[fonts]\nbody = "Evil\\"; } *{x:y"\n'
    )

    css = brand_client(brand).get("/brand.css").text

    assert "display: none" not in css and "*{x:y" not in css and "body {" not in css
    assert "--brand-charcoal: #333645;" in css
    assert "Left out, not a value CSS can take safely: colours.primary, shape.card_radius, fonts.body." in css


def test_nfr07_a_spacing_of_true_is_not_a_length_and_a_woff_font_says_woff(tmp_path):
    brand = tmp_path / "brand.toml"
    brand.write_text("[shape]\nspacing = [8, true]\n")
    fonts = tmp_path / "fonts"
    fonts.mkdir()
    (fonts / "fonts.toml").write_text('[[font]]\nfamily = "Plain Sans"\nfile = "plain.woff"\n')

    css = brand_client(brand, fonts).get("/brand.css").text

    assert "--brand-space-" not in css and "shape.spacing" in css  # True is an int in Python, not a length
    assert 'url("/brand/fonts/plain.woff") format("woff");' in css


def test_nfr07_an_unreadable_brand_file_leaves_the_screens_on_their_defaults(tmp_path):
    missing = brand_client(tmp_path / "no-brand.toml")

    css = missing.get("/brand.css")

    assert css.status_code == 200 and "could not be read" in css.text and "--brand-" not in css.text
    assert missing.get("/api/brand").json() == {"name": "", "product": "", "logos": {}}
    assert "var(--brand-background, #" in (WEB / "common.css").read_text(encoding="utf-8")  # a default for each


def test_nfr07_the_font_is_free_shipped_with_its_licence_and_declared_for_the_brand_stack():
    listed = tomllib.loads((FONTS / "fonts.toml").read_text(encoding="utf-8"))["font"]

    css = brand_client(BRAND).get("/brand.css").text

    for font in listed:
        assert (FONTS / font["file"]).read_bytes()[:4] == b"wOF2"  # a woff2 file
        assert "SIL Open Font License" in (FONTS / font["licence"]).read_text(encoding="utf-8")
        assert f'font-family: "{font["family"]}";' in css and f'url("/brand/fonts/{font["file"]}")' in css
        assert font["family"] in tomllib.loads(BRAND.read_text(encoding="utf-8"))["fonts"]["body"]


def test_nfr07_nothing_is_loaded_from_the_internet(client):
    loaded = re.compile(
        r"""(?:\b(?:src|href)\s*=\s*["']|url\(\s*["']?|@import\s+["']?|fetch\(\s*["'`])\s*(?:https?:)?//"""
    )
    shared = [
        client.get("/assets/common.js").text,
        client.get("/assets/common.css").text,
        client.get("/brand.css").text,
    ]

    for text in [client.get(path).text for path in PAGES] + shared:
        assert not loaded.search(text)
        assert "<link" not in text or all(
            href.startswith("/") for href in re.findall(r'<link[^>]*href="([^"]+)"', text)
        )


def test_nfr07_the_email_button_wears_the_brand_colour_read_when_the_export_is_made(tmp_path, monkeypatch):
    draft = example_draft().model_copy(update={"cta_url": LINK})
    brand = tmp_path / "brand.toml"
    monkeypatch.setattr(pages, "BRAND", brand)

    brand.write_text('[colours]\nprimary = "#2255aa"\n')
    changed = hubspot_export(draft, fast_settings()).html
    brand.write_text('[colours]\nprimary = "red;} a{color:red"\n')
    unsafe = hubspot_export(draft, fast_settings()).html
    monkeypatch.setattr(pages, "BRAND", BRAND)
    real = hubspot_export(draft, fast_settings()).html

    assert "background:#2255aa;" in changed and "red;}" not in unsafe and f"background:{DEFAULT_BUTTON};" in unsafe
    colours = tomllib.loads(BRAND.read_text(encoding="utf-8"))["colours"]
    assert f"background:{colours['primary']};color:#ffffff;" in real and "font-size:19px;font-weight:700" in real
    assert ratio(colours["white"], colours["primary"]) >= 3.0  # large bold text: 3:1 is AA


# ---------------------------------------------------------------- NFR-07: contrast


def test_nfr07_contrast_is_computed_as_wcag_defines_it():
    assert round(pages.contrast("#000000", "#ffffff"), 2) == 21.0
    assert round(pages.contrast("#777", "#fff"), 2) == round(ratio("#777777", "#ffffff"), 2) == 4.48
    assert pages.contrast("#ff5a06", "#fefbf5") == pytest.approx(ratio("#ff5a06", "#fefbf5"))


def test_nfr07_the_brand_text_colours_and_the_placeholders_pass_aa_on_every_surface():
    colours = tomllib.loads(BRAND.read_text(encoding="utf-8"))["colours"]
    css = custom_properties(brand_client(BRAND).get("/brand.css").text)
    surfaces = [colours[name] for name in ("background", "card", "card_strong", "white")]

    for text in (colours["charcoal"], colours["charcoal_dark"], colours["text_muted"], css["brand-primary-text"]):
        assert min(ratio(text, surface) for surface in surfaces) >= 4.5, text
    for background in (colours["charcoal"], colours["charcoal_dark"], colours["teal"]):  # white text on them
        assert ratio(colours["white"], background) >= 4.5, background
    common = (WEB / "common.css").read_text(encoding="utf-8")
    assert "input::placeholder, textarea::placeholder { color: var(--muted); }" in common  # muted passes, above
    assert "--muted: var(--brand-text-muted," in common


def test_nfr07_the_focus_ring_stands_out_from_every_surface():
    colours = tomllib.loads(BRAND.read_text(encoding="utf-8"))["colours"]
    common = (WEB / "common.css").read_text(encoding="utf-8")

    assert "--focus: var(--brand-blue," in common and ":focus-visible { outline: 3px solid var(--focus)" in common
    for surface in ("background", "card", "card_strong", "white"):  # WCAG 1.4.11: 3:1 for what is not text
        assert ratio(colours["blue"], colours[surface]) >= 3.0, surface


def test_nfr07_the_brand_orange_is_too_light_for_small_text_so_a_darker_shade_is_used():
    colours = tomllib.loads(BRAND.read_text(encoding="utf-8"))["colours"]

    shade = pages.text_shade(colours["primary"], [colours["background"], colours["card_strong"]])

    assert ratio(colours["primary"], colours["background"]) < 4.5 <= ratio(shade, colours["card_strong"])
    assert hue_distance(shade, colours["primary"]) <= 2  # the same orange, darker
    assert pages.text_shade("#333645", [colours["background"]]) == "#333645"  # a dark colour is kept as it is


def test_nfr07_status_colours_pass_aa_and_stand_apart_from_the_brand_orange():
    status = custom_properties((WEB / "common.css").read_text(encoding="utf-8").split("}", 1)[0])
    colours = tomllib.loads(BRAND.read_text(encoding="utf-8"))["colours"]

    css = (WEB / "common.css").read_text(encoding="utf-8")
    pages = css + "".join(path.read_text(encoding="utf-8") for path in [*WEB.glob("*.html"), *WEB.glob("*.js")])
    defined = set(re.findall(r"--((?:red|amber|warning|green|neutral)-[a-z]+):", css))
    assert {f"{tone}-{part}" for tone in TONES for part in ("ink", "bg")} <= defined  # what the pills draw with
    assert [name for name in sorted(defined) if f"var(--{name})" not in pages] == []  # none that nothing draws with
    for tone in ("red", "amber", "warning", "green", "neutral"):
        ink, background = status[f"{tone}-ink"], status[f"{tone}-bg"]
        assert ratio(ink, background) >= 4.5, tone
        assert min(ratio(ink, colours[name]) for name in ("background", "card", "white")) >= 4.5, tone
    for tone in ("red", "amber", "green", "warning"):  # the edge and icon of a status is never the brand's orange
        assert hue_distance(status[f"{tone}-line"], colours["primary"]) >= 15, tone
    assert hue(status["amber-line"]) - hue(colours["primary"]) >= 15  # amber is a gold, on the yellow side


def mix(colour: str, share: float, base: str = "#ffffff") -> str:
    """CSS color-mix(in srgb, colour share, base): each channel mixed in sRGB."""
    one, other = (bytes.fromhex(value.lstrip("#")) for value in (colour, base))
    return "#" + "".join(f"{round(a * share + b * (1 - share)):02x}" for a, b in zip(one, other, strict=True))


def test_nfr07_the_tints_of_the_final_style_pass_aa_under_their_text():
    colours = tomllib.loads(BRAND.read_text(encoding="utf-8"))["colours"]
    accent_text = custom_properties(brand_client(BRAND).get("/brand.css").text)["brand-primary-text"]
    common = (WEB / "common.css").read_text(encoding="utf-8")
    status = custom_properties(common.split("}", 1)[0])
    share = re.search(r"--accent-tint: color-mix\(in srgb, var\(--accent\) (\d+)%, #ffffff\);", common).group(1)
    tint = mix(colours["primary"], int(share) / 100)
    texts = [colours[name] for name in ("charcoal", "charcoal_dark", "charcoal_mid", "text_muted")]

    assert min(ratio(text, tint) for text in texts) >= 4.5  # the open app, a "what to do next" box, a figure
    assert ratio(accent_text, tint) >= 4.5  # their icon, and a team avatar's initials, in the orange's text shade
    assert ".avatar {" in common and "background: var(--accent-tint); color: var(--accent-text);" in common
    assert min(ratio(text, status["green-tint"]) for text in texts) >= 4.5  # an approved request's card
    for tone in ("warning", "amber", "green"):  # My work's figures: the number and its words on the tile
        assert min(ratio(text, status[f"{tone}-bg"]) for text in texts[:3]) >= 4.5, tone
    assert ratio("#ffffff", accent_text) >= 4.5  # a smaller orange button: white passes at any size
    assert ".button-accent { background: var(--accent-text); color: #fff;" in common


def test_nfr07_the_hue_distance_wraps_around_the_colour_wheel():
    assert hue_distance("#ff0000", "#ff0010") == pytest.approx(3.75, abs=0.1)  # 0° and 356°: 4° apart, not 356°


# ---------------------------------------------------------------- NFR-07: status, apps and icons, as data


def test_nfr07_every_status_a_page_shows_has_a_tone_a_word_and_an_icon():
    states, icons = js_data("STATES"), js_icons()
    severities = set(get_args(Signal.model_fields["severity"].annotation))

    assert set(states["check"]) == {status.value for status in CheckStatus}
    assert set(states["work"]) == {"no_draft", "draft_ready", "waiting_on_others", "waiting_on_you", "approved"}
    assert states["work"]["waiting_on_you"][1] == "Waiting for you"  # marketing_os.work, from the viewer's side
    assert set(states["request"]) == {"pending", "approved", "rejected", "closed"}  # web.inbox
    assert set(states["freshness"]) == {status.value for status in Freshness}
    assert set(states["severity"]) == severities
    for kind in states.values():
        for tone, word, icon_name in kind.values():
            assert tone in TONES and icon_name in icons and word and not re.search(r"\d", word)
    assert states["freshness"]["overdue"][0] == "warning"  # an overdue source never blocks: not an amber claim


def test_nfr07_status_is_a_tinted_pill_and_pills_are_for_status_only():
    css = (WEB / "common.css").read_text(encoding="utf-8")

    for tone in TONES:  # its tint behind its ink, which passes AA on it (tested above)
        assert f".status.tone-{tone} {{ background: var(--{tone}-bg); }}" in css
    status = re.search(r"\.status \{([^}]*)\}", css).group(1)
    assert "border-radius: var(--radius-pill)" in status and "text-transform" not in css
    rules = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)  # the style sheet without its comments
    pills = {selector.strip() for selector in re.findall(r"([^{}]+)\{[^}]*border-radius: var\(--radius-pill\)", rules)}
    assert pills == {".skip-link", ".button", ".status"}


def test_fr27_the_sidebar_lists_the_team_s_apps_with_icons_names_and_counts():
    common, css = (WEB / "common.js").read_text(encoding="utf-8"), (WEB / "common.css").read_text(encoding="utf-8")

    assert all(app["icon"] in js_icons() for app in js_data("APPS"))
    assert (
        'el("nav", { class: "shell-nav", "aria-label": "Pages", id: "shell-apps" })' in common
        and '"aria-current": app.id === shell.app' in common
    )
    assert "title: appName(app.id)" in common and 'el("span", { class: "nav-label" }, appName(app.id))' in common
    assert "badge.hidden = !counts[id];" in common  # a count shows only above zero
    assert 'el("span", { class: "switcher-label", id: "view-as-label" }, "Viewing as")' in common
    assert (
        ":root { --shell-width: 244px; }" in css
        and "--shell-width: 60px;" in css.split("@media (max-width: 1023px)")[1]
    )
    assert "background: var(--card); border-right: 1px solid var(--stroke);" in css  # a calm surface, a hairline


def test_fr27_the_sidebar_shows_my_work_then_the_team_s_apps_then_the_pages_every_app_shares():
    common, css = (WEB / "common.js").read_text(encoding="utf-8"), (WEB / "common.css").read_text(encoding="utf-8")
    groups = {app["id"]: app["group"] for app in js_data("APPS")}

    assert list(groups) == ["my_work", "weekly_email", "approvals", "sources", "signals"]
    assert groups == {
        "my_work": "",
        "weekly_email": "apps",
        "approvals": "apps",
        "sources": "shared",
        "signals": "shared",
    }
    labels = js_data("GROUPS")
    assert labels == {"": "", "apps": "Your apps", "shared": "Shared"}  # quiet words in sentence case (D-38)
    assert all(label[:1].isupper() and label[1:] == label[1:].lower() for label in labels.values() if label)
    assert 'label ? el("p", { class: "nav-group-label", id }, label) : null' in common
    assert 'el("ul", { "aria-labelledby": label ? id : null }, pages.map(link))' in common  # each group is named
    label_rule = re.search(r"\.nav-group-label \{([^}]*)\}", css).group(1)
    assert "font-size: 12.5px" in label_rule and "color: var(--muted)" in label_rule and "uppercase" not in css


def test_fr27_each_team_sees_only_its_apps_in_the_navigation(client):
    apps = {app["id"] for app in js_data("APPS")}

    teams = client.get("/api/teams").json()["teams"]

    assert all(set(team["apps"]) <= apps for team in teams)  # every app a team can see has its place
    seen = {team["id"]: set(team["apps"]) for team in teams}
    assert "weekly_email" not in seen["product_marketing"] and "approvals" in seen["product_marketing"]
    common = (WEB / "common.js").read_text(encoding="utf-8")
    assert "APPS.filter((app) => !team || team.apps.includes(app.id))" in common


def test_nfr07_the_icons_are_lucide_s_copied_unchanged_with_their_licence():
    folder = WEB / "icons"
    table = js_icons()

    shapes = {path.stem: svg_shapes(path) for path in folder.glob("*.svg")}

    assert "ISC License" in (folder / "LICENSE").read_text(encoding="utf-8")
    assert {lucide for lucide, _ in table.values()} | {"chevron-down"} == set(shapes)  # only the icons used
    assert all(drawn == shapes[lucide] for lucide, drawn in table.values())  # each as its file draws it
    chevron = shapes["chevron-down"][0][1]["d"]  # common.css draws it as a mask, for selects and folds
    assert f"%3Cpath d='{chevron}'/%3E" in (WEB / "common.css").read_text(encoding="utf-8")
    pages_text = " ".join((WEB / name).read_text(encoding="utf-8") for name in ("common.js", *PAGE_FILES))
    used = set(re.findall(r'icon\("([a-z-]+)"\)', pages_text)) | {state[2] for kind in js_data("STATES").values()
                                                                    for state in kind.values()}  # fmt: skip
    assert used <= set(table)


# ---------------------------------------------------------------- NFR-07: plain words, shown as text


@pytest.mark.parametrize("path", PAGES)
def test_nfr07_no_requirement_id_appears_on_a_page(client, path):
    page = client.get(path)

    shown = " ".join(Shown(page.text).text)

    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    assert not REQUIREMENT_ID.findall(shown) and "limiting element" not in shown.lower()
    code = re.sub(r"//.*", "", page_script(page.text))  # the script without its comments
    assert not REQUIREMENT_ID.findall(code) and ".requirement" not in code  # a check's id is never put on the page
    assert not CODE_WORDS.search(shown + code)  # the app, not "code", on the screen


def _file(name: str, role: AssetRole, confident: bool, *lines: str) -> Asset:
    """A file of the week with one section, read and classified."""
    section = Section(id="0000aaaa#1", heading=lines[0] if lines else "", level=1, lines=list(lines[1:]))
    return Asset(
        file_name=name,
        sha256="0" * 64,
        key="0000aaaa",
        role=role,
        role_confident=confident,
        role_reason="",
        sections=[section] if lines else [],
    )


def test_nfr07_the_messages_the_app_writes_when_unsure_say_the_app():
    """Made by the functions that write them, each message reaches the screen as an ignored item or a stop."""
    check = Verifier()
    about = DocumentFacts(date="sometime soon", review_rhythm="now and then")
    source = _file("notes.docx", AssetRole.BRIEF, True, "About", "Updated sometime soon.", "Reviewed now and then.")
    compile_source(about, Document("brief", source), AssetRole.BRIEF, {}, dt.date(2026, 1, 5), check)
    post = _file("post.docx", AssetRole.BLOG_POST, True, "Planner", "Planner shows the week ahead.", "Out some day.")
    fact = ProductFactAnswer(feature="Planner", introduced="some day", quote="Planner shows the week ahead.")
    answer = BlogAnswer(product_facts=[fact])
    compile_facts(answer, Document("blog post", post), Document("brief", source), dt.date(2026, 1, 5), check)
    documents = [
        _file(f"{role.value}.docx", role, True, "Heading", "A line.")
        for role in (AssetRole.BRIEF, AssetRole.RULES, AssetRole.BLOG_POST)
    ]
    unsure = _file("last week.docx", AssetRole.PREVIOUS_EMAIL, False, "Heading", "A line.")
    with pytest.raises(AssetsNotReadyError) as stopped:
        require_assets([*documents[1:], _file("maybe.docx", AssetRole.BRIEF, False, "Heading", "A line."), unsure])

    messages = {
        "could not read the date": check.ignored[0].reason,
        "could not read the review rhythm": check.ignored[1].reason,
        "could not resolve when": check.ignored[2].reason,
        "confirm which file it is, as the app is not sure": str(stopped.value),
        "The app is not sure about these files": str(stopped.value),
        "The app is not sure of the role of last week.docx": pipeline._not_ready([*documents, unsure]),
        "Not used: the app is not sure of its role": pipeline._left_to_owner([unsure])[0].reason,
    }
    assert len(check.ignored) == 3
    for words, message in messages.items():
        assert words in message and not CODE_WORDS.search(message), message
    assert all(message.startswith("The app could not") for message in (item.reason for item in check.ignored))


@pytest.mark.parametrize("path", PAGES)
def test_nfr07_no_two_elements_of_a_page_share_an_id(client, path):
    ids = [attrs["id"] for _, attrs in Shown(client.get(path).text).tags if attrs.get("id")]
    common = (WEB / "common.js").read_text(encoding="utf-8")

    assert len(ids) == len(set(ids)), sorted(id_ for id_ in ids if ids.count(id_) > 1)
    assert "id: `nav-count-${app.id}`" in common and not [id_ for id_ in ids if id_.startswith("nav-count-")]


def test_nfr07_no_requirement_id_reaches_the_screen_on_the_kit(tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data", cache_dir=tmp_path / "cache", sample_folders=(KIT_DIR,))
    client = TestClient(create_app(settings))

    screen = client.post("/api/runs", data={"folder": "sample:kit", "cta_url": LINK}).json()

    shown = strings_shown(screen)
    assert screen["pack"]["draft"] and screen["checks"]["checks"]
    assert [text for text in shown if REQUIREMENT_ID.search(text)] == []
    assert [text for text in shown if "limiting element" in text.lower() or "second read" in text.lower()] == []
    assert [text for text in shown if CODE_WORDS.search(text)] == []  # "the app", never "code", in what is shown
    left_out = [item["label"] for group in screen["pack"]["ignored"]["groups"] for item in group["items"]]
    assert left_out and not [label for label in left_out if re.search(r"#t?\d", label)]  # never a transcript's id
    assert "call transcript 1" in left_out or any(label.startswith("call transcript ") for label in left_out)


def test_fr22_what_blocks_approval_is_one_row_per_part_each_line_saying_what_to_do():
    part = whole_draft(example_draft())
    result = CheckResult(
        checks=[
            make_check(part, "FR-15", "body words", CheckStatus.GREEN, "", "136 words (120–150)."),
            make_check(part, "FR-04", "overdue", CheckStatus.WARNING, "", "The brief is overdue.", "Ask its owner."),
            make_check(part, "FR-19", "banned word", CheckStatus.RED, "x", '"x" is a word not to use.', "Use another."),
            make_check(part, "FR-15", "subject length", CheckStatus.RED, "", "The subject is too long.", "Shorten it."),
        ]
    )

    view = checks_view(result, [], frozenset())

    (row,) = view["rows"]  # the two reds, on one part: one row, one action
    assert (row["part_label"], row["state"], row["action"]) == ("Whole draft", "must_change", "show")
    assert [(line["by"], line["words"], line["next_step"]) for line in row["findings"]] == [
        ("Code", '"x" is a word not to use.', "Use another."),  # what is wrong, and what to do (FR-22)
        ("Code", "The subject is too long.", "Shorten it."),
    ]
    assert [check["reason"] for check in view["worth_a_look"]] == ["The brief is overdue."]
    assert not {"groups", "to_send", "counts"} & set(view)  # the panel reads the rows
    assert view["blocking_reasons"] == ["2 red checks to fix"]
    assert view["approve_label"] == "Approve and export: blocked, 2 red checks to fix"


@pytest.mark.parametrize("path", PAGES)
def test_nfr07_markup_from_the_data_is_shown_as_text(client, path):
    script = page_script(client.get(path).text)
    common = client.get("/assets/common.js").text

    for markup in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "DOMParser", "createRange"):
        assert markup not in script and markup not in common
    assert "node.append(child)" in common and "createElementNS" in common  # text nodes, and icons shape by shape
    if path == "/":  # the export's preview is the one place HTML is shown: in a frame that runs nothing
        assert 'sandbox=""' in client.get(path).text and script.count("srcdoc") == 1
    else:
        assert "srcdoc" not in script


@pytest.mark.parametrize("path", PAGES)
def test_nfr07_every_page_wears_the_shell_and_works_by_keyboard(client, path):
    page = client.get(path).text
    tags = Shown(page).tags

    assert '<html lang="en">' in page and 'name="viewport"' in page
    assert '<link rel="stylesheet" href="/brand.css">' in page and '<script src="/assets/common.js"></script>' in page
    assert '<header class="shell" id="shell"></header>' in page and 'id="page-content"' in page
    assert "shell-blocked" not in page  # no page that says a team does not use an app: it lands on its My work
    assert 'startShell({ app: "' in page and f'title: "{PAGES[path]}"' in page
    assert ("a", {"class": "skip-link", "href": "#main"}) in tags and ("main", {"id": "main", "tabindex": "-1"}) in tags
    labelled = {attrs.get("for") for tag, attrs in tags if tag == "label"}
    for tag, attrs in tags:  # every control has a label, or a name of its own
        if tag in ("input", "select", "textarea") and attrs.get("type") != "radio" or tag == "select":
            assert attrs.get("id") in labelled or attrs.get("aria-label"), (path, attrs)
        if attrs.get("aria-label") and tag in ("div", "span"):  # a name on a plain box needs a role to be read
            assert attrs.get("role"), (path, attrs)
    headings = [int(tag[1]) for tag, _ in tags if re.fullmatch(r"h[1-6]", tag)]
    assert headings[0] == 1 and all(
        later - earlier <= 1 for earlier, later in zip(headings, headings[1:], strict=False)
    )


# ---------------------------------------------------------------- the pages on the agreed API


def test_fr27_my_work_is_a_task_list_from_its_api(client):
    script = page_script(client.get("/my-work").text)

    assert "/api/my-work${teamQuery()}" in script and "/api/signals${teamQuery()}" in script
    assert 'el("div", { class: "columns" }' in script  # "Waiting for you" beside "This week"
    assert '"Nothing waits for you."' in script and "weeks(items).map(workLine)" in script  # one line per app
    assert 'counted(earlier.length, "earlier run", "earlier runs")' in script  # the earlier runs, under the line
    assert 'el("summary", {}, "Details")' in script and "No draft: the run stopped before writing one." in script
    assert 'chip("work", item.status)' in script  # the status from the shared table


def test_fr27_my_work_lists_another_team_s_work_after_its_own_and_leads_to_the_team_s_own_page(client):
    script = page_script(client.get("/my-work").text)
    page = client.get("/my-work").text

    assert "...rows.filter((row) => !sharedItem(row.latest)), ...rows.filter((row) => sharedItem(row.latest))" in script
    assert 'shared && item.role_words ? el("div", { class: "reason" }, item.role_words) : null' in script  # as sent
    assert 'const SHARED_ACTIONS = { approver: "Open in Approvals", source_owner: "Open in Sources" };' in script
    assert "href: withTeam(item.link) }, SHARED_ACTIONS[item.role]" in script  # the server's link, by role
    assert "read-only" not in script  # nothing opens another team's app read-only (D-48)
    assert (
        "wait.team === team.id ? `Waiting for you: ${wait.what}` : `Waiting on ${wait.team_name}: ${wait.what}`"
        in script
    )
    assert "href: withTeam(event.item.link) }" in script  # recent activity leads where its item does, by role
    assert ".work-item.shared .what { color: var(--ink-mid); }" in page  # quieter than the team's own


def test_fr27_switching_team_opens_its_my_work_and_a_team_never_enters_an_app_it_does_not_use(client):
    page = client.get("/").text
    script = page_script(page)
    common = (WEB / "common.js").read_text(encoding="utf-8")

    assert "if (!shell.team || id !== shell.team.id) switchTeam(id);" in common  # "Viewing as"...
    assert ") switchTeam(wanted);" in common  # ...or the address
    assert 'if (shell.app === "my_work") { chooseTeam(id); return; }' in common  # My work reads the team's data
    assert "location.assign(`/my-work#${new URLSearchParams({ team: id })}`);" in common  # any other page opens it
    assert 'const allowed = shell.app === "my_work" || shell.team.apps.includes(shell.app);' in common
    assert "location.replace(`/my-work#${new URLSearchParams({ team: shell.team.id, from: shell.app })}`);" in common
    assert "if (guard() && shell.onTeam) shell.onTeam(shell.team);" in common  # a page left loads nothing
    assert "is not one of ${shell.team.name}'s apps, so its My work opened." in common  # My work says why
    assert "reads" not in common.split("function startShell")[1].split(")")[0]  # nobody reads an app read-only
    assert 'startShell({ app: "weekly_email", title: "Weekly Insights" });' in script and "readsRun" not in script
    assert 'href="/inbox"' not in page  # the email app links to no app its team does not use


def test_fr23_an_earlier_version_still_opens_read_only(client):
    page = client.get("/").text
    script = page_script(page)

    for hidden in ("#new-run", "#edit-hint", "#approve", "#rerun", ".angle-line details"):
        assert f"body.reading {hidden}" in page  # nothing that changes the run
    assert "body.reading .row-actions .button { display: none; }" in page  # no Ask; "Show in the draft" stays
    assert "input.readOnly = locked;" in script and "!state.reading) recheck();" in script
    assert "!state.reading ? keptEdits(pack) : null" in script  # an earlier version shows what was sent


def test_fr30_what_waits_on_a_team_is_counted_in_sentences_everywhere(client):
    inbox = page_script(client.get("/inbox").text)
    work = page_script(client.get("/my-work").text)
    common = (WEB / "common.js").read_text(encoding="utf-8")

    assert 'bySentence(requests).filter((group) => sentenceStanding(group) === "pending").length' in inbox  # cards
    assert '`${counted(waiting, "sentence", "sentences")} waiting`' in inbox
    assert '"sentence to approve|sentences to approve"' in common  # the sidebar's badge
    assert '"Sentences waiting for you"' in work and "Claims waiting" not in work


def test_fr30_two_claims_of_one_sentence_wait_on_their_owner_as_one_sentence():
    draft = example_draft()
    sentence = draft.body[0]
    one, other = (
        make_check(
            Part("body", sentence.text, 0), "FR-18", rule, CheckStatus.AMBER, span, "Not in the brief.", "", "PMM"
        )
        for rule, span in (("product fact", sentence.text[:12]), ("second read", sentence.text))
    )
    asked = dt.datetime(2026, 11, 27, 9, 0, tzinfo=dt.UTC)
    requests = [
        ApprovalRequest(id=f"r{n}", check_id=check.id, claim=check.span, sentence=sentence.text, owner_team="PMM",
                        requested_by="weekly_email", created_at=asked)
        for n, check in enumerate((one, other))
    ]  # fmt: skip

    view = checks_view(CheckResult(checks=[one, other]), requests, frozenset(), draft)

    assert view["blocking_reasons"] == ["1 sentence waiting on PMM"]  # two claims, one card in the inbox


def test_fr27_my_work_opens_on_four_figures_and_lists_recent_activity(client):
    page = client.get("/my-work").text
    script = page_script(page)

    assert (
        '["approved", "green", thisWeek.filter((item) => item.status === "approved").length, "Approved this week"]'
        in script
    )
    assert '["signals", "bell", ownSignals(signals), "Open signals"]' in script
    assert '"Recent activity"' in script and "events.slice(0, RECENT)" in script  # newest first, a few
    assert 'chip("request", "pending", "Sent for approval")' in script and "request.decided_at" in script
    assert "const groups = bySentence(" in script and '"Sentence approved"' in script  # one line a sentence
    assert "if (item.draft_ready_at)" in script and "if (item.approved_at" in script  # the run's own moments
    assert "return item && (" in script  # a request of a run this team does not see is left out


def test_fr20_a_refused_approval_says_why_at_the_top_of_the_step_the_owner_lands_on(client):
    page = client.get("/").text
    script = page_script(page)
    body = script[script.index("async function approve() {") :]
    body = body[: body.index("\n}\n")]

    draft_step = page[page.index('<section id="step-draft"') :]
    assert draft_step.index('<div id="refusal"') < draft_step.index('<div id="pack"')  # the top of step 2
    assert 'if (state.step === 2) fill($("refusal"), callout("amber", "Not approved yet.", error.message));' in body
    assert body.index("renderChecks(error.data.checks)") < body.index('fill($("refusal"), callout(')  # after the move
    render = script[script.index("function renderChecks(checks) {") :]
    assert 'fill($("refusal"))' not in render[: render.index("\n}\n")]  # a check of the same texts keeps it...
    for name in (
        "function edited(name, index, textarea) {",
        "function showScreen(data) {",
        "async function approve() {",
    ):
        start = script.index(name)
        assert 'fill($("refusal"));' in script[start : script.index("\n}\n", start)]  # ...until the owner acts


def test_fr23_the_emails_list_counts_its_weeks_apart_from_its_emails(client):
    script = page_script(client.get("/").text)
    start = script.index("function drawEmails(data) {")
    body = script[start : script.index("\n}\n", start)]

    assert "const weeks = new Set(emails.map((email) => email.week)).size;" in body  # one row a week and audience
    header = (
        '`${counted(weeks, "week", "weeks")} · ${counted(emails.length, "email", "emails")} · ${approved} approved`'
    )
    assert f'emails.length ? {header} : "No email yet"' in body  # "1 week · 3 emails · 2 approved"
    assert 'counted(emails.length, "week", "weeks")' not in script


def test_fr22_a_claim_its_owner_approved_says_who_approved_it_among_the_passed_checks(client):
    script = page_script(client.get("/").text)
    body = script[script.index("function folded(id, title, checks, tone) {") :]
    body = body[: body.index("\n}\n")]

    approved = body.index("check.approved_by ? `Approved by ${check.approved_by}. ` : null")
    assert body.index("`${check.part_label}: `") < approved < body.index("check.reason")  # who, then why it was amber


def test_fr27_another_teams_run_shows_a_draft_as_written_not_ready_for_review(client):
    script = page_script(client.get("/my-work").text)
    start = script.index("function stateChip(item) {")
    body = script[start : script.index("\n}\n", start)]

    assert 'sharedItem(item) && item.status === "draft_ready" ? chip("work", "draft_ready", "Draft written")' in body
    assert ': chip("work", item.status);' in body  # the owner team's "Ready for review", and every other state
    assert 'if (item.status !== "no_draft") return stateChip(item);' in script  # this week's line
    assert 'earlier.map((run) => el("li", {}, stateChip(run),' in script  # and its earlier runs
    assert js_data("STATES")["work"]["draft_ready"][1] == "Ready for review"


def test_fr27_recent_activity_says_draft_written_and_shows_another_team_only_its_sentences(client):
    script = page_script(client.get("/my-work").text)
    body = script[script.index("function activity(items, requests) {") :]
    body = body[: body.index("\n}\n")]

    assert 'chip("work", "draft_ready", "Draft written")' in body  # not the status "Ready for review"
    assert 'const ownsApp = (item) => item.role === "owner";' in body  # the team that owns the app sees all of it
    assert "ownsApp(item) || (team && group[0].team === team.id)" in body  # any other team: the sentences sent to it
    assert "ownsApp(item) || sentTo.has(item.run_id)" in body  # and the approval of the emails they belong to
    assert body.index("if (!ownsApp(item)) continue;") < body.index('"Draft written"')  # no draft news for it
    assert body.index("if (!ownsApp(item)) continue;") < body.index('chip("work", "no_draft")')


def test_fr27_my_work_names_the_app_once_and_says_whom_a_run_waits_on_first(client):
    script = page_script(client.get("/my-work").text)

    assert "item.title.startsWith(`${name} · `) ? item.title.slice(name.length + 3)" in script  # "Independents"
    assert "`Waiting on ${wait.team_name}: ${wait.what}`" in script  # "Waiting on Product Marketing: 3 approvals"
    assert "run.run_id" not in script  # an earlier run is named by when it was updated, also for a screen reader


def test_fr27_my_work_items_give_the_week_they_are_for(tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data", cache_dir=tmp_path / "cache", sample_folders=(KIT_DIR,))
    client = TestClient(create_app(settings))
    client.post("/api/runs", data={"folder": "sample:kit", "cta_url": LINK})

    (item,) = client.get("/api/my-work?team=demand_generation").json()["items"]

    assert item["as_of"] == settings.as_of.isoformat()


def test_fr28_with_no_source_yet_the_sources_page_links_into_the_email_app_only_for_a_team_that_uses_it(client):
    script = page_script(client.get("/sources").text)

    assert 'const writes = !team || team.apps.includes("weekly_email");' in script
    assert 'actions: writes ? [el("a", { class: "action", href: withTeam("/") }, "Go to Weekly Insights"' in script


def test_fr28_the_sources_page_is_a_table_whose_rows_open_on_the_notes(client):
    script = page_script(client.get("/sources").text)

    assert "/api/sources${teamQuery()}" in script
    assert '["Source", "Owner", "Review", "Next review", "Used by"]' in script
    assert "rowThatOpens(name, cells, details, 5)" in script and "source.notes" in script
    assert 'chip("freshness", source.status)' in script and '"No owner"' in script


def test_nfr07_the_inbox_names_a_run_by_its_app_and_week_and_links_into_no_app(client):
    script = page_script(client.get("/inbox").text)

    assert "`${request.asked_by} · ${formatDate(request.run.as_of, true)}`" in script
    assert 'el("p", { class: "meta run-line" }, el("span", {}, runName(first)),' in script
    assert "run.link" not in script  # the team that decides does not use the app that wrote the email (D-48)


def test_fr27_product_marketing_s_item_for_the_email_opens_the_inbox_on_that_email_s_sentences(client):
    script = page_script(client.get("/inbox").text)

    assert 'state.run = params.get("run") || "";' in script  # /inbox#run=…, as My work links it
    assert "state.run ? data.requests.filter((request) => request.run.id === state.run) : data.requests" in script
    assert "`Showing the sentences of ${name}.`" in script and '"Show every email"' in script


def test_fr29_the_signals_page_lists_the_team_s_own_then_the_rest_for_information(client):
    script = page_script(client.get("/signals").text)

    assert "/api/signals${teamQuery()}" in script
    page = client.get("/signals").text
    assert "!signal.for_information" in script and 'id="tab-info" aria-controls="info-panel"' in page  # two tabs
    assert '["Signal", "Severity", "Owner / Team", "Last seen"]' in script
    assert "rowThatOpens(signal.title, cells, opened(signal), 4)" in script and "item.label" in script
    assert "`Seen ${signal.count} times`" in script  # how often, under the date it was last seen
    assert 'signal.kind !== "source_overdue"' in script  # an overdue source's date is said, not quoted


def test_fr29_signal_evidence_is_named_in_words_never_by_an_id(tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data", cache_dir=tmp_path / "cache", sample_folders=(KIT_DIR,))
    client = TestClient(create_app(settings))
    client.post("/api/runs", data={"folder": "sample:kit", "cta_url": LINK})

    signals = client.get("/api/signals?team=product_marketing").json()["signals"]

    labels = [evidence["label"] for signal in signals for evidence in signal["evidence"]]
    assert labels and not [label for label in labels if re.search(r"#t?\d|^(?:PP|KM)\d", label)]
    assert {"positioning brief: proof point 1", "positioning brief: key message 2", "call transcript 3"} <= set(labels)
    assert any(label.startswith("blog post: ") for label in labels)
    overdue = {signal["evidence"][0]["label"] for signal in signals if signal["kind"] == "source_overdue"}
    assert "positioning brief: last updated 14 August 2026" in overdue  # the brief's, whatever else the team owns


@pytest.mark.parametrize("path", ["/api/signals?team=", "/api/approvals?decided=true&team=", "/api/my-work?team="])
@pytest.mark.parametrize("team", ["product_marketing", "demand_generation"])
def test_nfr07_no_claim_id_reaches_a_page_from_the_os_apis(kit_client, path, team):
    shown = strings_shown(kit_client.get(f"{path}{team}").json())

    assert [text for text in shown if CLAIM_ID.search(text) or REQUIREMENT_ID.search(text)] == []


def test_nfr07_no_claim_id_reaches_the_review_screen_on_the_kit(kit_client):
    run_id = kit_client.get("/api/my-work?team=demand_generation").json()["items"][0]["run_id"]

    shown = strings_shown(kit_client.get(f"/api/runs/{run_id}").json())

    assert shown and [text for text in shown if CLAIM_ID.search(text)] == []


def test_fr29_every_signal_kind_says_what_to_do_next_in_a_few_words_and_in_a_sentence():
    assert set(NEXT_STEPS) == set(SignalKind)
    for short, sentence in NEXT_STEPS.values():
        assert len(short.split()) <= 6 and not short.endswith(".")  # a row's few words
        assert sentence.endswith(".") and sentence[0].isupper() and short.split()[0] in sentence  # its sentence


def owned_signals(client: TestClient) -> list[dict[str, Any]]:
    """Every signal of the kit once, from the team that owns it, whatever teams the configuration names."""
    teams = [team["id"] for team in client.get("/api/teams").json()["teams"]]
    signals = (signal for team in teams for signal in client.get(f"/api/signals?team={team}").json()["signals"])
    return [signal for signal in signals if not signal["for_information"]]


def test_fr29_on_the_kit_every_signal_says_what_to_do_next(kit_client):
    signals = owned_signals(kit_client)

    assert signals and all(signal["next_step_short"] and signal["next_step"] for signal in signals)
    assert all("{" not in signal["next_step"] for signal in signals)
    (outdated,) = {signal["key"]: signal for signal in signals if signal["kind"] == "outdated_answers"}.values()
    assert outdated["next_step"].endswith("the product fact changed on 1 October 2026.")  # approval mode came in


def test_fr29_outdated_answers_whose_fact_has_no_date_still_say_what_to_do():
    evidence = [Evidence(ref="c1", quote="q")]
    signal = Signal.create(SignalKind.OUTDATED_ANSWERS, "Rep answers made outdated", "medium", evidence)

    assert next_step(signal, None) == OUTDATED_WITHOUT_DATE


def test_fr29_rep_signals_with_the_same_title_stand_apart_in_their_rows(kit_client):
    signals = owned_signals(kit_client)

    guarantees = [signal for signal in signals if signal["title"] == "A rep promised a guaranteed result"]
    assert len(guarantees) == 3 and len({signal["detail"] for signal in guarantees}) == 3
    assert any(signal["detail"].startswith('call_012 (call export): "And we guarantee') for signal in guarantees)
    assert all(signal["detail"] == "" for signal in signals if signal["kind"] != "rep_issue")  # titles say the rest


def test_fr29_the_signals_page_searches_titles_and_quotes_in_the_page(client):
    script = page_script(client.get("/signals").text)

    assert "[signal.title, signal.detail, ...signal.evidence.map((item) => item.quote)]" in script
    assert "searchable(signal).includes(words)" in script and "api(" not in script.split("function searchable")[1]
    page = client.get("/signals").text
    assert 'id="search-count" role="status" aria-live="polite"' in page  # how many match, read out
    assert 'counted(matches, "signal matches", "signals match")' in script
    assert 'panel.removeAttribute("tabindex"); else panel.tabIndex = 0;' in script  # a message alone takes the focus


def test_fr29_an_open_signal_links_to_its_source_on_the_sources_page(client):
    script = page_script(client.get("/signals").text)
    sources = page_script(client.get("/sources").text)

    assert "withTeam(`/sources#${new URLSearchParams({ file: signal.source_file })}`)" in script
    assert "signal.source_file\n    ? el(" in script  # only a signal about a source has the link
    assert "row.dataset.file = source.file_name;" in sources and "candidate.dataset.file === file" in sources


def test_fr30_an_inbox_card_decides_on_the_right_and_an_approved_one_is_tinted(client):
    page = client.get("/inbox").text
    script = page_script(page)

    assert ".request.approved { background: var(--green-tint); }" in page
    assert (
        '"button button-accent", "aria-label": "Approve this sentence"' in script
        and 'icon("check"), "Approve")' in script
    )
    assert '"button button-outline", "aria-label": "Reject this sentence"' in script
    assert 'sourceList(sources, false, "file")' in script  # its sources as a row of its own


def test_fr27_viewing_as_is_a_button_that_opens_a_list_of_the_teams():
    common = (WEB / "common.js").read_text(encoding="utf-8")

    assert '"aria-haspopup": "listbox", "aria-expanded": "false", "aria-controls": "team-menu"' in common
    assert '"aria-labelledby": "view-as-label team-name"' in common  # read as "Viewing as Demand Generation"
    assert 'role: "listbox", "aria-labelledby": "view-as-label", hidden: true, onkeydown: menuKeys' in common
    assert (
        'role: "option", "aria-selected": String(chosen), tabindex: "-1"' in common
        and 'chosen ? icon("check")' in common
    )
    assert "{ ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: options.length - 1 }" in common
    assert 'event.key === "Escape") { event.preventDefault(); closeMenu(true); }' in common  # focus back on the button
    assert 'document.addEventListener("pointerdown", clickOutside, true);' in common
    assert "pickTeam(team.id)" in common and "chooseTeam(id);" in common  # the same change as before
    assert "<select" not in common and 'el("select"' not in common


def test_fr27_the_folded_sidebar_still_says_which_team_is_selected():
    common = (WEB / "common.js").read_text(encoding="utf-8")
    css = (WEB / "common.css").read_text(encoding="utf-8")

    assert '$("team-short").textContent = initials(shell.team.name);' in common  # the avatar's initials
    folded = css.split("@media (max-width: 1023px)")[1]
    assert ".switcher-label, .switcher-name { position: absolute !important;" in folded  # the avatar alone shows
    assert ".switcher-button .avatar { width: 34px;" in folded


def test_fr29_the_signals_page_shows_what_to_do_next_and_what_sets_a_rep_s_signal_apart(client):
    script = page_script(client.get("/signals").text)

    assert "`Next: ${signal.next_step_short}`" in script and "information ? null" in script  # in the team's own rows
    assert '"What to do next"' in script and 'el("p", {}, signal.next_step)' in script  # in a sentence, when open
    assert 'el("h3", {}, who)' not in script  # bold words, not a heading under the page's h1
    assert 'signal.detail ? el("span", { class: "kind" }, signal.detail) : null' in script


def test_fr29_evidence_code_cannot_place_is_named_by_its_file():
    assert evidence_label("a1b2c3d4#7", None, "04 Last email.docx") == "04 Last email.docx: section 7"
    assert evidence_label("row-12", None, "calls.xlsx") == "calls.xlsx: row-12"  # an export's own call id
    assert evidence_label("brief", None) == "positioning brief"
    assert evidence_label("calls.xlsx", None, "calls.xlsx") == "calls.xlsx"


def test_fr22_the_review_screen_puts_the_draft_beside_what_blocks(client):
    page = client.get("/").text
    script = page_script(page)

    assert page.index('id="draft-panel"') < page.index('class="side"')  # the draft first, the checks beside it
    for tab in ("draft-tab", "why", "used", "ignored", "manual", "sources"):  # one card, its parts in tabs
        assert f'aria-controls="{tab}"' in page and f'id="{tab}"' in page
    order = [page.index(f'id="tab-{tab}"') for tab in ("draft", "why", "used", "ignored", "manual", "sources")]
    assert order == sorted(order) and "`(${ignored.count})`" in script and "`(${used.length})`" in script  # counted
    assert "open: Boolean(state.openFolds[id])" in script  # a folded part the owner opened stays so
    assert 'el("div", { class: "editor" }, body)' in script  # the body's parts, each its own field, in one box
    assert 'enabled ? [icon("send"), "Approve and export"]' in script  # the send icon when it can be pressed
    assert "state.pack && state.pack.draft && !state.pack.approved_at && state.checks" in script  # never with no draft
    assert script.count("drawApprove();") == 2  # after the checks, and after anything that was on its way
    assert "fill(marks, row ? chip(kind, status, row.state_words) : null," in script  # a part shows its row's state
    assert 'chip("check", "warning", "Changed · not read by the AI yet")' in script  # and that it changed
    assert 'metaItem("calendar", `As of ${formatDate(pack.as_of)}`)' in script  # icons in front of the meta
    assert "rememberRun(pack.run_id, state.folder)" in script  # the navigation brings the owner back here


def test_fr22_the_email_app_is_a_wizard_of_four_steps_from_the_run_s_state(client):
    page = client.get("/").text
    script = page_script(page)

    assert '<nav class="steps" id="steps" aria-label="Steps of this week\'s email" hidden>' in page
    assert '"aria-current": step === state.step ? "step" : null, disabled: !reachable(step)' in script  # done ones open
    assert "return step <= stepOfRun() || (step === 3 && sent);" in script  # and the approvals, once something is sent
    steps = ('[1, "Files", "step-files"]', '[2, "Draft & checks", "step-draft"]', '[3, "Approvals", "step-approvals"]')
    assert all(step in script for step in (*steps, '[4, "Approve & export", "step-export"]'))
    assert "for (const [step, , id] of STEPS) $(id).hidden = step !== state.step;" in script  # only the current one
    assert "if (!pack || !pack.draft) return 1;" in script and "if (pack.approved_at) return 4;" in script
    assert "return amber.length ? 3 : 4;" in script  # waiting on owners is step 3; nothing blocking, step 4
    assert "if (step === 2) return needsApprovals() ? 3 : 4;" in script  # step 3 is skipped when nothing is amber
    assert '$("step-next").disabled = !next || next > now;' in script  # Next only as far as the run has come
    assert "const locked = reading || Boolean(state.pack && state.pack.approved_at);" in script  # an approved draft
    assert "if (!step || !reachable(step)) return;" in script and "writeHash({ step: String(step) });" in script
    assert page.index('id="step-export"') < page.index('id="approve"')  # approval belongs to the last step


def test_fr23_an_approved_email_is_seen_again_and_its_preview_never_navigates(client):
    page = client.get("/").text
    script = page_script(page)

    assert (
        "/api/runs/${encodeURIComponent(runId)}/export`" in script and "if (pack.approved_at) loadExport();" in script
    )
    assert "/api/runs/${encodeURIComponent(runId)}/preview`" in script  # step 4 shows the email before approval
    assert script.count("setPreview(data.preview_html)") == 2  # before approval and after: the inert copy
    assert '<iframe id="export-preview-frame" sandbox="" title=' in page  # no script, no navigation, no permission
    assert "srcdoc = data.export.html" not in script  # the preview is always the inert copy


def test_fr23_the_email_app_opens_on_one_email_a_week_with_its_earlier_versions(client):
    script = page_script(client.get("/").text)

    assert 'if (!runId) { if (params.get("new")) showStart(); else showList(); return; }' in script
    assert '"/api/emails"' in script and '["Week", "Audience", "Subject", "Status", ""]' in script
    assert "`Earlier versions (${email.earlier.length})`" in script and "item.words" in script  # what replaced it
    assert '${item.in_progress ? "" : "&earlier=1"}' in script and "state.reading = { why: item.words," in script
    assert "if (!item || item.in_progress ||" in script  # read-only, unless it is a newer version still in progress
    assert "item.words !== word ? el(" in script  # what the pill says is not said twice
    assert '$("new-run").addEventListener("click", askNewWeek);' in script  # "Start a new week" asks first...
    assert "data.this_week && data.this_week.approved" in script  # ...when the server says this week has one
    assert "This week already has an approved email (approved on" in script


def test_fr33_moving_on_from_the_draft_has_the_changed_sentences_read_first(client):
    script = page_script(client.get("/").text)

    assert '$("step-next").addEventListener("click", () => moveOn());' in script
    assert "onclick: () => (step > state.step ? moveOn(step) : goStep(step))" in script  # the bar forward, too
    assert "goStep(target || stepAfter(state.step));" in script
    assert "if (state.step === 2 && unread() && !(await readChanges())) return;" in script
    assert "/api/runs/${encodeURIComponent(state.pack.run_id)}/read`, state.texts" in script
    assert "const found = [...amberIds(data.checks)].some((id) => !before.has(id));" in script  # only a claim the read
    assert "return !found;" in script  # found keeps the owner on the draft
    assert "if (stepOfRun() <= 2) {" not in script  # keeps the owner on the draft: earlier ones do not stop the bar


def test_fr33_the_ai_check_says_where_it_stands_and_reads_on_asking_without_moving_on(client):
    page = client.get("/").text
    script = page_script(page)
    read = script.split("async function readChanges()")[1].split("\n}\n")[0]
    states = script.split("function drawCheckState()")[1].split("\n}\n")[0]

    assert '<ul class="check-state" id="check-state"' in page and "read-now" not in page  # always in view, on top
    assert '"Code checks"), " · Up to date: they run as you type."' in states  # code: every edit, at once
    assert (
        'words: "Reading…"' in states
        and 'words: `Couldn\'t run: ${state.aiError}`, action: button("Try again")' in states
    )
    assert '`${counted(changed, "changed sentence", "changed sentences")} not read yet`' in states
    assert 'action: button("Check my changes with AI")' in states and 'words: "Up to date"' in states
    assert 'const ai = frozen ? { tone: "neutral", icon: "neutral", words: "Read-only" }' in states  # nothing to read
    assert "onclick: readChanges" in states and "goStep" not in read and "showStep" not in read  # reads, stays
    assert "Code checks each edit as you type; the AI reads changed sentences when you continue." in script


def test_fr24_the_checks_panel_lists_each_sentence_before_approval_with_its_findings_and_one_action(client):
    page = client.get("/").text
    script = page_script(page)

    assert 'fill($("checks"), beforeApproval(checks),' in script and '"Before you can approve"' in script
    assert 'counted(rows.length, "sentence", "sentences")' in script and 'id="counts"' not in page  # no pills row
    assert "onclick: () => askOwner(row.check_ids[0]) }, `Ask ${row.owner} to approve`)" in script  # one Ask
    assert 'row.action === "show" && inDraft ?' in script and "askOwner(check.id)" not in script
    assert 'el("span", { class: `by by-${line.by.toLowerCase()}` }, line.by)' in script  # AI or Code, on each line
    assert 'folded("worth", "Worth a look", checks.worth_a_look || [], "warning")' in script  # folded below
    assert 'folded("passed", "Passed", checks.passed || [], "green")' in script
    assert 'step(line) && !shared.has(step(line)) ? el("p", { class: "next-step small" }, step(line)) : null' in script
    assert '[...shared].map((text) => el("p", { class: "next-step small" }, text))' in script  # a shared step once
    assert 'row.state !== "waiting" && line.next_step !== row.why ? line.next_step : ""' in script


def test_fr24_the_inbox_offers_no_decision_on_a_request_no_team_may_decide(client):
    script = page_script(client.get("/inbox").text)

    assert 'const pending = group.filter((request) => request.status === "pending" && !request.no_team);' in script
    common = (WEB / "common.js").read_text(encoding="utf-8")
    assert 'if (statuses.includes("pending")) return "no_team";' in common and "sentenceStanding(group)" in script
    assert 'chip("request", "closed", "No team can approve this")' in script
    assert 'else if (status === "no_team") card.append(el("p", { class: "decision small" }, NO_TEAM));' in script


def test_fr24_a_claim_no_team_can_approve_sends_the_owner_back_to_the_draft_to_rewrite_it(client):
    script = page_script(client.get("/").text)

    assert '!check.request || check.request.status !== "pending" || check.no_team)) return 2;' in script
    assert "sentenceStanding(group)" in script  # in the approvals step, "no_team" waits on no one (common.js)
    assert '"No team can approve this; rewrite it."' in script and '"sentences")} no team can approve.`' in script
    assert 'no_team: ["check", "amber"]' in script and 'row.action === "ask" && unlockedForAsking()' in script


def test_fr24_the_approvals_step_never_says_every_sentence_is_approved_while_the_draft_still_blocks(client):
    script = page_script(client.get("/").text)
    body = script[script.index("function drawApprovals(groups) {") :]
    body = body[: body.index("\n}\n")]

    assert "state.checks && state.checks.blocked ? state.checks.blocking_reasons : []" in body  # the server's words
    assert body.index('? callout("red"') < body.index('left.length ? callout("amber", "Still before approval:"')
    assert body.index('"Still before approval:", `${left.join("; ")}.`, back())') < body.index(
        '"Every sentence is approved."'
    )
    assert '!current.length && !left.length ? el("p"' in body  # "nothing was sent" only when nothing is left either


def test_fr24_the_approvals_step_of_an_approved_run_says_it_is_approved(client):
    script = page_script(client.get("/").text)
    body = script[script.index("function drawApprovals(groups) {") :]
    body = body[: body.index("\n}\n")]

    assert 'const APPROVED = "Approved. Start a new run to send a new version.";' in script
    assert '"Every sentence is approved.", state.pack && state.pack.approved_at ? APPROVED : "Next: approve' in body
    assert 'el("span", {}, APPROVED)' in script  # the same words as the final step's


def test_fr20_a_successful_ask_clears_a_refused_approval_s_reason(client):
    script = page_script(client.get("/").text)
    start = script.index("async function askOwner(checkId) {")
    body = script[start : script.index("\n}\n", start)]

    assert body.index("renderChecks(data.checks);") < body.index('fill($("refusal"));') < body.index("} catch")


def test_fr24_a_sentence_rewritten_since_it_was_sent_shows_as_replaced_and_counts_for_nothing(client):
    script = page_script(client.get("/").text)
    body = script[script.index("function drawApprovals(groups) {") :]
    body = body[: body.index("\n}\n")]

    assert "function replacedByRewrite(group) { return Boolean(state.texts) && !partWithText(group[0].sentence); }" in (
        script
    )  # no longer in the owner's draft
    assert "const current = groups.filter((group) => !replacedByRewrite(group));" in body
    assert "current.filter((group) => sentenceStanding(group) === status).length" in body  # waiting, no team, rejected
    assert (
        '!current.length && !left.length ? el("p"' in body and '"Every sentence is approved."' in body
    )  # what is left
    assert 'replaced ? chip("request", "closed", "Replaced by a rewrite")' in body  # a neutral pill
    assert 'const standing = replaced ? "replaced" : sentenceStanding(group);' in body  # no way back to the draft


def test_fr30_a_rejection_s_note_shows_in_the_draft_and_the_approvals_step_and_is_asked_in_the_inbox(client):
    script = page_script(client.get("/").text)
    inbox = page_script(client.get("/inbox").text)

    assert script.count('el("b", {}, "Their note: ")') == 2  # on the check, and on the sentence in step 3
    assert "partWithText(group[0].sentence)" in script and '"Show in the draft", icon("arrow")' in script
    assert 'maxlength: "200"' in inbox and "{ status, note }" in inbox  # one optional line, sent with the rejection


def test_fr30_the_inbox_has_refresh_and_reads_again_when_its_tab_comes_back(client):
    page = client.get("/inbox").text
    script = page_script(page)

    assert 'id="refresh"' in page and '$("refresh").addEventListener("click"' in script
    assert 'document.visibilityState === "visible" && state.loaded) load();' in script


def test_fr23_step_4_is_never_blank(client):
    script = page_script(client.get("/").text)

    assert 'finalFailed("The email could not be shown", error, loadPreview);' in script
    assert 'finalFailed("The approved email could not be shown", error, loadExport);' in script
    assert "errorState({ title, text: error.message," in script  # the reason and "Try again"


def test_fr22_step_1_keeps_one_list_of_files_and_a_changed_list_writes_a_new_run(client):
    page = client.get("/").text
    script = page_script(page)

    assert 'id="file-list"' in page and 'id="add-files"' in page and 'id="run-file-list"' in page
    assert 'form.append("leave_out", JSON.stringify([...set.left]));' in script  # the base's files left out
    assert 'for (const file of set.added) form.append("files", file);' in script  # added, not replacing the list
    assert (
        "Write the draft again with these files" in page and '$("rewrite").hidden = !changedSet(lists.run);' in script
    )


def test_nfr07_the_orange_buttons_are_a_normal_size_and_the_logo_a_little_larger(client):
    page = client.get("/").text
    css = (WEB / "common.css").read_text(encoding="utf-8")

    for button in ('class="button button-accent" id="generate"', 'class="button button-accent" id="approve"',
                   'class="button button-accent" id="new-run"'):  # fmt: skip
        assert button in page
    assert "button-wide" not in page and "button-primary" not in page
    assert ".shell-brand img { height: 26px;" in css


def test_fr27_the_pages_keep_today_s_links_working(client):
    assert '<h1 id="page-title">Weekly Insights</h1>' in client.get("/").text  # the inbox links to /#run=<id>
    assert "<h1>Approvals</h1>" in client.get("/inbox").text
    assert client.get("/my-work").status_code == client.get("/sources").status_code == 200


def test_nfr07_the_shared_files_stay_the_only_assets(client, tmp_path):
    copy = tmp_path / "fonts"
    shutil.copytree(FONTS, copy)
    (copy / "fonts.toml").write_text('[[font]]\nfamily = "X"\nfile = "../brand.toml"\n')

    assert brand_client(BRAND, copy).get("/brand/fonts/..%2Fbrand.toml").status_code == 404
    assert "@font-face" not in brand_client(BRAND, copy).get("/brand.css").text  # a path is never a font's file


# ---------------------------------------------------------------- in a browser, when there is one


def find_chrome() -> str | None:
    """Chrome or Chromium on this machine, or None."""
    for name in ("chrome", "google-chrome", "chromium", "chromium-browser"):
        if found := shutil.which(name):
            return found
    windows = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
    return str(windows) if windows.is_file() else None


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


NO_BROWSER = find_chrome() is None or importlib.util.find_spec("websockets") is None
OUTSIDE_TEAM = """
[[team]]
id = "outside"
name = "Outside team"
owner_names = ["Outside team"]
apps = ["my_work", "sources", "signals"]
"""
SLOW_MACHINE = 60  # seconds: how long a busy machine may take to start the server, the browser or a page


@pytest.fixture
def served_kit(tmp_path, monkeypatch):
    """The app on a local port, with one kit run done, for a real browser to open."""
    import uvicorn  # noqa: PLC0415 - only this fixture serves over a socket

    monkeypatch.chdir(REPO_ROOT)
    teams = tmp_path / "teams.toml"  # the teams of the configuration, and one that neither writes nor reads the email
    teams.write_text((REPO_ROOT / "config" / "teams.toml").read_text(encoding="utf-8") + OUTSIDE_TEAM, encoding="utf-8")
    settings = fast_settings(
        data_dir=tmp_path / "data", cache_dir=tmp_path / "cache", sample_folders=(KIT_DIR,), teams_config=teams
    )
    server = uvicorn.Server(uvicorn.Config(create_app(settings), host="127.0.0.1", port=free_port(), log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + SLOW_MACHINE
    while not server.started:
        assert time.monotonic() < deadline, "the server did not start"
        time.sleep(0.05)
    base = f"http://127.0.0.1:{server.config.port}"
    answer = httpx.post(f"{base}/api/runs", data={"folder": "sample:kit", "cta_url": LINK}, timeout=3 * SLOW_MACHINE)
    run_id = answer.json()
    yield base, run_id["pack"]["run_id"]
    server.should_exit = True
    thread.join(10)


@pytest.mark.skipif(NO_BROWSER, reason="needs Chrome and the websockets package")
def test_nfr07_in_chrome_no_page_scrolls_sideways_at_768_px_or_shows_a_requirement_id(served_kit, tmp_path):
    """A smoke test in a real browser: each page, rendered with its data at tablet width, fits its width and shows
    no requirement id, no id code gives a claim ("PP1", "KM2"), no "null" and no "undefined", also once every row and
    fold is opened; the review screen draws its draft, read-only for the team that approves its claims and not at all
    for a team that neither writes nor reads it. Each page is opened from a blank one, so that a page that only
    changes its address's hash is still loaded afresh, and read once it has settled (`rendered`), never after a fixed
    delay, so a busy machine only makes it slower."""
    from websockets.sync import client as sync_client  # noqa: PLC0415 - only this test talks to a browser

    chrome = find_chrome()
    base, run_id = served_kit
    port = free_port()
    browser = subprocess.Popen(  # noqa: S603 - a fixed browser on this machine, with fixed arguments
        [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--disable-background-networking",
            "--disable-component-update",
            "--disable-sync",
            f"--remote-debugging-port={port}",
            f"--user-data-dir={tmp_path / 'chrome'}",
            "about:blank",
        ],  # fmt: skip
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        socket_url = devtools_page(port)
        with sync_client.connect(socket_url, max_size=2**24, open_timeout=SLOW_MACHINE) as devtools:
            call = devtools_caller(devtools)
            call("Page.enable")
            call("Page.addScriptToEvaluateOnNewDocument", source=COUNT_REQUESTS)  # before each page's own scripts
            call("Emulation.setDeviceMetricsOverride", width=768, height=1000, deviceScaleFactor=1, mobile=False)
            not_its_own = {
                ("/", "product_marketing"),
                (f"/#run={run_id}&folder=sample:kit", "product_marketing"),
                ("/inbox", "demand_generation"),
            }
            for path in ["/", f"/#run={run_id}&folder=sample:kit", "/inbox", "/my-work", "/sources", "/signals"]:
                for team in ("demand_generation", "product_marketing"):
                    joiner = "&" if "#" in path else "#"
                    call("Page.navigate", url="about:blank")
                    call("Page.navigate", url=f"{base}{path}{joiner}team={team}")
                    width, inner, text = rendered(call)
                    assert width <= inner, (path, team, width)
                    short = evaluate(call, TEAM_SHORT)
                    assert short == {"demand_generation": ["DG", True], "product_marketing": ["PM", True]}[team], short
                    if "run=" in path and team == "demand_generation":  # the draft and its checks, at step 2
                        assert "Sentence 1" in text and "Checks" in text and "Draft & checks" in text
                        assert evaluate(call, CURRENT_STEP) == "2"
                    if (path, team) in not_its_own:  # an app the team does not use: its My work opens (FR-27)
                        assert evaluate(call, "location.pathname") == "/my-work" and "Sentence 1" not in text
                        assert "is not one of" in text and "My work opened" in text
                    opened = evaluate(call, OPEN_ALL)
                    elsewhere = {"product_marketing": "/", "demand_generation": "/inbox"}[
                        team
                    ]  # an app it does not use
                    assert elsewhere not in evaluate(call, LINKED_PAGES), (path, team)  # no link leads into it (D-48)
                    twice = evaluate(call, SHARED_IDS)
                    assert twice == [], (path, team, twice)
                    for shown in (text, opened):
                        assert not REQUIREMENT_ID.search(shown) and not CLAIM_ID.search(shown), (path, team)
                        assert not {"null", "undefined", "NaN"} & set(re.findall(r"\w+", shown)), (path, team)
            call("Page.navigate", url="about:blank")  # "Viewing as", by keyboard
            call("Page.navigate", url=f"{base}/my-work#team=demand_generation")
            rendered(call)
            teams = len(httpx.get(f"{base}/api/teams", timeout=SLOW_MACHINE).json()["teams"])
            assert evaluate(call, MENU_OPENED) == {"expanded": "true", "options": teams, "focused": "demand_generation"}
            assert evaluate(call, MENU_CLOSED_BY_ESCAPE) == {"hidden": True, "focused": "view-as"}
            assert evaluate(call, MENU_PICKS_THE_NEXT_TEAM) == "product_marketing"
            _, _, text = rendered(call)  # the page reads its data again, for the team chosen
            assert evaluate(call, TEAM_SHORT) == ["PM", True] and "team=product_marketing" in evaluate(
                call, "location.hash"
            )
            call("Page.navigate", url="about:blank")  # a team that neither writes nor reads the email
            call("Page.navigate", url=f"{base}/#run={run_id}&folder=sample:kit&team=outside")
            _, _, text = rendered(call)
            assert evaluate(call, "location.pathname") == "/my-work" and "Sentence 1" not in text
            assert "Weekly Insights is not one of Outside team's apps, so its My work opened." in text
            call("Page.navigate", url="about:blank")  # another team, picked on a shared page: its My work opens
            call("Page.navigate", url=f"{base}/sources#team=demand_generation")
            rendered(call)
            assert evaluate(call, MENU_PICKS_THE_NEXT_TEAM) == "product_marketing"
            until(call, "location.pathname === '/my-work'")
            rendered(call)
            assert evaluate(call, "new URLSearchParams(location.hash.slice(1)).get('team')") == "product_marketing"
            side_by_side = (
                "(() => { const draft = document.getElementById('draft-panel').getBoundingClientRect();"
                " const side = document.querySelector('.side').getBoundingClientRect();"
                " const tabs = document.querySelector('.review-card .tabs');"
                " return [side.left >= draft.right, document.documentElement.scrollWidth <= innerWidth,"
                " tabs.scrollWidth <= tabs.clientWidth && tabs.scrollHeight <= tabs.clientHeight]; })()"
            )
            # with the sidebar open: the draft and its checks side by side, and the draft's tabs on one line, with no
            # scrollbar either way
            for width in (1280, 1440):
                call("Emulation.setDeviceMetricsOverride", width=width, height=1000, deviceScaleFactor=1, mobile=False)
                call("Page.navigate", url="about:blank")
                call("Page.navigate", url=f"{base}/#run={run_id}&folder=sample:kit&team=demand_generation")
                rendered(call)
                result = evaluate(call, side_by_side)
                assert result == [True, True, True], width
            walk_the_steps(call, base, run_id)
    finally:
        browser.terminate()
        try:
            browser.wait(SLOW_MACHINE)
        except subprocess.TimeoutExpired:  # a browser that does not close in time is stopped
            browser.kill()
            browser.wait()


CURRENT_STEP = "document.querySelector('[aria-current=step] .step-mark').textContent || 'done'"
STEP_NUMBER = "document.querySelector('[aria-current=step]').closest('li').querySelector('.step-mark').textContent"
SHOWN_STEPS = "[...document.querySelectorAll('section.step')].filter((step) => !step.hidden).map((step) => step.id)"


def walk_the_steps(call: Any, base: str, run_id: str) -> None:
    """The run's claims sent and approved through the API, as the owner and PMM do: the email app follows, step by
    step, to its approval, its export with an inert preview, and the list that opens it again."""
    open_page = lambda address: (call("Page.navigate", url="about:blank"), call("Page.navigate", url=address))  # noqa: E731
    review = f"{base}/#run={run_id}&folder=sample:kit&team=demand_generation"
    draft = httpx.get(f"{base}/api/runs/{run_id}", timeout=SLOW_MACHINE).json()["pack"]["draft"]
    body = [part["text"] for part in draft["body"]]
    sent = {
        "angle_id": draft["angle_id"], "draft_key": draft["key"], "subject": draft["subject"]["text"],
        "preview": draft["preview"]["text"], "greeting": draft["greeting"], "body": body,
        "cta": draft["cta"]["text"], "sign_off": draft["sign_off"],
    }  # fmt: skip
    open_page(review)  # the draft: an edit the AI has not read is read on asking, and the page stays on the draft
    rendered(call)
    first = "document.getElementById('text-body-0')"
    typed = "(() => {{ const t = {first}; t.value = {value}; t.dispatchEvent(new Event('input')); }})()"
    evaluate(call, typed.format(first=first, value=f"{first}.value + ' Edited.'"))
    until(call, "document.getElementById('ai-check').textContent.includes('1 changed sentence not read yet')")
    assert "Changed · not read by the AI yet" in evaluate(call, "document.getElementById('draft').innerText")
    evaluate(call, "document.getElementById('ai-check-button').click()")  # "Check my changes with AI"
    until(call, "document.getElementById('ai-check').textContent.includes(\"Couldn't run\")")
    assert evaluate(call, SHOWN_STEPS) == ["step-draft"]  # offline the model cannot read it: it says so, and stays
    evaluate(call, typed.format(first=first, value=json.dumps(body[0])))  # the sentence as written: nothing unread
    until(call, "document.getElementById('ai-check').textContent.includes('Up to date')")
    rendered(call)
    checks = httpx.get(f"{base}/api/runs/{run_id}", timeout=SLOW_MACHINE).json()["checks"]["checks"]
    for check in checks:
        if check["status"] == "amber" and check.get("can_ask"):
            httpx.post(
                f"{base}/api/runs/{run_id}/ask", json={"check_id": check["id"], "texts": sent}, timeout=SLOW_MACHINE
            )
    open_page(review)
    rendered(call)
    assert evaluate(call, SHOWN_STEPS) == ["step-approvals"], "sentences waiting open the approvals step"
    for request in httpx.get(f"{base}/api/approvals", timeout=SLOW_MACHINE).json()["requests"]:
        httpx.post(f"{base}/api/approvals/{request['id']}/decision", json={"status": "approved"}, timeout=SLOW_MACHINE)
    open_page(review)
    _, _, text = rendered(call)
    assert evaluate(call, SHOWN_STEPS) == ["step-export"] and "Nothing blocks approval." in text
    evaluate(call, "document.getElementById('approve').click()")
    _, _, text = rendered(call)
    assert "Approved · ready for HubSpot" in text and "Before you send" in text
    assert evaluate(call, SHOWN_STEPS) == ["step-export"]  # nothing of the earlier steps below it
    frame = "document.getElementById('export-preview-frame')"
    assert evaluate(call, f"[{frame}.getAttribute('sandbox'), {frame}.srcdoc.includes('href=')]") == ["", False]
    open_page(f"{base}/#team=demand_generation")
    _, _, text = rendered(call)
    assert "1 week · 1 email · 1 approved" in text and evaluate(call, SHOWN_STEPS) == []  # the Emails list
    evaluate(call, "document.querySelector('#emails a.action').click()")
    _, _, text = rendered(call)
    assert evaluate(call, SHOWN_STEPS) == ["step-export"] and "Approved · ready for HubSpot" in text
    evaluate(call, "document.querySelectorAll('.step-button')[1].click()")  # its draft, opened again from the bar
    rendered(call)
    locked = "[...document.querySelectorAll('#draft textarea')].every((input) => input.readOnly)"
    assert evaluate(call, SHOWN_STEPS) == ["step-draft"] and evaluate(call, locked)  # an approved draft is not edited


# The pages the page's links lead to, every row and fold open.
LINKED_PAGES = "[...document.querySelectorAll('a[href]')].map((link) => new URL(link.href, location.href).pathname)"

# The ids two elements of the page share, once its scripts have drawn it.
SHARED_IDS = (
    "(() => { const ids = [...document.querySelectorAll('[id]')].map((node) => node.id);"
    " return [...new Set(ids.filter((id, at) => ids.indexOf(id) !== at))]; })()"
)


# "Viewing as" by keyboard: open the list with the arrow down, close it with Escape, then choose the next team.
def key(name: str) -> str:
    return f"document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {{ key: '{name}', bubbles: true }}));"


MENU_OPENED = (
    "(() => { const button = document.getElementById('view-as'); button.focus();"
    f" {key('ArrowDown')} const menu = document.getElementById('team-menu');"
    " return { expanded: button.getAttribute('aria-expanded'), options: menu.querySelectorAll('[role=option]').length,"
    " focused: document.activeElement.dataset.team }; })()"
)
MENU_CLOSED_BY_ESCAPE = (
    f"(() => {{ {key('Escape')} return {{ hidden: document.getElementById('team-menu').hidden,"
    " focused: document.activeElement.id }; })()"
)
MENU_PICKS_THE_NEXT_TEAM = (
    f"(() => {{ document.getElementById('view-as').click(); {key('ArrowDown')}"
    f" const team = document.activeElement.dataset.team; {key('Enter')} return team; }})()"
)

# The team's initials under the folded sidebar's switcher, and whether they show.
TEAM_SHORT = (
    "(() => { const short = document.getElementById('team-short');"
    " return [short.textContent, short.getClientRects().length > 0]; })()"
)

# Opens every row that opens and every fold of the page, then gives the text it shows.
OPEN_ALL = (
    "(() => { document.querySelectorAll('.opener[aria-expanded=\"false\"]').forEach((b) => b.click());"
    " document.querySelectorAll('details').forEach((d) => { d.open = true; });"
    " return document.body.innerText; })()"
)


# Counts the page's requests still on their way. It runs before the page's own scripts, so it sees every request.
COUNT_REQUESTS = (
    "(() => { const original = window.fetch; window.__pending = 0;"
    " window.fetch = (...args) => { window.__pending += 1;"
    " return original(...args).finally(() => { window.__pending -= 1; }); }; })();"
)

# Where the page stands: whether it has settled (its own document loaded with its fonts, no request on its way, the
# teams read, nothing loading on screen, and its content shown: a page a team does not use hides it as it leaves for
# the team's My work), and what it shows.
SETTLED = (
    "(() => { const content = document.getElementById('page-content');"
    " const teams = document.getElementById('view-as');"
    " const loading = document.querySelector('.skeleton')"
    " || [...document.querySelectorAll('.spinner')].some((spinner) => spinner.getClientRects().length > 0);"
    " const settled = location.href !== 'about:blank' && document.readyState === 'complete'"
    " && document.fonts.status === 'loaded' && window.__pending === 0 && Boolean(teams) && !teams.disabled"
    " && !loading && !(content && content.hidden);"
    " return { settled, pending: window.__pending, width: document.documentElement.scrollWidth, inner: innerWidth,"
    " text: document.body ? document.body.innerText : '' }; })()"
)


def devtools_page(port: int) -> str:
    """The DevTools address of the browser's first page, once it is listening."""
    deadline = time.monotonic() + SLOW_MACHINE
    while time.monotonic() < deadline:
        try:
            targets = httpx.get(f"http://127.0.0.1:{port}/json", timeout=2).json()
            return next(target["webSocketDebuggerUrl"] for target in targets if target["type"] == "page")
        except (httpx.HTTPError, StopIteration, ValueError):
            time.sleep(0.2)
    raise AssertionError("Chrome did not open its DevTools port")


def devtools_caller(devtools: Any) -> Any:
    """A function that sends one DevTools command and returns its result, skipping the events in between."""
    counter = iter(range(1, 10**6))

    def call(method: str, **params: Any) -> dict[str, Any]:
        number = next(counter)
        devtools.send(json.dumps({"id": number, "method": method, "params": params}))
        while True:
            message = json.loads(devtools.recv(timeout=SLOW_MACHINE))
            if message.get("id") == number:
                return message.get("result", {})

    return call


def evaluate(call: Any, expression: str) -> Any:
    """What an expression gives in the page; one that throws fails the test with the page's own error."""
    answer = call("Runtime.evaluate", expression=expression, returnByValue=True)
    if "exceptionDetails" in answer:
        raise AssertionError(
            answer["exceptionDetails"].get("exception", {}).get("description", answer["exceptionDetails"])
        )
    return answer["result"].get("value")


def until(call: Any, expression: str) -> None:
    """Wait until an expression is true in the page; a page still loading counts as not yet."""
    deadline = time.monotonic() + SLOW_MACHINE
    while True:
        try:
            if evaluate(call, expression):
                return
        except (AssertionError, KeyError):  # the page is between two documents
            pass
        assert time.monotonic() < deadline, f"never true in the page: {expression}"
        time.sleep(0.1)


def rendered(call: Any) -> tuple[int, int, str]:
    """The page's width, the window's and the text it shows, once it has settled (`SETTLED`) and reads the same on
    three looks in a row, a fifth of a second apart, so that a request answered just before a look, or a part fitted
    on the next frame, has been drawn. A page that does not settle in time fails with where it stood."""
    deadline = time.monotonic() + SLOW_MACHINE
    seen, same, state = None, 0, {}
    while time.monotonic() < deadline:
        time.sleep(0.2)
        state = call("Runtime.evaluate", expression=SETTLED, returnByValue=True).get("result", {}).get("value") or {}
        now = (state["width"], state["inner"], state["text"]) if state.get("settled") else None
        same = same + 1 if now is not None and now == seen else 0
        seen = now
        if same >= 2:
            return now
    shown = {key: value for key, value in state.items() if key != "text"} | {"text": state.get("text", "")[:300]}
    raise AssertionError(f"the page did not settle in {SLOW_MACHINE} s: {shown}")
