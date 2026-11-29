"""Step 2 · Compile the knowledge: claims register, format rules, product facts, freshness and owners, and the
lines flagged as instructions (FR-02, FR-03, FR-04, FR-08, FR-31, NFR-02).

The pipeline calls `compile_knowledge(brief, rules, blog_post, client, settings)`. One model request reads the three
documents; code verifies every copied text and every flagged line, gives the ids, reads the dates, computes
freshness and raises signals.
The answer is cached by everything the model sees, so unchanged files make no request; `knowledge_provenance` then
says, for the run record, whether the knowledge came from the cache and which model compiled it (FR-34).
"""

from .compiler import Provenance, compile_knowledge, knowledge_provenance

__all__ = ["Provenance", "compile_knowledge", "knowledge_provenance"]
