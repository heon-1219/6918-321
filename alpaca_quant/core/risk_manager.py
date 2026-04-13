"""리스크 관리 모듈.

이 모듈은 포트폴리오와 주문에 대한 리스크 규칙을 검증합니다.
"""

from __future__ import annotations

from typing import Dict


class RiskManager:
    """리스크 규칙을 적용하는 클래스."""

    def __init__(self, max_position_size: float = 0.1):
        self.max_position_size = max_position_size

    def check_position_limit(self, symbol: str, target_weight: float) -> bool:
        """종목 별 포지션 한도를 검토합니다."""
        return target_weight <= self.max_position_size

    def assess_portfolio(self, positions: Dict[str, float]) -> bool:
        """전체 포트폴리오 리스크를 평가합니다."""
        total_risk = sum(positions.values())
        return total_risk <= 1.0
