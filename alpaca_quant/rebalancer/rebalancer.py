"""리밸런싱 로직 모듈."""

from __future__ import annotations

import pandas as pd


def get_month_end_dates(prices: pd.DataFrame) -> pd.DatetimeIndex:
    if not isinstance(prices.index, pd.DatetimeIndex):
        raise ValueError("prices.index는 DatetimeIndex여야 합니다.")
    return prices.resample("M").last().index


def monthly_rebalance(score_history: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    if not isinstance(score_history.index, pd.DatetimeIndex):
        raise ValueError("score_history.index는 DatetimeIndex여야 합니다.")

    month_ends = get_month_end_dates(score_history)
    portfolios = []

    for date in month_ends:
        if date not in score_history.index:
            earlier_dates = score_history.index[score_history.index <= date]
            if earlier_dates.empty:
                continue
            date = earlier_dates[-1]

        top_symbols = score_history.loc[date].nlargest(n).index
        positions = pd.Series(0.0, index=score_history.columns, name=date)
        positions.loc[top_symbols] = 1.0
        portfolios.append(positions)

    return pd.DataFrame(portfolios)
