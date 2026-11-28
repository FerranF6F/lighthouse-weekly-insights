"""The pipeline: every step of the Weekly Insights email in order, from a folder of assets to the review pack
(FR-01, FR-05, FR-08, FR-12, FR-20, FR-25, FR-26, FR-33, FR-34, NFR-02, NFR-03).

Interface fixed by the lead before wave 3. W3.1 implements it and the command line on top of it; W3.2's review
screen calls these four functions and does not edit this file. Every function records its model requests in the
run's record (`app.marketing_os.runs`).
"""

from __future__ import annotations

from pathlib import Path

from ..config import Settings
from ..contracts import AssetRole, CheckResult, ClaimFlag, Draft, ReviewPack


def run_week(
    folder: Path,
    *,
    settings: Settings,
    audience: str = "",
    roles: dict[str, AssetRole] | None = None,
    cta_url: str = "",
    fault: str | None = None,
) -> ReviewPack:
    """One run: read the folder, compile the knowledge, clean the calls, hear the customers, write and check the
    draft for the first angle, and record and store the run.

    `audience` is the owner's segment when the brief names none (FR-05); `roles` maps a file name to the role the
    owner picked (FR-01); `cta_url` is the button's link, by default the configured one (FR-21); `fault` simulates a
    model fault (FR-25). A missing document, a file whose role the owner must pick, or a model failure gives a pack
    without a draft whose `error` says why in plain words; the evidence is still shown (FR-25).
    """
    raise NotImplementedError("W3.1")


def choose_angle(pack: ReviewPack, angle_id: str, *, settings: Settings, fault: str | None = None) -> ReviewPack:
    """The same run with the draft for another angle the owner picked: its checks and its second read (FR-12,
    NFR-02). The angles stay as they were. Raises ValueError for an angle the pack does not hold."""
    raise NotImplementedError("W3.1")


def recheck(pack: ReviewPack, draft: Draft) -> CheckResult:
    """The checks of a draft the owner edited, by code alone and in well under half a second (FR-20). An amber
    claim from the second read stays while the text of its part is unchanged, so editing one sentence never clears
    the flag on another (FR-33)."""
    raise NotImplementedError("W3.1")


def read_for_approval(
    pack: ReviewPack, draft: Draft, *, settings: Settings, fault: str | None = None
) -> tuple[CheckResult, list[ClaimFlag]]:
    """What approval checks: the code checks, then the second read again when the draft differs from the one in
    the pack (FR-20, FR-33). The command line checks a draft given as a file the same way (FR-26). Raises LLMError
    when the second read cannot run; approval then stays blocked and the screen says so (FR-25)."""
    raise NotImplementedError("W3.1")
