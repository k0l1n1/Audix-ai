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
more accurate than `distil-large-v3`, but it needs ~3 GB disk and about twice the RAM (1.55B
parameters), so use it only on a GPU host. Lighter CPU options: `small.en` and `base.en`.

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
python scripts/eval_wer.py --data-dir ../my_clips --models distil-large-v3,small.en
# or score the model configured in .env:
python scripts/eval_wer.py --data-dir ../my_clips --models settings
```

The script prints WER per file (with substitutions, deletions and insertions) and the total per model.
Add difficult audio to the folder: accents, fast speech, background noise, multiple speakers. Keep
the folder with the results whenever you change a model or decoding setting.

## Improving accuracy next

1. Grow the test set to at least 30–60 minutes of your real conversations.
2. If you have a GPU, evaluate `large-v3` (slightly more accurate, needs ~3 GB disk and 2× RAM) with the same script.
3. Use a hosted speech API (`WHISPER_PROVIDER=openai`) if you want stronger accuracy without GPU cost.
4. For live use, compare `WHISPER_LIVE_MODEL=small.en` on a GPU machine; on CPU it does not keep up.
