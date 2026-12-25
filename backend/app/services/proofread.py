"""Post-transcription LLM proofreading pass to fix domain spelling/names without altering timestamps."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from app.services.quality import safe_change
from app.services.llm.base import LLMError, LLMProvider, extract_json

logger = logging.getLogger(__name__)

BATCH_SIZE = 25
MAX_CONCURRENT_BATCHES = 4

PROOFREAD_SYSTEM_PROMPT = """You are an expert speech-to-text copy editor. You receive numbered \
transcript lines from an automatic speech recognizer and fix ONLY spelling errors, mangled \
technical terms, proper nouns, acronyms, and punctuation using the provided context hints. Rules:
- Keep the original language, meaning, and sentence structure intact.
- Do NOT translate, summarize, paraphrase, expand, or omit content.
- If a line is already accurate, return it unchanged.
- Each input line gets exactly one output line with the same "i" index.
Return ONLY valid JSON in this shape: {"corrections": [{"i": 0, "text": "..."}]}"""


def _proofread_batch(
    llm: LLMProvider,
    batch: list[str],
    context_hint: str | None,
) -> list[str]:
    numbered = "\n".join(f"{i}. {text}" for i, text in enumerate(batch))
    header = f"Context / vocabulary hints: {context_hint}\n\n" if context_hint else ""
    prompt = f"{header}Transcript lines to proofread (format: index. text):\n{numbered}"
    raw = llm.complete(system=PROOFREAD_SYSTEM_PROMPT, user=prompt, json_mode=True, max_tokens=2500)
    data = extract_json(raw)
    items = data.get("corrections")
    if not isinstance(items, list):
        raise LLMError("The proofreading response has no 'corrections' list.")
    mapping: dict[int, str] = {}
    for item in items:
        if isinstance(item, dict) and "i" in item and "text" in item:
            try:
                if not isinstance(item["text"], str):
                    continue
                val = item["text"].strip()
                if val:
                    mapping[int(item["i"])] = val
            except (ValueError, TypeError):
                continue
    return [mapping[i] if i in mapping and safe_change(original, mapping[i]) else original
            for i, original in enumerate(batch)]


def proofread_texts(
    llm: LLMProvider,
    texts: list[str],
    *,
    context_hint: str | None = None,
) -> list[str]:
    """Fix ASR spelling/proper-noun errors across transcript lines while preserving count & order."""
    if not texts:
        return []
    batches = [texts[start : start + BATCH_SIZE] for start in range(0, len(texts), BATCH_SIZE)]
    if len(batches) == 1:
        return _proofread_batch(llm, batches[0], context_hint)

    results: list[str] = []
    workers = min(MAX_CONCURRENT_BATCHES, len(batches))
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="voxai-proofread") as pool:
        for batch_out in pool.map(lambda b: _proofread_batch(llm, b, context_hint), batches):
            results.extend(batch_out)
    return results
