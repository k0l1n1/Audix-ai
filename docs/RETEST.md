# Live and upload retest

Run `py backend/scripts/start_accuracy.py` from the repository root on Windows, or use
`python` in an activated environment. This starts the backend on 127.0.0.1 port 8000.
Install the regular and AI dependencies first. The first run downloads missing model files
(about 0.82 GB for Turbo and 0.15 GB for base). Leave space for caches and recordings.
Stop the process to restore the usual settings on next normal launch. No .env edits are made.
The profile is optional. The ordinary server retains the smaller upload model and four-second
windows unless overridden.

The default profile uses multilingual base live. Try `--english` for exclusively English
audio with noise if base.en is already installed. Choose the actual spoken language in
Audix when known. The eight-second window adds delay before the first live words appear.
Saving a live recording triggers a separate full upload pass.

## Paired English results

Word error rate is the number of substitutions, deletions and insertions per reference word.
Lower is better. Readings and scoring follow the [earlier benchmark](TURBO.md).
These 12 clips contain 296 reference words. The ten clean readings include eight from
one reader. The two noise examples repeat the FLEURS US recordings with simulated noise.
These clips helped select the profile. They are not an independent estimate of accuracy
on meetings, other languages or new speakers. [See counts by clip](english-retest.csv).

| Live model | Window | Quiet speech fix | Clean errors / 248 | Noisy errors / 48 | WER |
|---|---:|---|---:|---:|---:|
| base.en | 4 s | No | 57 | 27 | 28.4% |
| base.en | 8 s | No | 59 | 24 | 28.0% |
| base.en | 8 s | Yes | 31 | 14 | 15.2% |
| base | 8 s | Yes | 23 | 22 | 15.2% |

The previous volume check discarded quiet windows before Silero could identify speech.
At eight seconds, the patch reduced errors on en_us-1 from 33 to 5 and on noise-1 from
22 to 12. Other clips had unchanged error counts for base.en. The early exit now skips
near-silence below 2 PCM16 RMS units. The speech detector still rejects non-speech.
The benchmark replays files as PCM frames through the live recognizer. It excludes
microphone hardware, network and browser capture. Inference was slower than playback
on this shared CPU. Measure throughput on the target hardware.

## Uploads

| Model | Clean errors / 248 | Noisy errors / 48 | WER |
|---|---:|---:|---:|
| distil-large-v3 | 21 | 9 | 10.1% |
| small (noise prior) | 23 | 6 | 9.8% |
| large-v3-turbo-int8 (prior) | 17 | 6 | 7.8% |

Turbo had the lowest word error on these clips, so the launcher selects it for saved
recordings. The small rerun matched every earlier clean English count. We stopped the
additional small run during Malayalam and used the prior noise results for that model.
The new speech gate affects live recognition only.

Compare models using `backend/scripts/eval_wer.py` with CPU int8 and two threads.
Use `--mode live` with beam 1 and set `WHISPER_LIVE_WINDOW_SECONDS` to 4 or 8.
Use commit `23d598b` for the old gate. Uploads used beam 5 for small and distil-large-v3
and beam 3 for Turbo. Results marked prior use the previous run on the identical files.
For non-English speech see [the multilingual results](TURBO.md). Automatic Hindi
detection regressed with Turbo and Malayalam still needs careful review.

## Local summary checks

The launcher uses the existing local Ollama service and qwen3:8b model. Install the
model separately if needed. From the backend folder, run `py scripts/check_audix_summary.py`
to review three synthetic examples. The local prompt asks for exact names and quantities.
If generated text introduces an unrecognized amount, unknown assignee or unsupported
approval, Audix shows transcript highlights. These checks are conservative heuristics.
English approval patterns can miss paraphrases or reject translations. A name or amount
appearing in the source cannot establish that the model attached it to the right task.
Long local prompts use selected excerpts. Review important commitments against the audio.
The tests used simulated model responses. We have no measured Qwen3 summary accuracy.
