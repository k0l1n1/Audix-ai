# VoxAI — Accuracy and speed (English)

VoxAI uses local faster-whisper models for English. Accuracy is measured with **word error rate (WER)**:
the percentage of words that differ from a reference transcript after lowercasing and removing punctuation.

## Models and roles

| Role | Default model | Why |
|---|---|---|
| Uploaded files | `distil-large-v3` | Most accurate English model that fits 8 GB RAM (~1.5 GB disk, ~1 GB RAM at int8); English-only distilled large-v3; beam search (5), context carried across segments, VAD split at 500 ms pauses |
| Live microphone windows | `base.en` | Fast enough for 4 s windows with 0.7 s overlap on CPU; greedy decoding (beam 1), no previous-text context |

English-only checkpoints (`.en`, `distil-*`) always run as English, even if the client asks for
auto-detect. `WHISPER_LANGUAGE` defaults to `en`.

You can change both models with `WHISPER_MODEL` and `WHISPER_LIVE_MODEL`. `large-v3` is slightly
more accurate than `distil-large-v3`, but it has 1.55B parameters and needs a CUDA GPU to run at
useful speed. See [Switching to large-v3 on a GPU host](#switching-to-large-v3-on-a-gpu-host).
Lighter CPU options: `small.en` and `base.en`.

## Switching to large-v3 on a GPU host

`large-v3` is the most accurate Whisper model available. It is slightly more accurate for English
than `distil-large-v3`, and it needs a CUDA GPU. This is a configuration change only: no code
change is needed.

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
WHISPER_LIVE_MODEL=small.en
WHISPER_DEVICE=cuda
WHISPER_COMPUTE_TYPE=float16
```

- `WHISPER_MODEL=large-v3` is the upload model.
- `WHISPER_LIVE_MODEL` stays smaller: use `small.en`, or keep `base.en`. Both models use the same
device. Do not set both roles to `large-v3` unless you have free VRAM: each role loads its own
copy of the weights (about 3 GB each at `float16`).
- `WHISPER_DEVICE=cuda` forces the GPU. `auto` also picks CUDA when the check above passes.
- `WHISPER_COMPUTE_TYPE=float16` is the accurate GPU mode. On CUDA, `int8` is changed to
  `float16` automatically. On a 4 GB GPU, use `int8_float16` to use less VRAM with a small
  accuracy cost.
- Keep `WHISPER_BEAM_SIZE=5`; it works well on a GPU.

### 3. Expected resources for large-v3

These values are expected values, not measurements on this CPU-only laptop.

| Resource | `distil-large-v3` (default) | `large-v3` |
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

## Measured results

Test set: 1 public-domain speech clip (JFK) + 5 text-to-speech clips, each also mixed with background
noise. The set is small, so treat the numbers as direction, not a guarantee.

| Model | Clean audio | Noisy audio |
|---|---|---|
| `base` (multilingual) | ~0% WER | 10.8% WER |
| `small.en` | ~0% WER | **6.9% WER** |

Second check with the new default (3 English TTS clips, each also mixed with pink noise: 6 files,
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
mostly inside the overlap. The saved recording is processed again with `distil-large-v3` when you stop.

## Running the benchmark yourself

Put audio clips and one reference transcript per clip in a folder:

```
my_clips/
  meeting_1.wav
  meeting_1.txt   # the correct text of meeting_1.wav
  call_noisy.mp3
  call_noisy.txt
```

Run from `backend/`:

```bash
python scripts/eval_wer.py --data-dir ../my_clips --models distil-large-v3,small.en --mode both --normalize-numbers --show-cer
# or score the model configured in .env:
python scripts/eval_wer.py --data-dir ../my_clips --models settings
```

Key flags: `--mode {upload,live,both}` (benchmark full-file upload vs chunked live sliding windows),
`--prompt "..."` (test vocabulary hints), `--normalize-numbers` (`12%` ↔ `12 percent`), and
`--show-cer` (character error rate alongside WER and RTF).

The script prints WER per file (with substitutions, deletions and insertions) and the total per model.
Add difficult audio to the folder: accents, fast speech, background noise, multiple speakers. Keep
the folder with the results whenever you change a model or decoding setting.

## Improving accuracy next

1. Grow the test set to at least 30–60 minutes of your real conversations.
2. If you have a GPU, switch to `large-v3` (see [above](#switching-to-large-v3-on-a-gpu-host)) and score it with the same script.
3. Use a hosted speech API (`WHISPER_PROVIDER=openai`) if you want stronger accuracy without GPU cost.
4. For live use, compare `WHISPER_LIVE_MODEL=small.en` on a GPU machine; on CPU it does not keep up.
