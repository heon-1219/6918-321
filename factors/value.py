"""밸류 팩터 계산 모듈.

이 모듈은 PBR을 이용해 밸류 점수를 계산합니다.
"""

from __future__ import annotations

import pandas as pd


def pbr_score(fundamentals: pd.DataFrame) -> pd.DataFrame:
    """PBR 점수를 계산합니다.

    Args:
        fundamentals: 종목별로 최소 `price`와 `book_value_per_share`를 포함하는 DataFrame.

    Returns:
        원본 인덱스를 유지하면서 `pbr`과 `pbr_score` 컬럼을 추가한 DataFrame.
        `pbr_score`는 낮은 PBR에 대해 높은 점수를 부여합니다.
    """
    required_columns = {"price", "book_value_per_share"}
    if not required_columns.issubset(fundamentals.columns):
        missing = required_columns - set(fundamentals.columns)
        raise ValueError(f"fundamentals에 누락된 컬럼이 있습니다: {', '.join(sorted(missing))}")

    df = fundamentals.copy()
    df["pbr"] = df["price"] / df["book_value_per_share"]
    df["pbr_score"] = None

    valid = df["pbr"].replace([float("inf"), -float("inf")], pd.NA).notna()
    df.loc[valid, "pbr_score"] = 1.0 / df.loc[valid, "pbr"]
    df["pbr_score"] = df["pbr_score"].astype(float)
    return df[["pbr", "pbr_score"]]
