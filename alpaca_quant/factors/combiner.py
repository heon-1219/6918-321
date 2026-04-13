"""팩터 점수를 결합하는 모듈."""

from __future__ import annotations

import pandas as pd


def _normalize(scores: pd.Series) -> pd.Series:
    if scores.empty:
        return scores
    min_val = scores.min()
    max_val = scores.max()
    if max_val == min_val:
        return pd.Series(1.0, index=scores.index)
    return (scores - min_val) / (max_val - min_val)


def combine_factors(
    momentum_scores: pd.Series,
    pbr_scores: pd.Series,
    momentum_weight: float = 1.0,
    pbr_weight: float = 1.0,
) -> pd.Series:
    combined = pd.DataFrame({"momentum": momentum_scores, "pbr": pbr_scores})
    combined = combined.dropna(how="all")
    combined["momentum_norm"] = _normalize(combined["momentum"])
    combined["pbr_norm"] = _normalize(combined["pbr"])
    combined["combined_score"] = (
        combined["momentum_norm"] * momentum_weight
        + combined["pbr_norm"] * pbr_weight
    )
    return combined["combined_score"].sort_values(ascending=False)


def select_top_n(combined_scores: pd.Series, n: int = 10) -> pd.Index:
    return combined_scores.nlargest(n).index
