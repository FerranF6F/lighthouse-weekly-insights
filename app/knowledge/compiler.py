"""Step 2 · Compile the knowledge: the entry function, and the cache that skips the model when nothing changed
(FR-02, FR-03, FR-04, FR-31, NFR-02).

One request reads the brief, the rules and the blog post together. Its validated answer is cached on disk, keyed by
everything the model sees (the instructions, the three documents' text, the answer's schema) and by the model, so a
second run on the same files makes no request and any change asks again. What the cache holds is the model's answer,
not the result: code verifies it, computes freshness on the "as of" date and raises signals on every run, so a
cached run is checked exactly like a fresh one.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..config import Settings
from ..contracts import Asset, AssetRole, Knowledge
from ..llm import LLMClient, LLMRequest
from .answer import KnowledgeAnswer, build_request
from .facts import compile_facts, fact_signals
from .register import compile_claims
from .rules import compile_rules
from .sources import compile_source, read_sources_config
from .verify import Document, Verifier


def compile_knowledge(brief: Asset, rules: Asset, blog_post: Asset, client: LLMClient, settings: Settings) -> Knowledge:
    """The claims register, the format rules, the product facts, and each source's owner and freshness, every item
    verified against its document. A model failure raises LLMError, which the pipeline handles (FR-25)."""
    answer = _answer(build_request(brief, rules, blog_post), client, settings)
    check = Verifier()
    documents = Document("brief", brief), Document("rules", rules), Document("blog post", blog_post)
    config = read_sources_config(settings.sources_config)
    abouts = answer.brief.about, answer.rules.about, answer.blog_post.about
    roles = AssetRole.BRIEF, AssetRole.RULES, AssetRole.BLOG_POST
    compiled = [
        compile_source(about, document, role, config, settings.as_of, check)
        for about, document, role in zip(abouts, documents, roles, strict=True)
    ]
    sources = [info for info, _ in compiled]
    brief_info, blog_info = sources[0], sources[2]
    brief_doc, rules_doc, blog_doc = documents
    facts = compile_facts(answer.blog_post, blog_doc, brief_doc, blog_info.last_updated, check)
    return Knowledge(
        claims=compile_claims(answer.brief, answer.rules.avoid_words, brief_doc, rules_doc, brief_info.version, check),
        rules=compile_rules(answer.rules, rules_doc, check),
        product_facts=facts,
        sources=sources,
        ignored=check.ignored,
        signals=[signal for _, signals in compiled for signal in signals] + fact_signals(facts, brief_info),
    )


def cache_path(request: LLMRequest, settings: Settings) -> Path:
    """Where the answer to this request from this model is kept."""
    schema = json.dumps(request.response_model.model_json_schema(), sort_keys=True)
    material = "\x00".join((settings.llm_model, request.system, request.user, schema))
    return settings.cache_dir / f"{request.step}-{hashlib.sha256(material.encode('utf-8')).hexdigest()[:16]}.json"


def _answer(request: LLMRequest, client: LLMClient, settings: Settings) -> KnowledgeAnswer:
    """The cached answer when there is one this code can read; otherwise the model's, which is then cached."""
    path = cache_path(request, settings)
    try:
        return KnowledgeAnswer.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # not cached yet, or a file left by other code: ask the model
        pass
    answer = client.ask(request).value
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(answer.model_dump_json(), encoding="utf-8")
    return answer
