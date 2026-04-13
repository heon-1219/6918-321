"""팩터 결합 및 종목 선별 모듈.

이 모듈은 여러 팩터 점수를 합산하여 최종 순위를 만들고,
상위 N개 종목을 선택하는 기능을 제공합니다.
"""

from __future__ import annotations

import pandas as pd


def _normalize_score(scores: pd.Series) -> pd.Series:
    """0~1 범위로 점수를 정규화합니다."""
    if scores.empty:
        return scores
    min_val = scores.min()
    max_val = scores.max()
    if max_val == min_val:
        return pd.Series(1.0, index=scores.index)
    return (scores - min_val) / (max_val - min_val)


def _normalize_symbols(series: pd.Series) -> pd.Series:
    """티커 인덱스를 문자열로 정규화합니다."""
    cleaned = series.copy()
    cleaned.index = [
        str(idx[0]).strip() if isinstance(idx, tuple) and len(idx) > 0 else str(idx).strip()
        for idx in cleaned.index
    ]
    return cleaned


def combine_factors(
    momentum_scores: pd.Series,
    pbr_scores: pd.Series,
    momentum_weight: float = 1.0,
    pbr_weight: float = 1.0,
) -> pd.Series:
    """두 팩터 점수를 정규화하여 합산한 최종 점수를 반환합니다.

    Args:
        momentum_scores: 모멘텀 점수 시리즈.
        pbr_scores: PBR 점수 시리즈.
        momentum_weight: 모멘텀 점수의 가중치.
        pbr_weight: PBR 점수의 가중치.

    Returns:
        종목 인덱스를 유지하는 합산 점수 시리즈.
    """
    momentum_scores = _normalize_symbols(momentum_scores)
    pbr_scores = _normalize_symbols(pbr_scores)
    combined = pd.DataFrame(
        {
            "momentum": momentum_scores,
            "pbr": pbr_scores,
        }
    )
    combined = combined.dropna(how="all")
    combined["momentum_norm"] = _normalize_score(combined["momentum"])
    combined["pbr_norm"] = _normalize_score(combined["pbr"])
    combined["momentum_norm"] = combined["momentum_norm"].fillna(0.0)
    combined["pbr_norm"] = combined["pbr_norm"].fillna(0.0)
    combined["combined_score"] = (
        combined["momentum_norm"] * momentum_weight
        + combined["pbr_norm"] * pbr_weight
    )
    return combined["combined_score"].sort_values(ascending=False)


def select_top_n(combined_scores: pd.Series, n: int = 10) -> pd.Index:
    """상위 N개 종목 심볼을 선택합니다."""
    return combined_scores.nlargest(n).index
