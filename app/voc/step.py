"""Step 4 · Voice of customer (FR-08 to FR-11, FR-32), the entry function of this step: one request to the model
with the week's calls and the previous email, then code checks the answer against the text, counts the themes,
dates the rep answers and raises the signals.
"""

from __future__ import annotations

from ..contracts import Asset, CleanCalls, Knowledge, VoiceOfCustomer
from ..llm import LLMClient
from .request import build_request
from .signals import build_signals
from .verify import verify


def voice_of_customer(
    calls: CleanCalls, previous_email: Asset | None, knowledge: Knowledge, llm: LLMClient
) -> VoiceOfCustomer:
    """What the kept calls and the replies to the previous email say, verified against them. With neither, no
    request is made. A model failure (LLMError) is left to the caller, which shows the evidence without a draft."""
    sections = previous_email.sections if previous_email else []
    if not calls.calls and not sections:
        return VoiceOfCustomer()
    answer = llm.ask(build_request(calls.calls, sections, knowledge)).value
    voc = verify(answer, calls.calls, sections, knowledge)
    voc.signals = build_signals(voc, calls.calls, previous_email, knowledge)
    return voc
