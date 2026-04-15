"""리밸런싱 로직을 제공하는 모듈.

이 모듈은 월말마다 포트폴리오를 자동으로 재구성하는 기능을 제공합니다.
"""

from __future__ import annotations

import pandas as pd


def get_month_end_dates(prices: pd.DataFrame) -> pd.DatetimeIndex:
    """가격 데이터에서 월말 날짜를 추출합니다."""
    if not isinstance(prices.index, pd.DatetimeIndex):
        raise ValueError("prices.index는 DatetimeIndex여야 합니다.")

    return prices.resample("M").last().index


def monthly_rebalance(
    score_history: pd.DataFrame,
    n: int = 10,
) -> pd.DataFrame:
    """월말마다 상위 N개 종목으로 포트폴리오를 재구성합니다.

    Args:
        score_history: 날짜를 인덱스로 하고 종목을 컬럼으로 가지는 점수 DataFrame.
        n: 월말마다 선택할 상위 종목 개수.

    Returns:
        월말 리밸런싱 시점에서 각 종목의 포지션(1 또는 0)으로 구성된 DataFrame.
        인덱스는 월말 날짜입니다.
    """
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
        positions = pd.Series(
            0,
            index=score_history.columns,
            name=date,
            dtype=float,
        )
        positions.loc[top_symbols] = 1.0
        portfolios.append(positions)

    if not portfolios:
        return pd.DataFrame(columns=score_history.columns)

    return pd.DataFrame(portfolios)
