# Transcription accuracy and evaluation

## Upgrade existing installations

Apply outstanding Supabase migrations through `0004_transcript_quality.sql` before updating the API.
SQLite adds columns at startup. Reinstall backend dependencies, rebuild the container and update any
environment variables that override the new defaults.

```dotenv
WHISPER_MODEL=small
WHISPER_LIVE_MODEL=base
WHISPER_LANGUAGE=
WHISPER_LIVE_WINDOW_SECONDS=4
```

Both models support multiple languages. A blank language enables detection when the client selects
Auto. Choose the known language for short clips. Live recognition waits for a nonempty window with a
language probability of at least 0.70 when that score is available. It then holds that language for
the session. This can miss language switches within a conversation. English-only models such as
`small.en` reject explicit non-English requests. The language setting cannot make them multilingual.

## Turbo for local uploads

See the [paired upload benchmark](TURBO.md) before choosing a model. To try Turbo, install
`backend/requirements-ai.txt` alongside the regular backend requirements, merge the keys from
[turbo.env.example](turbo.env.example) into the backend environment and restart the backend.
Keep your existing database, storage and authentication settings. The two essential changes are
`WHISPER_MODEL=large-v3-turbo-int8` and `WHISPER_BEAM_SIZE=3`. Switching back to `small` and beam 5
restores the default upload profile. Live recognition continues to use `base`.

The alias downloads a pinned [CTranslate2 conversion](https://huggingface.co/Zoont/faster-whisper-large-v3-turbo-int8-ct2)
on first use and verifies the SHA-256 of the weights. Allow about 0.82 GB of disk for Turbo alone
and additional memory for inference and the live model. Turbo uses temperature zero without sampling retries.
For Docker, use the same model for the build and runtime. Run from the repository root.

```bash
docker build --build-arg INSTALL_AI=1 --build-arg WHISPER_MODEL=large-v3-turbo-int8 \
  --build-arg WHISPER_LIVE_MODEL=base -t audix-turbo ./backend
```

### Optional features for local uploads

All three options are disabled by default and are separate from the benchmark.

- **Recurring spelling errors**. Set `WHISPER_LEARN_FROM_EDITS=true` to reuse manual edits.
  The server reads up to 300 manually edited segments from the same owner's other completed
  recordings in the same language. A similar replacement must agree across at least two recordings
  in a matching adjacent-word context. Only one word below 0.65 probability may change per segment.
  The original remains available for review. Deleting examples affects future inference.
  The backend setting applies to every account. Learned text can appear in summaries, exports
  and calls to configured analysis providers. Review private names before enabling it.
- **Uncertain spans**. With `small` as primary, set `WHISPER_RETRY_UNCERTAIN=true` and
  `WHISPER_RETRY_MODEL=large-v3-turbo-int8` to load Turbo on demand. Both models may stay in RAM.
  The alternate model uses beam 3 and must reach 0.85 mean word probability plus pass the
  similarity, word count and protected-value checks. These confidence thresholds are experimental.
- **Stereo calls**. Use `AUDIO_SEPARATE_CHANNELS=true` only on servers receiving calls with
  one participant isolated on each channel. Each stereo channel gets its own recognition pass
  and speaker label, including during overlap. Retries are bounded per channel. Ordinary stereo
  can duplicate speech. Mono uses the regular pipeline.

## Reviewing a transcript

- Play segments marked **Check audio**. The local model's average word probability fell below 0.75.
  This heuristic is uncalibrated. Even a high score can contain mistakes.
- **Show original** displays the first recognition result when the text changes. Older rows have
  no historical source, so their current text becomes the baseline on first edit. The API keeps
  `original_text` as the working text for compatibility. Proofreading skips manual edits and rejects
  many changes involving numbers or English negations. Always check names, amounts and deadlines.
- A split after editing keeps the full original on the first half because offsets may have changed.
  Reprocessing replaces segments and speaker assignments. Export any edits you need to keep.
- Word-level speaker splits require timed words plus diarization turns. Without a configured pyannote
  model and authorized token, recordings use one speaker. Simultaneous speech can still be misassigned.
- Use **Save on this browser** for a reusable, account-specific list of up to 240 characters.
  The list stays in browser storage until forgotten or cleared. Avoid private terms on shared devices.
  `WHISPER_VOCABULARY` is a server-wide comma-separated list. Use only public terms there.
  Per-recording hints take precedence. Hints may be sent to configured transcription and proofreading services.

## Optional experiments

Change one variable per run. Keep a held-out set of recordings for final evaluation.

| Setting | Behavior |
|---|---|
| `WHISPER_RETRY_UNCERTAIN=true` | With a blank retry model, retry up to four local spans of 1–15 seconds and at least three words with mean probability below 0.70. Beam 8, no preceding context. Accept only one similar segment with the same word count, protected values and a mean improvement of at least 0.10. |
| `AUDIO_ADAPTIVE=true` | Probe the first 30 seconds. Skip dynamic leveling at mean volume ≥ −24 dBFS when preprocessing is enabled. Check recordings with loud introductions and quiet speakers. |
| `WHISPER_LIVE_WINDOW_SECONDS=8` | Process fewer windows on slow CPUs. The first live update takes longer. Valid range 2–12 seconds. Explicit WebSocket overrides still work. |

## Switching to large-v3 on a GPU host

Evaluate `large-v3` on a GPU if your audio includes difficult accents, multiple languages or
background noise. Compare it on the same clips before committing to the extra memory and compute.

### 1. Check the GPU and CUDA libraries

`faster-whisper` runs models with CTranslate2, which needs CUDA 12 and cuDNN 9. Transcription does
not need PyTorch.

```bash
nvidia-smi
python -c "import ctranslate2; print(ctranslate2.get_cuda_device_count())"
```

The second command must print `1` or more. If it prints `0`, install the CUDA runtime libraries:

```bash
pip install nvidia-cublas-cu12 nvidia-cudnn-cu12
```

On Windows, add the `nvidia/cublas/bin` and `nvidia/cudnn/bin` folders inside your Python
`site-packages` folder to `PATH`. On Linux, add the same folders to `LD_LIBRARY_PATH`, or use a
CUDA 12 base image, for example `nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04`.

### 2. Set the environment variables

In `.env` (or in your host environment):

```dotenv
WHISPER_MODEL=large-v3
WHISPER_LIVE_MODEL=small
WHISPER_DEVICE=cuda
WHISPER_COMPUTE_TYPE=float16
```

- `WHISPER_MODEL=large-v3` is the upload model.
- `WHISPER_LIVE_MODEL` stays smaller: use `small`, or keep `base`. Both models use the same
device. Do not set both roles to `large-v3` unless you have free VRAM: each role loads its own
copy of the weights (about 3 GB each at `float16`).
- `WHISPER_DEVICE=cuda` forces the GPU. `auto` also picks CUDA when the check above passes.
- `WHISPER_COMPUTE_TYPE=float16` is the accurate GPU mode. On CUDA, `int8` is changed to
  `float16` automatically. On a 4 GB GPU, use `int8_float16` to use less VRAM with a small
  accuracy cost.
- Keep `WHISPER_BEAM_SIZE=5`; it works well on a GPU.

### 3. Expected resources for large-v3

These values are expected values, not measurements on this CPU-only laptop.

| Resource | `distil-large-v3` (previous default) | `large-v3` |
|---|---|---|
| Parameters | ~756M | ~1.55B |
| Model download | ~1.5 GB | ~3.1 GB |
| GPU VRAM at `float16` | — | ~4 GB (weights plus working memory); use a GPU with 6 GB or more |
| GPU VRAM at `int8_float16` | — | ~2.5 GB; fits a 4 GB GPU |
| CPU RAM at `int8` | ~1 GB | ~3 GB; not for an 8 GB laptop |
| CPU speed (i5-1235U) | RTF ~1.3 | expect about 2 times slower than `distil-large-v3` |
| GPU speed | — | much faster than real time (RTF well below 0.1 on a recent NVIDIA GPU) |

RTF is processing time divided by audio length. Lower is faster.

### 4. Restart and check

1. Restart the backend. On startup `warmup_models()` downloads `large-v3` the first time (~3.1 GB)
   and loads both models.
2. Open `http://127.0.0.1:8000/api/health`; it must return `200`.
3. Score `large-v3` on your own clips:

   ```bash
   cd backend
   python scripts/eval_wer.py --data-dir ../my_clips --models large-v3 --device cuda --compute-type float16
   ```

4. Upload one real recording and compare its transcript with the same recording from
   `distil-large-v3`.

If the backend reports a CUDA or cuDNN error, the CUDA libraries are missing or not on the library
path. To return to the CPU setup, set `WHISPER_MODEL=distil-large-v3`, `WHISPER_DEVICE=cpu` and
`WHISPER_COMPUTE_TYPE=int8`.

## CPU verification on read English

The first eight clips in ID order from the [LibriSpeech clean validation subset](https://huggingface.co/datasets/hf-internal-testing/librispeech_asr_dummy)
cover one reader, 86.345 seconds and 200 reference words. IDs run from 1272-128104-0000 through
1272-128104-0007. These results do not establish accuracy on meetings or other languages.

| Run | Model | Window | Word errors | WER | RTF |
|---|---|---|---|---|---|
| Original live | `base.en` | 4 s | 31/200 | 15.5% | — |
| Updated live | `base` | 4 s | 22/200 | 11.0% | 0.741 |
| Longer live window | `base` | 8 s | 19/200 | 9.5% | 0.506 |
| Updated upload | `small` | Full file | 16/200 | 8.0% | 1.064 |

All runs used CPU int8, two inference threads, faster-whisper 1.2.1 and CTranslate2 4.9.5.
Live runs used beam 1, 1.2 seconds of overlap and unfiltered 16 kHz mono PCM. Original live used
the engine from `fe547a4` with English-only recognition. Updated runs used auto-detection.
The same Unicode scorer was applied with strict number formatting. The original live timing
overlapped another job and is excluded from speed comparisons. The upload used beam 5 with default
preprocessing. No custom prompt, proofreading or optional retry was used.

Four seconds remains the interactive default to reduce waiting for the first caption. Try eight
seconds when throughput is more important. The difference on a small sample can be sensitive to
one utterance. A separate four-second digital silence test produced zero words in both updated modes.

## Historical English results

These measurements used earlier models, scoring and preprocessing. Rerun the same recordings with
the current evaluator before comparing configurations.

Test set: 1 public-domain speech clip (JFK) + 5 text-to-speech clips, each also mixed with background
noise. The set is small, so treat the numbers as direction, not a guarantee.

| Model | Clean audio | Noisy audio |
|---|---|---|
| `base` (multilingual) | ~0% WER | 10.8% WER |
| `small.en` | ~0% WER | **6.9% WER** |

Second check with the earlier English default (3 English TTS clips, each also mixed with pink noise: 6 files,
152 words, beam 5, `int8`, CPU):

| Model | WER | RTF (CPU) |
|---|---|---|
| `small.en` | 2.6% | 0.56 |
| `distil-large-v3` | 2.6% | 1.79 |

Both models made the same two substitutions in one clip (`ten thirty` -> `10.30`). On the 13.3 s real
meeting clip they also returned the same words: `small.en` took 3.8 s and `distil-large-v3` took
17.4 s (beam 5, CPU, model load excluded). The larger model has more headroom on harder audio
(accents, background noise, long meetings), but short clean clips do not show a gap.

Nine-clip benchmark (`286` words, `131.92 s` audio across clean, noisy, phone-band, fast, long, and unprompted domain-term clips with `--normalize-numbers --show-cer`):

| Model (mode, beam) | WER | CER | RTF (CPU) |
|---|---|---|---|
| `small.en` (`upload`, beam 5) | **2.8%** (`8/286`) | **0.6%** | **0.291** (`38.38 s`) |
| `distil-large-v3` (`upload`, beam 5) | 8.7% (`25/286`) | 1.8% | 1.124 (`148.29 s`) |
| `base.en` (`live`, beam 1) | 8.0% (`23/286`) | 2.1% | 0.401 (`52.87 s`) |
| `small.en` (`live`, beam 1) | 3.8% (`11/286`) | 1.0% | 1.310 (`172.86 s`) |

`distil-large-v3` stayed at `0.0%–3.2%` WER on standard/noisy clips (`clean_zira`, `fast_david`, `phone_band`, `sample_e2e`), while unprompted `domain_terms.wav` triggered `12` insertion tokens (`105.6%` WER) compared with `small.en` (`22.2%` WER). On CPU, `small.en` runs ~3.9× faster (`0.291` vs `1.124` RTF), while `base.en` stays well under `1.0` RTF (`0.401`) for live windows.

Speed on the development laptop (Intel i5-1235U, 7.7 GB RAM, no GPU, `int8`):

| Task | Result |
|---|---|
| Upload transcription, 13.3 s real clip with `distil-large-v3` | 17.4 s (RTF 1.31) |
| Upload transcription, 73 s recording with `small.en` | 18.5 s (~4× real time) |
| Live WebSocket windows with `base.en` | keeps up at ~2.85× real time |
| Model load time (warmup) | ~11 s for `distil-large-v3`, ~3 s for `small.en` |

The 73 s real live recording also shows the accuracy gain in words, not only WER: the old `base`
model wrote "box AI" and "the sentence"; `small.en` wrote "VoxAI" and "this sentence".

Live transcription has one known trade-off: a word can be lost at a window boundary when it falls
mostly inside the overlap. The saved recording is processed again with the upload model when you stop.

## Running the benchmark yourself

Use a folder containing one audio file and matching UTF-8 reference per clip, for example
`meeting.wav` and `meeting.txt`. Use an empty file only for verified silence. A missing reference
skips the clip. Keep private audio and reports outside the repository.

```bash
cd backend
python scripts/eval_wer.py --data-dir /path/to/clips --models settings --mode both --show-cer --report /tmp/metrics.json
WHISPER_LIVE_WINDOW_SECONDS=8 python scripts/eval_wer.py --data-dir /path/to/clips --mode live
```

The report includes filenames and per-clip metrics without transcript contents. WER counts substitutions,
deletions and insertions divided by reference words. CER uses normalized characters. With no reference
words the score is the number of insertions, following jiwer 4. Silence insertions are also reported
separately. Unicode letters and combining marks are retained. Use CER for scripts without spaces.
`--normalize-numbers` handles English number words and percentages. Also run strict scoring to catch
changes to numeric formatting. RTF divides inference time by audio duration. Below 1 means decoding
kept up on average. Model initialization can affect the first clip. This excludes network time,
speaker analysis and downstream LLM work.

Upload mode uses the production audio filter and optional retry. Live mode converts to PCM without
upload filtering and runs overlapping windows. Use `--prompt` for domain vocabulary. The benchmark
does not infer titles, speaker names or folders. Score the final app transcript separately when using
diarization and proofreading.

For release decisions, reserve at least an hour of consented recordings covering the target languages,
accents, interruptions, code switching, background noise and silence. Keep speakers disjoint across
tuning and test sets. Report WER and CER by language, exact matches on critical terms and numbers,
false speech on silence, speaker attribution errors and live latency on the deployment hardware.
