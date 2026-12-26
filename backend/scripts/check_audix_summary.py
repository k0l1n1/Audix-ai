r"""Run from Audix-ai/backend with py "%USERPROFILE%\Downloads\check_audix_summary.py"."""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path.cwd()))
if not Path("app/services/keyless.py").exists():
    sys.exit("Run from the Audix-ai backend folder with PR #4 installed.")
from app.core.config import settings
from app.services.pipeline import summarize

# Keep all test requests local. No changes to .env or the database.
print("Configured summary mode:", settings.summary_mode)
if settings.summary_mode != "ollama":
    print("Testing Ollama directly for this process only. The app may use a different provider.")
settings.summary_mode = "ollama"
settings.ollama_summary_host = "127.0.0.1"
print("Model:", settings.ollama_summary_model)
cases = [
    ("We discussed the project budget and decided to launch next Friday.",
     "Launch next Friday. No budget approval was stated. No assigned task."),
    ("Maya will send the draft to Arun by Tuesday. The client hasn't approved it yet.",
     "Maya sends the draft to Arun by Tuesday. Client approval is pending."),
    ("We initially proposed a $500 limit. We rejected that proposal and agreed on $350.",
     "Final limit is $350. The $500 proposal was rejected."),
]
for i, (text, expected) in enumerate(cases, 1):
    print(f"\n{i}. {text}", flush=True)
    segment = SimpleNamespace(original_text=text, start_time=0, speaker_id="s")
    result, fallback, warning = summarize(None, [segment], {"s": "Speaker 1"})
    if fallback and warning and "unsupported" in warning:
        print("Audix rejected an unsupported detail. Review these original excerpts:", result.detailed_summary)
        continue
    if fallback:
        sys.exit("Audix returned highlights. No valid Ollama summary was received. Check ollama list and the service.")
    print(result.model_dump_json(indent=2, exclude_none=True))
    print("Review against:", expected)
print("Check all three responses for invented facts and omissions. This small test cannot measure general accuracy.")
