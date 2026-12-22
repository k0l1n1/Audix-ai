"""End-to-end smoke test against a running VoxAI backend.

Usage:
    python scripts/smoke_e2e.py path/to/audio.wav [http://127.0.0.1:8000]

Creates a throwaway account, uploads the audio, waits for the processing pipeline and
prints the resulting transcript, speakers, summary state, exports and chat answer.
"""
from __future__ import annotations

import sys
import time
import uuid
from pathlib import Path

import httpx


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: python scripts/smoke_e2e.py <audio file> [api_base_url]")
        return 2
    audio = Path(argv[1])
    if not audio.exists():
        print(f"File not found: {audio}")
        return 2
    base = (argv[2] if len(argv) > 2 else "http://127.0.0.1:8000").rstrip("/")
    client = httpx.Client(base_url=base, timeout=120)

    health = client.get("/api/health").json()
    print("health:", health["status"], health["ai"])

    email = f"smoke-{uuid.uuid4().hex[:8]}@example.com"
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": "smoke-password-1", "full_name": "Smoke Test"},
    )
    reg.raise_for_status()
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    with audio.open("rb") as handle:
        upload = client.post(
            "/api/recordings",
            headers=headers,
            files={"file": (audio.name, handle, "audio/wav")},
            data={"title": "E2E smoke recording"},
        )
    upload.raise_for_status()
    recording = upload.json()
    rid = recording["id"]
    print("uploaded:", rid, "status:", recording["status"])

    detail: dict | None = None
    deadline = time.time() + 900
    while time.time() < deadline:
        detail = client.get(f"/api/recordings/{rid}", headers=headers).json()
        print(f"  status={detail['status']} progress={detail['progress']}%")
        if detail["status"] in {"completed", "failed"}:
            break
        time.sleep(3)

    if detail is None:
        print("No response from server")
        return 1
    if detail["status"] != "completed":
        print("FAILED:", detail.get("error"))
        return 1

    print(
        f"title: {detail['title']} | language: {detail['language']} | "
        f"duration: {detail['duration']}s | words: {detail['word_count']}"
    )
    print("speakers:", [s["speaker_label"] for s in detail["speakers"]])
    for seg in detail["segments"][:12]:
        print(f"  [{seg['start_time']:6.2f} -> {seg['end_time']:6.2f}] {seg['original_text']}")
    print("summary:", "present" if detail["summary"] else "none")
    print("action items:", len(detail["action_items"]), "| note:", detail.get("error") or "—")

    txt = client.get(f"/api/recordings/{rid}/export", headers=headers, params={"format": "txt"})
    print("txt export:", txt.status_code, len(txt.content), "bytes")
    pdf = client.get(f"/api/recordings/{rid}/export", headers=headers, params={"format": "pdf"})
    print("pdf export:", pdf.status_code, pdf.headers.get("content-type"), len(pdf.content), "bytes", pdf.content[:5])

    chat = client.post(
        f"/api/recordings/{rid}/chat",
        headers=headers,
        json={"question": "What will Priya prepare?"},
    )
    chat.raise_for_status()
    answer = chat.json()
    print(
        "chat used_llm:",
        answer["used_llm"],
        "| citations:",
        len(answer["citations"]),
        "| answer:",
        answer["answer"][:260].replace("\n", " "),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
