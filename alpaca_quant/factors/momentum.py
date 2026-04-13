"""모멘텀 팩터를 계산하는 모듈."""

from __future__ import annotations

import pandas as pd


def momentum_score(prices: pd.DataFrame, lookback_days: int = 126) -> pd.Series:
    """6개월 모멘텀 점수를 계산합니다."""
    if not isinstance(prices.index, pd.DatetimeIndex):
        raise ValueError("prices.index는 DatetimeIndex여야 합니다.")

    sorted_prices = prices.sort_index()
    momentum = sorted_prices.pct_change(periods=lookback_days)
    return momentum.iloc[-1].sort_values(ascending=False)
