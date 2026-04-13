"""밸류 팩터를 계산하는 모듈."""

from __future__ import annotations

import pandas as pd


def pbr_score(fundamentals: pd.DataFrame) -> pd.DataFrame:
    """PBR 점수를 계산합니다."""
    required = {"price", "book_value_per_share"}
    if not required.issubset(fundamentals.columns):
        missing = required - set(fundamentals.columns)
        raise ValueError(f"필수 컬럼 누락: {sorted(missing)}")

    df = fundamentals.copy()
    df["pbr"] = df["price"] / df["book_value_per_share"]
    df["pbr_score"] = 1.0 / df["pbr"].replace([0, float("inf"), -float("inf")], pd.NA)
    df["pbr_score"] = df["pbr_score"].astype(float)
    return df[["pbr", "pbr_score"]]
