# Local upload benchmark

The comparison uses the same audio and reference text for both profiles. Small uses beam 5.
Turbo uses beam 3 and temperature zero. Both use CPU int8 with automatic language detection,
standard upload preprocessing, no hints, and no optional second pass. This compares the complete
decoding profiles. It cannot isolate the effect of model size.

| Speech | Clips | Reference words | Small errors | Small WER | Turbo errors | Turbo WER |
|---|---:|---:|---:|---:|---:|---:|
| English, LibriSpeech | 8 | 200 | 16 | 8.0% | 11 | 5.5% |
| English, FLEURS | 2 | 48 | 7 | 14.6% | 6 | 12.5% |
| Hindi | 2 | 57 | 31 | 54.4% | 42 | 73.7% |
| Malayalam | 2 | 36 | 70 | 194.4% | 39 | 108.3% |
| Tamil | 2 | 41 | 25 | 61.0% | 18 | 43.9% |
| English, FLEURS with noise | 2 | 48 | 6 | 12.5% | 6 | 12.5% |
| **All clips** | 18 | 430 | 155 | 36.0% | 122 | 28.4% |

[Per-clip counts](turbo-results.csv) record substitutions, deletions and insertions.
WER is their sum divided by the number of reference words. Lower is better. Insertions can
raise WER above 100%. Word boundaries, spelling variants and number formats affect the result.

Of the 33 fewer total errors, 31 came from fewer Malayalam insertions. Both profiles
missed every Malayalam reference word under automatic language detection. Hindi regressed
with Turbo on automatic detection. Select Hindi explicitly when known, review Malayalam
manually and keep the default model on hosts with tight CPU budgets.

## Scope

These are 16 distinct readings plus two noisy copies. Eight clips share a single reader.
Two samples per FLEURS language cannot estimate language-wide performance. The pooled result
depends heavily on this particular language mix. The test excludes live windows, meetings,
code-switching, speaker attribution, history-based edits and call channel separation.
Check a separate set of representative recordings before deploying. Include names, numbers,
background conversations and natural interruptions. Measure latency on your own hardware.
The shared CPU was slower than playback with Turbo and thread counts changed across runs.

## Reproduce the comparison

Use one audio file and a matching UTF-8 text file per clip, with the same filename stem.
The source recordings are available from the dataset publishers.

- [LibriSpeech clean validation subset](https://huggingface.co/datasets/hf-internal-testing/librispeech_asr_dummy)
  by Panayotov et al., clips `1272-128104-0000` through `1272-128104-0007`.
- [Google FLEURS](https://huggingface.co/datasets/google/fleurs) by Conneau et al.,
  validation recordings in the order used for the CSV, with the supplied transcriptions.
  The numbered English noise copies reuse the same English references.

| Locale | File 0 | File 1 |
|---|---|---|
| en_us | 10010138729160973689.wav | 10035998729701048400.wav |
| hi_in | 10003386135529782184.wav | 10028896103651079035.wav |
| ml_in | 10132261924607763748.wav | 10150508008933154143.wav |
| ta_in | 10105741974673023255.wav | 10229295588311841863.wav |

To create the two synthetic noise clips, read the English PCM16 samples as float64
arrays in PCM units. For file index `i` and samples `x`, use the following NumPy expression
for nominal 10 dB SNR. Keep the sample rate and channel count unchanged.

```python
noise = np.random.default_rng(77 + i).normal(size=len(x)) * np.sqrt(np.mean(x*x) / 10)
mixed = (x + noise).clip(-32768, 32767).astype("<i2")
```

Run from `backend` with the AI dependencies installed and default settings. This run used
faster-whisper 1.2.1 and CTranslate2 4.9.5. Number normalization was off.

```bash
python scripts/eval_wer.py --data-dir ../clips --models small --beam-size 5 --device cpu --report small.json --show-cer
python scripts/eval_wer.py --data-dir ../clips --models large-v3-turbo-int8 --beam-size 3 --device cpu --report turbo.json --show-cer
```

An interrupted evaluation leaves completed rows in `<report>.partial.jsonl`.
Copy that file before reusing the same report path. A successful run writes the full JSON
report and removes the partial file. Both include filenames and metrics, with no transcript text.
See [setup and optional features](ACCURACY.md#turbo-for-local-uploads).

## When the spoken language is known

These follow-up runs set the language explicitly after observing the automatic results.
They use the same six clips, so they are exploratory. Set the spoken language on upload
or run the Turbo command above with the matching language folder and environment variable.
Each row contains two clips.

| Language setting | Turbo auto WER | Turbo explicit WER | Explicit errors |
|---|---:|---:|---:|
| `WHISPER_LANGUAGE=hi` | 73.7% | 40.4% | 23/57 |
| `WHISPER_LANGUAGE=ml` | 108.3% | 91.7% | 33/36 |
| `WHISPER_LANGUAGE=ta` | 43.9% | 36.6% | 15/41 |
