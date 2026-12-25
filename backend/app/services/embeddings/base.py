"""Embedding provider interface and vector helpers."""
from __future__ import annotations

import json
import math
import os
import platform
import threading
from abc import ABC, abstractmethod
from pathlib import Path

import httpx

from app.core.http import get_http_client


def _onnx_model_candidates() -> tuple[str, ...]:
    arch = platform.machine().lower()
    if arch in {"arm64", "aarch64"}:
        return (
            "onnx/model_quantized.onnx",
            "onnx/model_qint8_arm64.onnx",
            "onnx/model_O4.onnx",
            "onnx/model.onnx",
            "model_quantized.onnx",
            "model.onnx",
        )
    return (
        "onnx/model_quantized.onnx",
        "onnx/model_quint8_avx2.onnx",
        "onnx/model_qint8_avx2.onnx",
        "onnx/model_O4.onnx",
        "onnx/model.onnx",
        "model_quantized.onnx",
        "model.onnx",
    )


ONNX_MODEL_CANDIDATES = _onnx_model_candidates()


class EmbeddingError(RuntimeError):
    pass


class EmbeddingProvider(ABC):
    name: str = "base"

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        ...


class OpenAIEmbeddingProvider(EmbeddingProvider):
    name = "openai"

    def __init__(self, api_key: str, base_url: str, model: str, dimensions: int = 1536) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.dimensions = dimensions

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), 64):
            batch = texts[start : start + 64]
            payload: dict[str, object] = {"model": self.model, "input": batch}
            if self.model.startswith("text-embedding-3"):
                payload["dimensions"] = self.dimensions
            try:
                response = get_http_client().post(
                    f"{self.base_url}/embeddings",
                    headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                    json=payload,
                    timeout=120,
                )
            except httpx.HTTPError as exc:
                raise EmbeddingError(f"Embedding request failed: {exc}") from exc
            if response.status_code >= 300:
                raise EmbeddingError(f"Embedding error {response.status_code}: {response.text[:200]}")
            data = response.json().get("data", [])
            data.sort(key=lambda item: item.get("index", 0))
            vectors.extend([float(x) for x in item["embedding"]] for item in data)
        return vectors


class SentenceTransformerEmbeddingProvider(EmbeddingProvider):
    name = "sentence_transformers"

    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self._model = None

    def _load(self):
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer  # type: ignore
            except ImportError as exc:
                raise EmbeddingError("sentence-transformers is not installed.") from exc
            self._model = SentenceTransformer(self.model_name)
        return self._model

    def embed(self, texts: list[str]) -> list[list[float]]:
        model = self._load()
        vectors = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return [[float(x) for x in vector] for vector in vectors]


def _read_pooling_mode(config_path: Path | None, model_name: str) -> str:
    if config_path is not None and config_path.is_file():
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
            if data.get("pooling_mode_cls_token") and not data.get("pooling_mode_mean_tokens"):
                return "cls"
            if data.get("pooling_mode_mean_tokens"):
                return "mean"
        except (OSError, ValueError):
            pass
    if "bge-" in model_name.lower():
        return "cls"
    return "mean"


def _resolve_local_onnx_files(model_name: str) -> tuple[str, str, str] | None:
    """Locate ONNX weights + tokenizer locally without hitting the network."""
    local_dir = Path(model_name)
    if local_dir.is_dir():
        tok = local_dir / "tokenizer.json"
        if not tok.is_file():
            return None
        for rel in ONNX_MODEL_CANDIDATES:
            candidate = local_dir / rel
            if candidate.is_file():
                pooling = _read_pooling_mode(local_dir / "1_Pooling" / "config.json", model_name)
                return str(candidate), str(tok), pooling
        return None

    try:
        from huggingface_hub import hf_hub_download  # type: ignore
    except ImportError:
        return None

    try:
        tok_path = hf_hub_download(repo_id=model_name, filename="tokenizer.json", local_files_only=True)
    except Exception:  # noqa: BLE001
        return None

    onnx_path: str | None = None
    for rel in ONNX_MODEL_CANDIDATES:
        try:
            onnx_path = hf_hub_download(repo_id=model_name, filename=rel, local_files_only=True)
            break
        except Exception:  # noqa: BLE001
            continue
    if onnx_path is None:
        return None

    pooling_cfg: Path | None = None
    try:
        pooling_cfg = Path(hf_hub_download(repo_id=model_name, filename="1_Pooling/config.json", local_files_only=True))
    except Exception:  # noqa: BLE001
        pass
    return onnx_path, tok_path, _read_pooling_mode(pooling_cfg, model_name)


def has_cached_onnx_model(model_name: str) -> bool:
    """Return True when the ONNX embedding model and tokenizer are already present locally."""
    return _resolve_local_onnx_files(model_name) is not None


def _configure_tokenizer(tok_path: str, *, max_length: int = 512):
    """Load and configure a HuggingFace Tokenizer across tokenizers 0.x and 1.0+."""
    from tokenizers import Tokenizer  # type: ignore

    tokenizer = Tokenizer.from_file(tok_path)
    compile_fn = getattr(tokenizer, "compile", None)
    if callable(compile_fn):
        # tokenizers >= 1.0 splits editable Tokenizer config from CompiledTokenizer execution.
        probe = compile_fn()
        pad_id = _lookup_pad_id(probe)
        if hasattr(tokenizer, "enable_truncation"):
            tokenizer.enable_truncation(max_length=max_length)
        if hasattr(tokenizer, "enable_padding"):
            tokenizer.enable_padding(pad_id=pad_id, pad_token="[PAD]")
        return compile_fn()

    pad_id = _lookup_pad_id(tokenizer)
    if hasattr(tokenizer, "enable_truncation"):
        tokenizer.enable_truncation(max_length=max_length)
    if hasattr(tokenizer, "enable_padding"):
        tokenizer.enable_padding(pad_id=pad_id, pad_token="[PAD]")
    return tokenizer


def _lookup_pad_id(tokenizer: object) -> int:
    token_to_id = getattr(tokenizer, "token_to_id", None)
    if callable(token_to_id):
        pad = token_to_id("[PAD]")
        if pad is not None:
            return int(pad)
    get_vocab = getattr(tokenizer, "get_vocab", None)
    if callable(get_vocab):
        vocab = get_vocab()
        if isinstance(vocab, dict) and vocab.get("[PAD]") is not None:
            return int(vocab["[PAD]"])
    return 0


class OnnxEmbeddingProvider(EmbeddingProvider):
    """Lightweight local CPU embeddings via onnxruntime + tokenizers (no PyTorch required)."""

    name = "onnx"

    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self._session = None
        self._tokenizer = None
        self._input_names: set[str] = set()
        self._pooling = "mean"
        self._lock = threading.Lock()

    def _download_onnx_files(self) -> tuple[str, str, str]:
        local = _resolve_local_onnx_files(self.model_name)
        if local is not None:
            return local
        if Path(self.model_name).is_dir():
            raise EmbeddingError(f"ONNX model or tokenizer.json not found in {self.model_name}")
        try:
            from huggingface_hub import hf_hub_download  # type: ignore
        except ImportError as exc:
            raise EmbeddingError("huggingface_hub is required for ONNX embeddings.") from exc

        try:
            tok_path = hf_hub_download(repo_id=self.model_name, filename="tokenizer.json")
        except Exception as exc:  # noqa: BLE001
            raise EmbeddingError(f"Could not download tokenizer for {self.model_name}: {exc}") from exc

        onnx_path: str | None = None
        last_exc: Exception | None = None
        for rel in ONNX_MODEL_CANDIDATES:
            try:
                onnx_path = hf_hub_download(repo_id=self.model_name, filename=rel)
                break
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
        if onnx_path is None:
            raise EmbeddingError(f"Could not download ONNX weights for {self.model_name}: {last_exc}")

        pooling_cfg: Path | None = None
        try:
            pooling_cfg = Path(hf_hub_download(repo_id=self.model_name, filename="1_Pooling/config.json"))
        except Exception:  # noqa: BLE001
            pass
        return onnx_path, tok_path, _read_pooling_mode(pooling_cfg, self.model_name)

    def _load(self):
        with self._lock:
            if self._session is None:
                try:
                    import onnxruntime as ort  # type: ignore
                    import tokenizers  # noqa: F401 - type: ignore
                except ImportError as exc:
                    raise EmbeddingError("onnxruntime and tokenizers are required for ONNX embeddings.") from exc

                onnx_path, tok_path, pooling = self._download_onnx_files()
                tokenizer = _configure_tokenizer(tok_path, max_length=512)

                sess_opts = ort.SessionOptions()
                sess_opts.intra_op_num_threads = min(4, max(1, os.cpu_count() or 2))
                session = ort.InferenceSession(onnx_path, sess_options=sess_opts, providers=["CPUExecutionProvider"])

                self._input_names = {inp.name for inp in session.get_inputs()}
                self._pooling = pooling
                self._tokenizer = tokenizer
                self._session = session
            return self._session, self._tokenizer

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        import numpy as np  # type: ignore

        session, tokenizer = self._load()
        vectors: list[list[float]] = []
        for start in range(0, len(texts), 32):
            batch = texts[start : start + 32]
            encodings = tokenizer.encode_batch(batch)
            input_ids = np.array([enc.ids for enc in encodings], dtype=np.int64)
            attention_mask = np.array([enc.attention_mask for enc in encodings], dtype=np.int64)

            feed: dict[str, object] = {"input_ids": input_ids}
            if "attention_mask" in self._input_names:
                feed["attention_mask"] = attention_mask
            if "token_type_ids" in self._input_names:
                feed["token_type_ids"] = np.zeros_like(input_ids)

            out = np.asarray(session.run(None, feed)[0], dtype=np.float32)
            if out.ndim == 2:
                pooled = out
            elif self._pooling == "cls":
                pooled = out[:, 0, :]
            else:
                mask = attention_mask[..., None].astype(np.float32)
                counts = np.clip(mask.sum(axis=1), 1e-9, None)
                pooled = (out * mask).sum(axis=1) / counts

            norms = np.linalg.norm(pooled, axis=1, keepdims=True)
            normalized = pooled / np.clip(norms, 1e-12, None)
            vectors.extend([float(v) for v in row] for row in normalized)
        return vectors


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)
