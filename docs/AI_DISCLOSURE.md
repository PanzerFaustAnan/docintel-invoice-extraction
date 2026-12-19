# Disclosure of AI-assisted development

I used Claude (Anthropic) as an AI pair-programmer for this assignment. It helped me plan the architecture, write and review code and tests, and draft documentation. I went through every commit, ran the code and tests on my machine, and can explain each design decision.

The running system itself uses AI in two places:

| Where | What | Model |
| --- | --- | --- |
| Field extraction | An LLM reads the page text and returns the invoice fields with evidence | Any OpenAI-compatible model, set by `LLM_MODEL` |
| Semantic search | Page text and search queries are turned into embeddings | `BAAI/bge-small-en-v1.5`, run locally with fastembed |

OCR (Tesseract), validation and duplicate detection are not AI-based: they are deterministic code. The prompts are documented in `docs/PROMPTS.md`.
