"""FR-21 · Tracking on every link: the button's link and every link in the text get the UTM parameters the caller
passes from configuration, and keep their own query."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from app.checks import add_tracking

from .checks_kit import example_draft, part

UTM = {"source": "newsletter", "medium": "email", "campaign": "weekly"}


def query_of(url: str) -> dict[str, list[str]]:
    return parse_qs(urlsplit(url).query)


def test_fr21_the_button_link_gets_the_three_utm_parameters():
    tracked = add_tracking(example_draft(), **UTM)

    assert query_of(tracked.cta_url) == {
        "utm_source": ["newsletter"],
        "utm_medium": ["email"],
        "utm_campaign": ["weekly"],
    }
    assert tracked.cta_url.startswith("https://example.com/blog/five-weekly-checks?")


def test_fr21_a_link_keeps_its_own_query_and_fragment():
    draft = example_draft()
    draft.cta_url = "https://example.com/blog/post?ref=nav&lang=en#check-1"

    tracked = add_tracking(draft, **UTM)

    assert tracked.cta_url.startswith("https://example.com/blog/post?ref=nav&lang=en&utm_source=newsletter")
    assert tracked.cta_url.endswith("#check-1")
    assert query_of(tracked.cta_url)["utm_campaign"] == ["weekly"]


def test_fr21_every_link_in_the_text_is_tracked_too():
    draft = example_draft()
    draft.body.append(part("The full post is at https://example.com/blog/post?ref=mail."))
    draft.preview.text = "Five checks (https://example.com/a) for Monday."

    tracked = add_tracking(draft, **UTM)

    sentence = tracked.body[-1].text
    assert sentence.startswith("The full post is at https://example.com/blog/post?ref=mail&utm_source=newsletter")
    assert sentence.endswith("utm_campaign=weekly.")  # the final period is not part of the link
    assert "https://example.com/a?utm_source=newsletter&utm_medium=email&utm_campaign=weekly)" in tracked.preview.text


def test_fr21_a_www_link_is_tracked_and_an_unreadable_link_is_left_as_it_is():
    draft = example_draft()
    draft.body.append(part("See www.example.com/checks, or the broken https://[oops link."))

    sentence = add_tracking(draft, **UTM).body[-1].text

    assert "www.example.com/checks?utm_source=newsletter&utm_medium=email&utm_campaign=weekly," in sentence
    assert "https://[oops link." in sentence


def test_fr21_old_utm_values_are_replaced_whatever_their_case():
    draft = example_draft()
    draft.cta_url = "https://example.com/post?UTM_SOURCE=old&id=7"

    tracked = add_tracking(draft, **UTM)

    assert query_of(tracked.cta_url) == {
        "id": ["7"],
        "utm_source": ["newsletter"],
        "utm_medium": ["email"],
        "utm_campaign": ["weekly"],
    }


def test_fr21_the_values_come_from_the_caller_and_replace_old_utm_values():
    draft = example_draft()
    draft.cta_url = "https://example.com/post?utm_source=old&id=7"

    tracked = add_tracking(draft, source="crm", medium="mail", campaign="w48")

    assert query_of(tracked.cta_url) == {
        "id": ["7"],
        "utm_source": ["crm"],
        "utm_medium": ["mail"],
        "utm_campaign": ["w48"],
    }


def test_fr21_the_draft_given_is_not_changed_and_text_without_links_stays_the_same():
    draft = example_draft()

    tracked = add_tracking(draft, **UTM)

    assert draft.cta_url == "https://example.com/blog/five-weekly-checks"
    assert [p.text for p in tracked.body] == [p.text for p in draft.body]
