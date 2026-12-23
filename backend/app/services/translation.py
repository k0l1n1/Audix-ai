"""Transcript translation using the configured LLM (concurrent batches, original text preserved)."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from app.services.llm.base import LLMError, LLMProvider, extract_json

logger = logging.getLogger(__name__)

BATCH_SIZE = 20
MAX_CONCURRENT_BATCHES = 4

TRANSLATION_SYSTEM_PROMPT = """You are a professional translator for meeting transcripts. \
You receive numbered transcript lines in one or more languages (including mixed-language speech) \
and you translate EVERY line into the requested target language. Rules:
- Translate faithfully. Do not add, omit or explain anything.
- Keep names, product names and technical terms as they are unless a standard translation exists.
- Each input line gets exactly one output line with the same "i" index.
Return ONLY valid JSON in this shape: {"translations": [{"i": 0, "text": "..."}]}"""


def _translate_batch(llm: LLMProvider, batch: list[str], target_language: str) -> list[str]:
    numbered = "\n".join(f"{i}. {text}" for i, text in enumerate(batch))
    prompt = (
        f"Target language: {target_language}\n\n"
        f"Lines to translate (format: index. text):\n{numbered}"
    )
    raw = llm.complete(system=TRANSLATION_SYSTEM_PROMPT, user=prompt, json_mode=True, max_tokens=2500)
    data = extract_json(raw)
    items = data.get("translations")
    if not isinstance(items, list):
        raise LLMError("The translation response has no 'translations' list.")
    mapping: dict[int, str] = {}
    for item in items:
        if isinstance(item, dict) and "i" in item and "text" in item:
            try:
                mapping[int(item["i"])] = str(item["text"]).strip()
            except (ValueError, TypeError):
                continue
    return [mapping.get(idx) or original for idx, original in enumerate(batch)]


def translate_texts(llm: LLMProvider, texts: list[str], target_language: str) -> list[str]:
    """Translate a list of texts, preserving order. Runs batches concurrently when large."""
    if not texts:
        return []
    batches = [texts[start : start + BATCH_SIZE] for start in range(0, len(texts), BATCH_SIZE)]
    if len(batches) == 1:
        return _translate_batch(llm, batches[0], target_language)

    results: list[str] = []
    workers = min(MAX_CONCURRENT_BATCHES, len(batches))
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="voxai-translate") as pool:
        for translated_batch in pool.map(lambda b: _translate_batch(llm, b, target_language), batches):
            results.extend(translated_batch)
    return results
