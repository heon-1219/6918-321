"""백테스트 엔진을 제공하는 모듈.

이 파일은 전략 신호를 입력 받아 거래 성과를 시뮬레이션하고,
성과 지표를 계산합니다.
"""

import pandas as pd


class Backtester:
    """전략 검증을 위한 백테스트 클래스."""

    def __init__(self, initial_cash: float = 1_000_000):
        self.initial_cash = initial_cash

    def run(self, signals: pd.DataFrame, prices: pd.DataFrame) -> pd.DataFrame:
        """신호에 따라 백테스트를 실행합니다."""
        # TODO: 백테스트 계산 로직 구현
        return pd.DataFrame()
