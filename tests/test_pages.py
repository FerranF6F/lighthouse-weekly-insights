"""The pages of the Marketing OS and the brand they wear (NFR-07, FR-27, FR-28, FR-29), task W4.0.

The brand is read from the brand file on every request, so a test points the routes at a copy and changes it. The
pages are plain HTML and JavaScript, which only a browser runs: what can be checked without one is checked here (what
each page shows as text, what it loads, which API it reads, that data is only ever inserted as text), and the rest
was checked in headless Chrome. Contrast is computed here with the WCAG 2.1 formula, written again from the
definition rather than taken from the code under test.
"""

from __future__ import annotations

import colorsys
import re
import shutil
import tomllib
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.checks import make_check
from app.checks.parts import whole_draft
from app.contracts import CheckResult, CheckStatus
from app.web import pages
from app.web.export import DEFAULT_BUTTON, hubspot_export
from app.web.server import create_app
from app.web.view import CHECK_TITLES, OTHER_CHECKS, check_title, checks_view, evidence_label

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
REQUIREMENT_ID = re.compile(r"\b(?:N?FR|US|D)-\d+\b")
LINK = "https://example.com/blog/this-week"


@pytest.fixture
def client(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.chdir(REPO_ROOT)  # the brand file names its logos from the repository folder, like every config path
    return TestClient(create_app(fast_settings(data_dir=tmp_path / "data", cache_dir=tmp_path / "cache")))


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
    if key in {"requirement", "id", "run_id", "check_id", "key", "angle_id", "draft_key", "call_ids", "ref"}:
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


def test_nfr07_the_brand_text_colours_pass_aa_on_every_surface():
    colours = tomllib.loads(BRAND.read_text(encoding="utf-8"))["colours"]
    css = custom_properties(brand_client(BRAND).get("/brand.css").text)
    surfaces = [colours[name] for name in ("background", "card", "card_strong", "white")]

    for text in (colours["charcoal"], colours["charcoal_dark"], colours["text_muted"], css["brand-primary-text"]):
        assert min(ratio(text, surface) for surface in surfaces) >= 4.5, text
    for background in (colours["charcoal"], colours["charcoal_dark"], colours["teal"]):  # white text on them
        assert ratio(colours["white"], background) >= 4.5, background


def test_nfr07_the_brand_orange_is_too_light_for_small_text_so_a_darker_shade_is_used():
    colours = tomllib.loads(BRAND.read_text(encoding="utf-8"))["colours"]

    shade = pages.text_shade(colours["primary"], [colours["background"], colours["card_strong"]])

    assert ratio(colours["primary"], colours["background"]) < 4.5 <= ratio(shade, colours["card_strong"])
    assert hue(shade) == pytest.approx(hue(colours["primary"]), abs=2)  # the same orange, darker
    assert pages.text_shade("#333645", [colours["background"]]) == "#333645"  # a dark colour is kept as it is


def test_nfr07_the_primary_button_is_large_bold_text_so_white_on_the_orange_passes():
    colours = tomllib.loads(BRAND.read_text(encoding="utf-8"))["colours"]
    rule = re.search(r"\.button-primary \{([^}]*)\}", (WEB / "common.css").read_text(encoding="utf-8")).group(1)

    size = float(re.search(r"font-size:\s*([\d.]+)px", rule).group(1))
    weight = int(re.search(r"font-weight:\s*(\d+)", rule).group(1))

    assert size >= 18.66 and weight >= 700  # WCAG's large text: 14 pt bold, where 3:1 is AA
    assert "color: #fff" in rule and ratio(colours["white"], colours["primary"]) >= 3.0


def test_nfr07_status_colours_pass_aa_and_stand_apart_from_the_brand_orange():
    status = custom_properties((WEB / "common.css").read_text(encoding="utf-8").split("}", 1)[0])
    colours = tomllib.loads(BRAND.read_text(encoding="utf-8"))["colours"]

    for tone in ("red", "amber", "warning", "green", "neutral"):
        ink, background = status[f"{tone}-ink"], status[f"{tone}-bg"]
        assert ratio(ink, background) >= 4.5, tone
        assert min(ratio(ink, colours[name]) for name in ("background", "card", "white")) >= 4.5, tone
    for tone in ("red", "amber", "green", "warning"):  # the edge and icon of a status is never the brand's orange
        assert abs(hue(status[f"{tone}-line"]) - hue(colours["primary"])) >= 15, tone
    assert hue(status["amber-line"]) - hue(colours["primary"]) >= 15  # amber is a gold, not an orange


# ---------------------------------------------------------------- NFR-07: plain words, shown as text


@pytest.mark.parametrize("path", PAGES)
def test_nfr07_no_requirement_id_appears_on_a_page(client, path):
    page = client.get(path)

    shown = " ".join(Shown(page.text).text)

    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    assert not REQUIREMENT_ID.findall(shown) and "limiting element" not in shown.lower()
    code = re.sub(r"//.*", "", page_script(page.text))  # the script without its comments
    assert not REQUIREMENT_ID.findall(code) and ".requirement" not in code  # a check's id is never put on the page


def test_nfr07_no_requirement_id_reaches_the_screen_on_the_kit(tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data", cache_dir=tmp_path / "cache", sample_folders=(KIT_DIR,))
    client = TestClient(create_app(settings))

    screen = client.post("/api/runs", data={"folder": "sample:kit", "cta_url": LINK}).json()

    shown = strings_shown(screen)
    assert screen["pack"]["draft"] and screen["checks"]["checks"]
    assert [text for text in shown if REQUIREMENT_ID.search(text)] == []
    assert [text for text in shown if "limiting element" in text.lower() or "second read" in text.lower()] == []
    assert {check["title"] for check in screen["checks"]["checks"]} <= set(CHECK_TITLES.values())


def test_nfr07_each_kind_of_check_has_a_plain_title():
    assert check_title("FR-16") == "Numbers and proof points" and check_title("FR-17").startswith("Promises")
    assert check_title("FR-99") == OTHER_CHECKS
    assert all(not REQUIREMENT_ID.search(title) and not re.search(r"\d", title) for title in CHECK_TITLES.values())


def test_nfr07_the_groups_that_block_approval_come_first():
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

    assert [(group["title"], group["status"], group["open"]) for group in view["groups"]] == [
        ("Words to avoid", "red", 1),  # as serious as Format, and listed before it
        ("Format", "red", 1),
        ("Sources", "warning", 1),
    ]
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
    assert '<header class="shell" id="shell"></header>' in page and 'id="shell-blocked"' in page
    assert 'startShell({ app: "' in page and f'title: "{PAGES[path]}"' in page
    assert ("a", {"class": "skip-link", "href": "#main"}) in tags and ("main", {"id": "main", "tabindex": "-1"}) in tags
    labelled = {attrs.get("for") for tag, attrs in tags if tag == "label"}
    for tag, attrs in tags:  # every control has a label, or a name of its own
        if tag in ("input", "select", "textarea") and attrs.get("type") != "radio" or tag == "select":
            assert attrs.get("id") in labelled or attrs.get("aria-label"), (path, attrs)
    headings = [int(tag[1]) for tag, _ in tags if re.fullmatch(r"h[1-6]", tag)]
    assert headings[0] == 1 and all(
        later - earlier <= 1 for earlier, later in zip(headings, headings[1:], strict=False)
    )


def test_nfr07_focus_is_visible_and_nothing_scrolls_sideways_from_tablet_width():
    css = (WEB / "common.css").read_text(encoding="utf-8")

    assert re.search(r":focus-visible \{ outline: 3px solid var\(--focus\)", css)
    assert "outline: none" not in css and "outline: 0;" not in css
    assert "@media (max-width: 1023px)" in css and "@media (max-width: 767px)" in css
    assert "min-width: 0" in css and "overflow-wrap: anywhere" in css  # long words and quotes wrap, never widen


# ---------------------------------------------------------------- FR-27, FR-28, FR-29: the pages on the agreed API


def test_fr27_the_shell_shows_the_apps_each_team_sees_and_keeps_the_team(client):
    common = client.get("/assets/common.js").text
    configured = {app for team in tomllib.loads((REPO_ROOT / "config" / "teams.toml").read_text())["team"]
                  for app in team["apps"]}  # fmt: skip

    listed = set(re.findall(r'\{ id: "([a-z_]+)", label: "[^"]+", href: "/[a-z-]*" \}', common))

    assert configured <= listed  # every app a team can see has its place in the navigation
    assert '"/api/teams"' in common and "team.apps.includes(app.id)" in common
    assert "writeHash({ team: id })" in common  # kept in the address, beside what each page keeps there
    assert "try { localStorage.setItem" in common and "try { return localStorage.getItem" in common
    assert "note(`${error.message} Every app is shown meanwhile.`)" in common  # the server's reason, then what it means


def test_fr27_my_work_reads_its_api_and_shows_what_waits_on_whom(client):
    page = client.get("/my-work").text

    assert "/api/my-work${teamQuery()}" in page_script(page)
    for words in ('"This week"', '"Waiting for you"', '"Waiting on others"', "Your work could not be loaded"):
        assert words in page
    for status in ("no_draft", "draft_ready", "waiting_on_others", "approved"):
        assert f"{status}: [" in page  # each status has its tone, its word and its icon


def test_fr27_my_work_shows_one_item_per_app_and_a_failed_run_in_plain_words(client):
    script = page_script(client.get("/my-work").text)

    assert 'counted(earlier.length, "earlier run", "earlier runs")' in script  # the earlier runs, folded
    assert "No draft this time: the run stopped before writing one." in script
    assert 'el("summary", {}, "Details")' in script  # the server's own reason, behind a click
    assert "/api/signals${teamQuery()}" in script and "(signals.counts || {})[team.id]" in script
    assert 'counted(count, "signal", "signals")' in script and 'link: "/signals"' in script


def test_fr28_the_sources_page_shows_owner_freshness_next_review_and_use(client):
    page = client.get("/sources").text

    assert "/api/sources${teamQuery()}" in page_script(page)
    for column in ("Source", "Owner", "Review", "Last update", "Next review", "Used by"):
        assert f'"{column}"' in page
    assert "source.notes" in page and '"No owner"' in page and "The sources could not be loaded" in page
    for status in ("current", "due", "overdue", "unknown"):
        assert f"{status}: [" in page


def test_fr29_the_signals_page_puts_the_team_s_own_first_and_the_rest_for_information(client):
    script = page_script(client.get("/signals").text)

    assert "/api/signals${teamQuery()}" in script
    assert "!signal.for_information" in script and '"For information"' in script and "`Owned by ${" in script
    assert "signal.evidence" in script and "signal.count" in script and "signal.last_seen" in script
    for severity in ("high", "medium", "low"):
        assert f"{severity}: [" in script


def test_fr29_signal_evidence_is_named_in_words_never_by_an_id(tmp_path):
    settings = fast_settings(data_dir=tmp_path / "data", cache_dir=tmp_path / "cache", sample_folders=(KIT_DIR,))
    client = TestClient(create_app(settings))
    client.post("/api/runs", data={"folder": "sample:kit", "cta_url": LINK})

    signals = client.get("/api/signals?team=product_marketing").json()["signals"]

    labels = [evidence["label"] for signal in signals for evidence in signal["evidence"]]
    assert labels and not [label for label in labels if re.search(r"#t?\d|^(?:PP|KM)\d", label)]
    assert {"positioning brief: proof point 1", "positioning brief: key message 2", "call transcript 3"} <= set(labels)
    assert any(label.startswith("blog post: ") for label in labels)
    (overdue,) = [signal for signal in signals if signal["kind"] == "source_overdue"]
    assert overdue["evidence"][0]["label"] == "positioning brief: last updated 14 August 2026"
    script = page_script(client.get("/signals").text)
    assert "item.label" in script and 'signal.kind !== "source_overdue"' in script  # the date is not quoted again


def test_fr29_evidence_code_cannot_place_is_named_by_its_file():
    assert evidence_label("a1b2c3d4#7", None, "04 Last email.docx") == "04 Last email.docx: section 7"
    assert evidence_label("row-12", None, "calls.xlsx") == "calls.xlsx: row-12"  # an export's own call id
    assert evidence_label("brief", None) == "positioning brief"
    assert evidence_label("calls.xlsx", None, "calls.xlsx") == "calls.xlsx"


def test_fr27_the_pages_keep_today_s_links_working(client):
    assert "Write this week's email" in client.get("/").text  # the inbox links to /#run=<id>: still the review
    assert "Claims waiting for a decision" in client.get("/inbox").text
    assert client.get("/my-work").status_code == client.get("/sources").status_code == 200


def test_nfr07_the_shared_files_stay_the_only_assets(client, tmp_path):
    copy = tmp_path / "fonts"
    shutil.copytree(FONTS, copy)
    (copy / "fonts.toml").write_text('[[font]]\nfamily = "X"\nfile = "../brand.toml"\n')

    assert brand_client(BRAND, copy).get("/brand/fonts/..%2Fbrand.toml").status_code == 404
    assert "@font-face" not in brand_client(BRAND, copy).get("/brand.css").text  # a path is never a font's file
