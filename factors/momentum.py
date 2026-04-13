"""모멘텀 팩터 계산 모듈.

이 모듈은 S&P500 전략에서 사용할 6개월(약 126 거래일)
모멘텀 점수를 계산합니다.
"""

from __future__ import annotations

import pandas as pd


def momentum_score(prices: pd.DataFrame, lookback_days: int = 126) -> pd.Series:
    """6개월 모멘텀 점수를 계산합니다.

    Args:
        prices: 날짜를 인덱스로 하고 종목 심볼을 컬럼으로 가지는 종가 DataFrame.
        lookback_days: 모멘텀 기간을 거래일 기준으로 지정합니다.

    Returns:
        각 종목의 최신 모멘텀 점수를 포함하는 pandas Series.
        값이 클수록 최근 6개월 상승률이 높은 종목입니다.
    """
    if not isinstance(prices.index, pd.DatetimeIndex):
        raise ValueError("prices의 인덱스는 DatetimeIndex여야 합니다.")

    sorted_prices = prices.sort_index()
    # MultiIndex 또는 일반 Index에 튜플 원소가 있는 경우 모두 처리
    if isinstance(sorted_prices.columns, pd.MultiIndex) or any(
        isinstance(col, tuple) for col in sorted_prices.columns
    ):
        sorted_prices = sorted_prices.copy()
        sorted_prices.columns = [
            str(col[0]).strip() if isinstance(col, tuple) and len(col) > 0 else str(col).strip()
            for col in sorted_prices.columns
        ]

    momentum = sorted_prices.pct_change(periods=lookback_days)
    return momentum.iloc[-1].dropna().sort_values(ascending=False)
