from collections import Counter
import importlib.util
import math
import re
import statistics

import jiwer
from sacrebleu.metrics import BLEU, CHRF, TER

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)
_NON_ALNUM_SPACE_RE = re.compile(r"[^\w\s]", re.UNICODE)

_CHRF_METRIC = CHRF(word_order=2)
_TER_METRIC = TER()


def is_comet_available() -> bool:
    return importlib.util.find_spec("comet") is not None


def _bleu_tokenizer_for_language(language_name: str | None) -> str:
    lowered = (language_name or "").strip().lower()
    if lowered in {"japanese", "ja", "chinese", "zh", "korean", "ko"}:
        return "char"
    return "intl"


def compute_translation_metrics(
    hypothesis: str,
    reference: str,
    *,
    target_language: str | None = None,
) -> dict[str, float | None]:
    hyp = (hypothesis or "").strip()
    ref = (reference or "").strip()

    if not hyp or not ref:
        return {
            "bleu": 0.0,
            "chrf": 0.0,
            "ter": 100.0 if ref else 0.0,
            "semantic_similarity": 0.0,
            "comet": None,
        }

    tokenizer = _bleu_tokenizer_for_language(target_language)
    bleu_metric = BLEU(effective_order=True, tokenize=tokenizer)
    bleu = round(float(bleu_metric.sentence_score(hyp, [ref]).score), 2)
    chrf = round(float(_CHRF_METRIC.sentence_score(hyp, [ref]).score), 2)
    ter = round(float(_TER_METRIC.sentence_score(hyp, [ref]).score), 2)
    similarity = round(compute_lexical_char_cosine(hyp, ref), 4)

    return {
        "bleu": bleu,
        "chrf": chrf,
        "ter": ter,
        "semantic_similarity": similarity,
        "comet": None,  # Requires compatible neural COMET model checkpoint
    }


def compute_lexical_char_cosine(text_a: str, text_b: str) -> float:
    """
    Computes cosine similarity in [0.0, 1.0] over combined word tokens and
    character 3-grams within the target language. Explicitly measures surface
    lexical/character overlap rather than neural cross-lingual semantics.
    """
    norm_a = re.sub(r"\s+", " ", (text_a or "").strip().lower())
    norm_b = re.sub(r"\s+", " ", (text_b or "").strip().lower())
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b:
        return 1.0

    def extract_features(txt: str) -> Counter[str]:
        feats: Counter[str] = Counter()
        for tok in _TOKEN_RE.findall(txt):
            feats[f"w:{tok}"] += 2.0
        padded = f" {txt} "
        for idx in range(max(0, len(padded) - 2)):
            feats[f"c:{padded[idx : idx + 3]}"] += 1.0
        return feats

    vec_a = extract_features(norm_a)
    vec_b = extract_features(norm_b)
    common = set(vec_a.keys()) & set(vec_b.keys())
    dot = sum(vec_a[k] * vec_b[k] for k in common)
    norm = math.sqrt(sum(v * v for v in vec_a.values())) * math.sqrt(
        sum(v * v for v in vec_b.values())
    )
    if norm == 0:
        return 0.0
    return min(1.0, max(0.0, dot / norm))


def _normalize_asr_text(text: str) -> str:
    cleaned = _NON_ALNUM_SPACE_RE.sub(" ", (text or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def compute_stt_metrics(hypothesis: str, reference: str) -> dict[str, float]:
    ref_norm = _normalize_asr_text(reference)
    hyp_norm = _normalize_asr_text(hypothesis)

    if not ref_norm:
        return {"wer": 0.0 if not hyp_norm else 1.0, "cer": 0.0 if not hyp_norm else 1.0}

    if not hyp_norm:
        return {"wer": 1.0, "cer": 1.0}

    wer = round(float(jiwer.wer(ref_norm, hyp_norm)), 4)
    cer = round(float(jiwer.cer(ref_norm, hyp_norm)), 4)
    return {"wer": wer, "cer": cer}


def compute_latency_stats(latencies_ms: list[float]) -> dict[str, float | None]:
    clean = sorted(float(v) for v in latencies_ms if v is not None)
    if not clean:
        return {
            "avg_ms": None,
            "median_ms": None,
            "p95_ms": None,
            "min_ms": None,
            "max_ms": None,
        }

    p95_idx = min(len(clean) - 1, max(0, math.ceil(0.95 * len(clean)) - 1))
    return {
        "avg_ms": round(sum(clean) / len(clean), 2),
        "median_ms": round(statistics.median(clean), 2),
        "p95_ms": round(clean[p95_idx], 2),
        "min_ms": round(clean[0], 2),
        "max_ms": round(clean[-1], 2),
    }


def is_valid_mp3_bytes(raw_bytes: bytes) -> bool:
    if not raw_bytes or len(raw_bytes) < 64:
        return False
    if raw_bytes[:3] == b"ID3":
        return True
    # Raw MPEG audio frame sync (11 set bits: 0xFF followed by >= 0xE0)
    return raw_bytes[0] == 0xFF and (raw_bytes[1] & 0xE0) == 0xE0
