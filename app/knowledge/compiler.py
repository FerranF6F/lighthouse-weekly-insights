"""Step 2 · Compile the knowledge: the entry function, and the cache that skips the model when nothing changed
(FR-02, FR-03, FR-04, FR-08, FR-31, NFR-02).

One request reads the brief, the rules and the blog post together. Its validated answer is cached on disk, keyed by
everything the model sees (the instructions, the three documents' text, the answer's schema) and by the provider and
the model, so a second run on the same files makes no request and any change asks again. What the cache holds is the
model's answer, not the result: code verifies it, computes freshness on the "as of" date and raises signals on every
run, so a cached run is checked exactly like a fresh one.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from ..config import Settings
from ..contracts import Asset, AssetRole, Knowledge
from ..llm import LLMClient, LLMRequest
from .answer import KnowledgeAnswer, build_request
from .facts import compile_facts, fact_signals
from .flags import answer_without_removed_lines, outside_brief, removed_lines, still_written, verify_flags
from .register import compile_claims
from .rules import compile_rules
from .sources import compile_source, read_sources_config
from .verify import Document, Verifier


def compile_knowledge(brief: Asset, rules: Asset, blog_post: Asset, client: LLMClient, settings: Settings) -> Knowledge:
    """The claims register, the format rules, the product facts, each source's owner and freshness, and the lines
    flagged as instructions, every item verified against its document; nothing is taken from a flagged line that
    could carry it into the draft, and nothing a check relies on is lost to a flag (FR-08). A model failure raises
    LLMError, which the pipeline handles (FR-25)."""
    answer = _answer(build_request(brief, rules, blog_post), client, settings)
    check = Verifier()
    documents = Document("brief", brief), Document("rules", rules), Document("blog post", blog_post)
    flags = verify_flags(answer.instruction_lines, list(documents), check)
    removed = removed_lines(flags, list(documents))
    brief_doc, rules_doc, blog_doc = documents
    answer = answer_without_removed_lines(answer, brief_doc, rules_doc, removed, check)
    config = read_sources_config(settings.sources_config)
    abouts = answer.brief.about, answer.rules.about, answer.blog_post.about
    roles = AssetRole.BRIEF, AssetRole.RULES, AssetRole.BLOG_POST
    compiled = [
        compile_source(about, document, role, config, settings.as_of, check)
        for about, document, role in zip(abouts, documents, roles, strict=True)
    ]
    sources = [info for info, _ in compiled]
    brief_info, blog_info = sources[0], sources[2]
    facts = outside_brief(
        compile_facts(answer.blog_post, blog_doc, brief_doc, blog_info.last_updated, check), blog_doc, removed
    )
    claims = compile_claims(answer.brief, answer.rules.avoid_words, brief_doc, rules_doc, brief_info.version, check)
    return Knowledge(
        claims=claims,
        rules=compile_rules(answer.rules, rules_doc, check, removed, [word.word for word in claims.banned_words]),
        product_facts=facts,
        sources=sources,
        ignored=check.ignored,
        signals=[signal for _, signals in compiled for signal in signals]
        + fact_signals(still_written(facts, blog_doc, removed), brief_info),
        instruction_flags=flags,
    )


class CachedAnswer(BaseModel):
    """What the cache keeps: the model's answer, and which model gave it, so a cached run can still say (FR-34)."""

    answered_by: str
    model_version: str = ""
    answer: KnowledgeAnswer


def cache_path(request: LLMRequest, settings: Settings) -> Path:
    """Where the answer to this request from this provider and model is kept."""
    schema = json.dumps(request.response_model.model_json_schema(), sort_keys=True)
    material = "\x00".join((settings.llm_provider, settings.llm_model, request.system, request.user, schema))
    return settings.cache_dir / f"{request.step}-{hashlib.sha256(material.encode('utf-8')).hexdigest()[:16]}.json"


@dataclass(frozen=True)
class Provenance:
    """Where a run's knowledge comes from: the cache or a request, and the model that compiled it (FR-34)."""

    from_cache: bool
    answered_by: str
    model_version: str


def knowledge_provenance(
    brief: Asset, rules: Asset, blog_post: Asset, client: LLMClient, settings: Settings
) -> Provenance | None:
    """Call it after compile_knowledge, with the same arguments, to record which model compiled the knowledge and
    whether it came from the cache. It reads the client's latest knowledge request, so a run uses one client for one
    compile (the pipeline builds a client per run and compiles once). When that client asked the model, its request
    says; otherwise the knowledge came from the cache, whose record says. None only when neither exists, for example
    a cache emptied in between."""
    request = build_request(brief, rules, blog_post)
    call = next((call for call in reversed(client.calls) if call.step == request.step and not call.error), None)
    if call is not None:
        return Provenance(from_cache=False, answered_by=call.answered_by, model_version=call.model_version)
    cached = _cached(cache_path(request, settings))
    if cached is None:
        return None
    return Provenance(from_cache=True, answered_by=cached.answered_by, model_version=cached.model_version)


def _cached(path: Path) -> CachedAnswer | None:
    """The cached answer, or None when there is none this code can read (not cached yet, or a file left by other
    code)."""
    try:
        return CachedAnswer.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _answer(request: LLMRequest, client: LLMClient, settings: Settings) -> KnowledgeAnswer:
    """The cached answer when there is one; otherwise the model's. Only the main model's answer is cached: after a
    fallback, the next run asks the main model again. A cache that cannot be written does not stop the run; the next
    run asks again."""
    path = cache_path(request, settings)
    cached = _cached(path)
    if cached is not None:
        return cached.answer
    answered = client.ask(request)
    if not answered.call.fallback_used:
        cached = CachedAnswer(
            answered_by=answered.call.answered_by, model_version=answered.call.model_version, answer=answered.value
        )
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(cached.model_dump_json(), encoding="utf-8")
        except OSError:
            pass
    return answered.value
