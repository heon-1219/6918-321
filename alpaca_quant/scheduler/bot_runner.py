"""봇 실행 스케줄러 모듈."""

from __future__ import annotations

import datetime
import logging
import time
from typing import Optional

from alpaca_quant.core.trading_bot import TradingBot


class BotRunner:
    """일정에 따라 트레이딩 봇을 실행하는 클래스."""

    def __init__(self, run_hour: int = 16, run_minute: int = 0):
        self.run_hour = run_hour
        self.run_minute = run_minute
        self.bot = TradingBot()
        self.logger = logging.getLogger(__name__)

    def _next_run_time(self) -> datetime.datetime:
        now = datetime.datetime.now()
        next_run = now.replace(hour=self.run_hour, minute=self.run_minute, second=0, microsecond=0)
        if next_run <= now:
            next_run += datetime.timedelta(days=1)
        return next_run

    def run_trading_cycle(self) -> None:
        """한 번의 트레이딩 사이클을 실행합니다."""
        try:
            self.logger.info("트레이딩 사이클 시작")
            orders = self.bot.execute_trading()
            self.logger.info(f"트레이딩 사이클 완료: {len(orders)}개 주문 실행")
        except Exception as e:
            self.logger.error(f"트레이딩 사이클 실패: {e}")

    def run_loop(self) -> None:
        """지정된 시간에 반복 실행합니다."""
        self.logger.info(f"봇 실행 시작: 매일 {self.run_hour:02d}:{self.run_minute:02d}")
        while True:
            next_run = self._next_run_time()
            wait_seconds = (next_run - datetime.datetime.now()).total_seconds()
            self.logger.info(f"다음 실행까지 {wait_seconds:.0f}초 대기")
            time.sleep(max(wait_seconds, 0))
            self.run_trading_cycle()

    def run_once(self) -> None:
        """한 번만 실행합니다."""
        self.run_trading_cycle()
