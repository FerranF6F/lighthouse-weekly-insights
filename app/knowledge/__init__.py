"""Step 2 · Compile the knowledge: claims register, format rules, product facts, freshness and owners
(FR-02, FR-03, FR-04, FR-31, NFR-02).

The pipeline calls `compile_knowledge(brief, rules, blog_post, client, settings)`. One model request reads the three
documents; code verifies every copied text, gives the ids, reads the dates, computes freshness and raises signals.
The answer is cached by everything the model sees, so unchanged files make no request.
"""

from .compiler import compile_knowledge

__all__ = ["compile_knowledge"]
