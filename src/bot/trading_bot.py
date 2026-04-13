"""실시간 또는 자동화 실행용 트레이딩 봇 모듈.

이 파일은 전략과 백테스터를 연결하여, 실제 실행 환경에서
포트폴리오를 운영하는 역할을 가집니다.
"""

from src.strategies.momentum_strategy import MomentumStrategy
from src.backtest.backtester import Backtester


class TradingBot:
    """전략을 실행하고 결과를 관리하는 봇 클래스."""

    def __init__(self):
        self.strategy = MomentumStrategy()
        self.backtester = Backtester()

    def execute(self):
        """봇 실행 진입점 함수."""
        # TODO: 데이터 로드, 신호 생성, 백테스트 실행 순서 구현
        pass
