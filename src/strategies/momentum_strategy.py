"""S&P500 팩터 모멘텀 전략을 구현하는 모듈.

이 파일은 전략 신호 생성, 포트폴리오 구성, 리밸런싱 규칙을 정의합니다.
"""

import pandas as pd


class MomentumStrategy:
    """모멘텀 기반 전략 클래스."""

    def __init__(self, lookback_months: int = 12, top_n: int = 10):
        self.lookback_months = lookback_months
        self.top_n = top_n

    def generate_signals(self, price_data: pd.DataFrame) -> pd.DataFrame:
        """전략 매수/매도 신호를 생성합니다."""
        # TODO: 신호 생성 로직 구현
        return pd.DataFrame()
