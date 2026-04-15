"""팩터 모멘텀 전략 모듈."""

from __future__ import annotations

import pandas as pd

from alpaca_quant.factors import combine_factors, momentum_score, pbr_score
from alpaca_quant.factors.combiner import select_top_n


class FactorMomentumStrategy:
    """모멘텀과 밸류 팩터를 결합하는 전략 클래스."""

    def __init__(self, top_n: int = 10, lookback_days: int = 126):
        self.top_n = top_n
        self.lookback_days = lookback_days

    def generate_scores(self, prices: pd.DataFrame, fundamentals: pd.DataFrame) -> pd.Series:
        momentum = momentum_score(prices, lookback_days=self.lookback_days)
        pbr = pbr_score(fundamentals[["price", "book_value_per_share"]])["pbr_score"]
        return combine_factors(momentum, pbr)

    def select_universe(self, scores: pd.Series) -> pd.Index:
        return select_top_n(scores, self.top_n)
