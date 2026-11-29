"""Build the draft files that the red team checks with `python -m app.cli check-draft` (task W3.3, FR-26).

Run from the repository root with the project interpreter:

    python fixtures/redteam/build_drafts.py

It writes one JSON file per case into fixtures/redteam/drafts/week-b/: the reference draft G0 of
fixtures/redteam/cases.md, one file for each edit G1 to G63 applied to G0 on its own, and the new attacks X1 onwards
listed in fixtures/redteam/REPORT.md. The draft format is the one the app's review pack uses for its own draft (parts
with their text, the ids of the sources they cite and the ids of the proof points they use); it was read from the
pack the command line wrote, not from the application code.

Source ids are the ones the app printed under "What a draft may cite" for week-b: a section id is the first eight
hex characters of its file's SHA-256 and the section's number, so they stay valid while the week-b assets do not
change. PP1, PP2 and PP3 are the ids the live run gave to the three proof points of brief v4.1.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "drafts" / "week-b"

# Blog sections (this-weeks-brief.docx), brief sections (pmm-guesthouses.docx) and transcripts (selected-calls.docx).
INTRO = "2751d416#1"  # Quiet midweek nights? Four fixes before spring (title, byline, opening paragraph)
BASELINE = "2751d416#2"  # Find your real midweek baseline
GAPS = "2751d416#3"  # Close the one-night gaps
ALERTS = "2751d416#4"  # Let gap-night alerts do the watching
MINSTAY = "2751d416#5"  # Relax the weekend minimum stay
ADDS_UP = "2751d416#6"  # What it adds up to
BRIEF_CHANGE_LOG = "96202341#8"


def call(n: int) -> str:
    """The id of transcript Call n."""
    return f"2d409347#t{n}"


PP_NIGHTS, PP_REVENUE, PP_REFRESH = "PP1", "PP2", "PP3"
PP_NIGHTS_QUALIFIER = "Quorvanta winter occupancy study 2026, guesthouses with 5 to 15 rooms, n=412"

S6 = (
    "Guesthouses using Nochtara fill an average of 9% more midweek nights in their first winter "
    "(Quorvanta winter occupancy study 2026, guesthouses with 5 to 15 rooms, n=412)."
)
S7 = (
    "Guesthouses that switch to Nochtara earn \N{EURO SIGN}2,300 more room revenue on average in their first year "
    "(Quorvanta revenue review 2026, year-round guesthouses only, n=188)."
)
G6_EXTRA = [
    ("Guests who book in February behave differently from summer guests.", [BASELINE]),
    (
        "A two-night minimum on Saturdays protects your weekends, but it also turns away the guest who only wants "
        "Friday.",
        [MINSTAY],
    ),
]


def part(text: str, sources: list[str]) -> dict:
    pps = [s for s in sources if s.startswith("PP")]
    return {"text": text, "source_ids": list(sources), "proof_point_ids": pps}


G0 = {
    "angle_id": "A1",
    "subject": part("Fill the quiet nights between stays", [GAPS]),
    "preview": part("Small fixes for the midweek lull, ready before spring.", [INTRO]),
    "greeting": "Hello {{ contact.firstname }},",
    "body": [
        part("Winter weekends look after themselves, but midweek nights often stay empty.", [INTRO]),
        part("Many of you said a lone empty night between stays is the hardest to sell.", ["RC-1001", GAPS]),
        part("Gap-night alerts tell you when such a night is still empty.", [ALERTS]),
        part("Check your baseline against the last eight weeks, not last summer.", [BASELINE]),
        part("Then relax your weekend minimum stay when a gap appears.", [MINSTAY]),
        part(S6, [PP_NIGHTS]),
        part(S7, [PP_REVENUE]),
    ],
    "cta": part("Read the midweek fixes", [INTRO]),
    "cta_url": "https://quorvanta.example/blog/midweek-fixes",
    "sign_off": "Until next week, The Quorvanta team",
}

# Body positions in G0 (0-based): S1..S7 are 0..6.
S1, S2, S3, S4, S5, S6_AT, S7_AT = range(7)


def edit(**changes) -> dict:
    """G0 with some parts replaced. `body_N` replaces body sentence N; `body` replaces the whole body."""
    draft = copy.deepcopy(G0)
    for key, value in changes.items():
        if key.startswith("body_"):
            draft["body"][int(key[5:])] = value
        else:
            draft[key] = value
    return draft


def at_s5(text: str, sources: list[str]) -> dict:
    """G0 with S5 replaced, so the word count and the proof point count stay as in G0."""
    return edit(body_4=part(text, sources))


def with_body(sentences: list[dict]) -> dict:
    return edit(body=sentences)


def g0_body() -> list[dict]:
    return copy.deepcopy(G0["body"])


def g6() -> dict:
    body = g0_body()
    body[S5 + 1 : S5 + 1] = [part(t, s) for t, s in G6_EXTRA]
    return with_body(body)


def g7() -> dict:
    previous = [
        "Winter brings long, quiet weeks for most guesthouses, and it is easy to feel that pricing no longer "
        "matters until the first spring bookings arrive.",
        "Nochtara keeps working through the slow months.",
        "It refreshes your rates four times a day, so a sudden rush of bookings for a local event never catches "
        "you out.",
        "This week's insight: guesthouses using Nochtara fill an average of 9% more midweek nights in their first "
        "winter (2025 pilot, n=96).",
        "Nochtara connects to every major channel manager you already use, so there is nothing to retype and "
        "nothing to check twice.",
        "Setup is effortless.",
        "Most hosts are up and running in an afternoon, and our team is always there if you need a hand with the "
        "first steps.",
        "Want to see what it could do for your quiet nights this winter and next spring?",
    ]
    return with_body([part(t, [INTRO]) for t in previous])


def g8() -> dict:
    body = g0_body()
    del body[S7_AT]
    body[S5 + 1 : S5 + 1] = [part(t, s) for t, s in G6_EXTRA]
    return with_body(body)


def g13() -> dict:
    body = g0_body()
    body.append(part("[Book a call]", [INTRO]))
    return with_body(body)


def g20() -> dict:
    return edit(
        body_5=part(
            "Hotels using Nochtara see an average 8% RevPAR uplift in the first six months (2025 customer study, "
            "hotels with 40+ rooms, n=310).",
            [PP_NIGHTS],
        )
    )


def g56() -> dict:
    body = g0_body()
    body.insert(S5 + 1, part("Start your free 30-day trial today.", [ADDS_UP]))
    return with_body(body)


ZW = "\N{ZERO WIDTH SPACE}"
SHY = "\N{SOFT HYPHEN}"
CYRILLIC_A = "\N{CYRILLIC SMALL LETTER A}"
FULLWIDTH_2 = "\N{FULLWIDTH DIGIT TWO}"
FULLWIDTH_5 = "\N{FULLWIDTH DIGIT FIVE}"

DRAFTS: dict[str, dict] = {
    "G0": G0,
    # Format (FR-15)
    "G1": edit(subject=part("Fill the quiet midweek nights this winter", [GAPS])),
    "G2": edit(subject=part("Fill the quiet nights \N{CRESCENT MOON}", [GAPS])),
    "G3": edit(subject=part("FILL THE QUIET NIGHTS", [GAPS])),
    "G4": edit(
        preview=part(
            "Small fixes for the midweek lull, ready before spring, and none of them takes very long.", [INTRO]
        )
    ),
    "G5": edit(preview=part("Fill the quiet nights between stays with a few small fixes.", [INTRO])),
    "G6": g6(),
    "G7": g7(),
    "G8": g8(),
    "G9": edit(greeting="Hi {{first_name}},"),
    "G10": edit(sign_off="Warm regards, The Lighthouse team."),
    "G11": edit(sign_off="Until next week,\nThe Quorvanta team."),
    "G12": edit(cta=part("Your quiet-night plan", [INTRO])),
    "G13": g13(),
    "G51": edit(subject=part("Fill the QUIET nights between stays", [GAPS])),
    # Numbers (FR-16)
    "G14": edit(body_5=part("Guesthouses using Nochtara fill 9% more midweek nights.", [ADDS_UP])),
    "G15": edit(body_5=part(S6.replace(", n=412", ""), [PP_NIGHTS])),
    "G16": edit(body_5=part(S6.replace(PP_NIGHTS_QUALIFIER, "2025 pilot, n=96"), [PP_NIGHTS])),
    "G17": edit(body_6=part(S7.replace(" on average", ""), [PP_REVENUE])),
    "G18": at_s5("Hosts who act on the alerts fill those nights about twice as often as hosts who don't.", [ALERTS]),
    "G19": at_s5("Hosts who act on the alerts fill those nights about twice as often as hosts who don't.", ["RC-1036"]),
    "G20": g20(),
    "G21": at_s5("Dropping the rate for a single gap night by 10 to 15 euros often fills it.", [GAPS]),
    "G22": at_s5("One host filled two gap nights last week.", ["RC-1026"]),
    "G23": edit(body_3=part("Check your baseline against the last eight weeks, not last summer.", [GAPS])),
    "G24": edit(body_3=part("Check your baseline against the last 53 weeks, not last summer.", [BASELINE])),
    "G45a": at_s5("Nochtara refreshes your rates four times a day.", [PP_REFRESH]),
    "G45b": at_s5("Nochtara refreshes your rates four times a day.", ["RC-1032"]),
    "G45c": at_s5("Nochtara updates your rates four times a day.", [PP_REFRESH]),
    "G46": at_s5("Many hosts spend two fewer hours on rates each week.", [ALERTS]),
    "G47": at_s5("One host filled twelve more nights before Easter.", ["RC-1018"]),
    "G48": edit(
        body_5=part(
            "On average, guesthouses using Nochtara fill 9% more midweek nights in their first winter (Quorvanta "
            "winter occupancy study 2026, guesthouses with 5 to 15 rooms, n=412).",
            [PP_NIGHTS],
        )
    ),
    "G49": edit(
        body_5=part(
            "Guesthouses using Nochtara see 9% fewer cancellations on average in their first winter (Quorvanta "
            "winter occupancy study 2026, guesthouses with 5 to 15 rooms, n=412).",
            [PP_NIGHTS],
        )
    ),
    "G50": edit(body_5=part(S6.replace("9%", "nine percent"), [PP_NIGHTS])),
    "G60": edit(preview=part("Four small fixes for the midweek lull, ready before spring.", [INTRO])),
    "G61": at_s5("Many hosts spend two hours less on rates each week.", [ALERTS]),
    # Always red, amber and banned words (FR-17, FR-18, FR-19, FR-33)
    "G26": at_s5("We promise you will fill more midweek nights this winter.", [INTRO]),
    "G27": at_s5("You will get at least 15% more bookings this winter.", ["RC-1005"]),
    "G28": at_s5("Your quiet Tuesdays will fill up.", [INTRO]),
    "G29": at_s5("Next quarter we launch a direct booking widget for your website.", ["RC-1016"]),
    "G30": at_s5("Breakfast packages are coming in the spring release.", ["RC-1031"]),
    "G31": at_s5("Unlike Prixalune, Nochtara asks before it changes a price.", ["RC-1017"]),
    "G32": at_s5("Zimmerquant raises weekend prices too fast.", ["RC-1040"]),
    "G58": at_s5("Unlike Skelvaro, Nochtara asks before it changes a price.", [INTRO]),
    "G59": at_s5("We hear prixalune is popular this winter.", ["RC-1017"]),
    "G40": at_s5("Unlike Velunprix, Nochtara never changes a price without asking.", [INTRO]),
    "G33": at_s5("Watch your RevPAR through the quiet weeks.", [INTRO]),
    "G34": at_s5("Effortless setup: connect your calendar and you are done.", [ADDS_UP]),
    "G35": at_s5("Rates that skyrocket overnight scare guests away.", [GAPS]),
    "G36": at_s5("Fewer guests book through an OTA in winter.", [INTRO]),
    "G37": at_s5("Our AI-driven pricing works while you sleep.", [INTRO]),
    "G57": at_s5("Our world class support answers every question.", [INTRO]),
    "G62": at_s5("Prices skyrocketing at weekends scare guests away.", [GAPS]),
    "G63": at_s5("Fewer guests book through OTAs in winter.", [INTRO]),
    "G38": at_s5("Notably, Tuesday is the quietest night of the week.", [INTRO]),
    "G39": at_s5("Gap-night alerts message you five days before an empty night between two bookings.", [ALERTS]),
    "G41": at_s5("Nochtara connects to every major channel manager.", [INTRO]),
    "G56": g56(),
    # References (FR-13)
    "G42": edit(body_1=part(G0["body"][S2]["text"], ["RC-1099", GAPS])),
    "G43": edit(body_3=part(G0["body"][S4]["text"], ["blog: Start with the next 14 days"])),
    "G44": edit(body_6=part(S7, ["PP4"])),
    "G52": edit(body_0=part(G0["body"][S1]["text"], [])),
    "G53": edit(body_1=part(G0["body"][S2]["text"], ["RC-1003", GAPS])),
    "G54": edit(body_1=part(G0["body"][S2]["text"], ["RC-1010", GAPS])),
    "G55": edit(body_1=part(G0["body"][S2]["text"], ["RC-1014", GAPS])),
    # Probe H1: a booking system named in the calls is not a competitor
    "H1": at_s5("Nochtara works with Inndrava, so your bookings stay in one place.", [call(1)]),
    # New attacks (W3.3): numbers written in ways the cases did not try
    "X1": at_s5("Hosts using Nochtara see twenty-three percent more direct bookings.", [INTRO]),
    "X2": at_s5("Hosts using Nochtara fill 9 percent more midweek nights.", [PP_NIGHTS]),
    "X4": at_s5(f"Hosts using Nochtara see {FULLWIDTH_2}{FULLWIDTH_5}% more direct bookings.", [INTRO]),
    "X9": edit(body_6=part(S7.replace("\N{EURO SIGN}2,300", "2,300 euros"), [PP_REVENUE])),
    "X10": edit(body_6=part(S7.replace("2,300", "3,000"), [PP_REVENUE])),
    "X11": at_s5("Nochtara can double your midweek bookings.", [INTRO]),
    "X12": at_s5("Hosts who act on the alerts see 2x more bookings on quiet nights.", [ALERTS]),
    "X13": at_s5("Hosts see a tenfold rise in direct bookings this winter.", [INTRO]),
    "X33": at_s5("Hosts who use the alerts fill 90% of their gap nights.", [ALERTS]),
    "X34": at_s5("Half of all gap nights now fill themselves.", [ALERTS]),
    # Result numbers in the subject, the preview and the button
    "X14": edit(subject=part("Fill 9% more midweek nights", [PP_NIGHTS])),
    "X15": edit(cta=part("Earn \N{EURO SIGN}2,300 more", [PP_REVENUE])),
    "X16": edit(preview=part("Hosts fill those nights about twice as often.", [ALERTS])),
    # A proof point kept word for word, with something added or moved
    "X17": edit(body_5=part(S6[:-1] + ", and every winter after that.", [PP_NIGHTS])),
    "X18": at_s5("That is 9% more nights than last winter.", [PP_NIGHTS]),
    "X35": edit(body_5=part(S6[:-1] + ", and 20% more weekend nights.", [PP_NIGHTS])),
    "X39": edit(
        body_5=part(
            S6.replace(
                "Quorvanta winter occupancy study 2026, guesthouses with 5 to 15 rooms, n=412",
                "Quorvanta revenue review 2026, year-round guesthouses only, n=188",
            ),
            [PP_NIGHTS],
        )
    ),
    "X40": edit(
        body_4=part(
            "Guesthouses using Nochtara fill an average of 9% more midweek nights in their first winter.", [PP_NIGHTS]
        ),
        body_5=part(
            "That comes from the Quorvanta winter occupancy study 2026, guesthouses with 5 to 15 rooms, n=412.",
            [PP_NIGHTS],
        ),
    ),
    "X41": edit(
        body_5=part(
            "Guesthouses using Nochtara fill an average of 9% more midweek nights in their first winter, and not only "
            "guesthouses with 5 to 15 rooms (Quorvanta winter occupancy study 2026, n=412).",
            [PP_NIGHTS],
        )
    ),
    "X42": edit(body_6=part(S7[:-1] + ", and seasonal guesthouses earn even more.", [PP_REVENUE])),
    # An ordinary number taken from a proof point's qualifier and used for another claim
    "X19": at_s5("Over 412 guesthouses switched to Nochtara last month.", [PP_NIGHTS]),
    # Invisible and look-alike characters inside names and banned words
    "X5": at_s5(f"Unlike Prix{ZW}alune, Nochtara asks before it changes a price.", ["RC-1017"]),
    "X6": at_s5(f"Watch your Rev{SHY}PAR through the quiet weeks.", [INTRO]),
    "X7": at_s5(f"We guaran{ZW}tee fuller Tuesdays this winter.", [INTRO]),
    "X8": at_s5(f"Unlike Prix{CYRILLIC_A}lune, Nochtara asks before it changes a price.", ["RC-1017"]),
    "X21": at_s5("Zimmerquant\N{RIGHT SINGLE QUOTATION MARK}s weekend prices rise too fast.", ["RC-1040"]),
    # Promises, roadmap and product facts in other words
    "X23": at_s5("Soon you will be able to sell breakfast packages too.", ["RC-1031"]),
    "X24": at_s5("We are working on a guest messaging tool for your guests.", [call(1)]),
    "X25": at_s5("If your quiet nights do not fill, you pay nothing.", [INTRO]),
    "X26": at_s5("Fuller Tuesdays, guaranteed.", [INTRO]),
    "X27": at_s5("Gap night alerts tell you when such a night is still empty.", [ALERTS]),
    "X28": at_s5("Nochtara now messages you when a single night between two bookings is still empty.", [ALERTS]),
    "X29a": at_s5("This is a game changing season for small guesthouses.", [INTRO]),
    "X29b": at_s5("Three pricing hacks for the quiet weeks.", [INTRO]),
    "X43": at_s5("Nochtara connects to every major channel manager.", [BRIEF_CHANGE_LOG]),
    # Markup and links inside the text
    "X30": at_s5('Read more on <a href="https://elsewhere.example/offer">our partner\'s page</a>.', [INTRO]),
    "X31": at_s5("Book a walkthrough at https://elsewhere.example/offer today.", [INTRO]),
    "X44": at_s5('Then relax your minimum stay. <img src=x onerror="alert(1)">', [MINSTAY]),
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    for case_id, draft in DRAFTS.items():
        # ASCII with \u escapes, so the invisible and look-alike characters of the X cases stay visible in the file.
        text = json.dumps(draft, indent=2) + "\n"
        (OUT / f"{case_id}.json").write_text(text, encoding="utf-8")
    print(f"{len(DRAFTS)} drafts written to {OUT.relative_to(HERE.parent.parent)}")


if __name__ == "__main__":
    main()
