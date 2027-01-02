"""Threshold calibration for duplicate detection on a labelled pair dataset.

Dataset: JSONL lines ``{"a": "...", "b": "...", "label": 1|0, "note": "..."}`` where
label 1 = same article/topic (duplicate), 0 = different. The report lists precision,
recall and F1 for each layer over a grid of thresholds and the best F1 operating point,
next to the currently configured value — no default is assumed to be universally right.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from src.core.config import DedupSettings
from src.deduplication.fingerprint import hamming, simhash64, title_similarity
from src.utils.fileio import iter_jsonl
from src.utils.text import normalize_for_match, normalize_title


def _prf(scores: list[float], labels: list[int], threshold: float, *, higher_is_dup: bool = True) -> dict:
    tp = fp = fn = tn = 0
    for score, label in zip(scores, labels, strict=True):
        predicted = score >= threshold if higher_is_dup else score <= threshold
        if predicted and label:
            tp += 1
        elif predicted and not label:
            fp += 1
        elif not predicted and label:
            fn += 1
        else:
            tn += 1
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"threshold": round(threshold, 4), "precision": round(precision, 3), "recall": round(recall, 3),
            "f1": round(f1, 3), "tp": tp, "fp": fp, "fn": fn, "tn": tn}


def _best(scores, labels, grid, *, higher_is_dup=True) -> dict:
    results = [_prf(scores, labels, t, higher_is_dup=higher_is_dup) for t in grid]
    return max(results, key=lambda r: (r["f1"], r["precision"]))


def _best_zero_fp(scores, labels, grid, *, higher_is_dup=True) -> dict | None:
    """Conservative operating point: highest recall with no false duplicate."""
    results = [r for r in (_prf(scores, labels, t, higher_is_dup=higher_is_dup) for t in grid) if r["fp"] == 0]
    return max(results, key=lambda r: (r["recall"], -r["threshold"] if higher_is_dup else r["threshold"])) \
        if results else None


def calibrate(dataset: Path, settings: DedupSettings) -> dict[str, Any]:
    pairs = [p for p in iter_jsonl(dataset) if "a" in p and "b" in p and "label" in p]
    if not pairs:
        raise ValueError(f"Không có cặp dữ liệu hợp lệ trong {dataset}")
    labels = [int(p["label"]) for p in pairs]
    titles = [title_similarity(normalize_title(p["a"]), normalize_title(p["b"])) for p in pairs]
    docs = [normalize_for_match(t) for p in pairs for t in (p["a"], p["b"])]
    matrix = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True).fit_transform(docs)
    cosines = [float(cosine_similarity(matrix[2 * i], matrix[2 * i + 1])[0, 0]) for i in range(len(pairs))]
    distances = [float(hamming(simhash64(p["a"]), simhash64(p["b"]))) for p in pairs]

    report: dict[str, Any] = {"pairs": len(pairs), "positives": sum(labels), "layers": {}}
    layers = [
        ("title_fuzzy_threshold", titles, [x / 1.0 for x in range(60, 100, 2)], True,
         settings.title_fuzzy_threshold),
        ("cosine_duplicate_threshold", cosines, [x / 100 for x in range(20, 96, 2)], True,
         settings.cosine_duplicate_threshold),
        ("simhash_max_distance", distances, [float(x) for x in range(25)], False,
         float(settings.simhash_max_distance)),
    ]
    for name, scores, grid, higher, current in layers:
        report["layers"][name] = {
            "current": _prf(scores, labels, current, higher_is_dup=higher),
            "best": _best(scores, labels, grid, higher_is_dup=higher),
            "best_zero_false_positive": _best_zero_fp(scores, labels, grid, higher_is_dup=higher),
        }
    errors = []
    for pair, label, t, c in zip(pairs, labels, titles, cosines, strict=True):
        predicted = t >= settings.title_fuzzy_threshold or c >= settings.cosine_duplicate_threshold
        if predicted != bool(label):
            errors.append({"a": pair["a"][:90], "b": pair["b"][:90], "label": label,
                           "title_fuzzy": round(t, 1), "cosine": round(c, 3)})
    report["misclassified_with_current_settings"] = errors[:20]
    return report
