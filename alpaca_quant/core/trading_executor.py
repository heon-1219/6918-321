"""실제 트레이딩 실행 모듈.

이 모듈은 전략 신호를 받아 실제 Alpaca 주문을 실행합니다.
"""

from __future__ import annotations

import logging
from typing import Dict, List

from alpaca_quant.core.order_manager import OrderManager
from alpaca_quant.core.risk_manager import RiskManager


class TradingExecutor:
    """전략 신호를 실제 주문으로 변환하는 클래스."""

    def __init__(self, order_manager: OrderManager, risk_manager: RiskManager):
        self.order_manager = order_manager
        self.risk_manager = risk_manager
        self.logger = logging.getLogger(__name__)

    def execute_rebalance(
        self,
        target_weights: Dict[str, float],
        current_positions: List[Dict[str, str]],
        current_prices: Dict[str, float],
        account_value: float,
    ) -> List[Dict[str, str]]:
        """타겟 포지션 가중치에 따라 리밸런싱 주문을 생성합니다."""
        if account_value <= 0:
            self.logger.error("계좌 가치가 0이하입니다. 주문을 실행할 수 없습니다.")
            return []

        current_qty: Dict[str, int] = {}
        current_value: Dict[str, float] = {}

        for position in current_positions:
            symbol = position.get("symbol", "")
            qty = int(float(position.get("qty", 0)))
            market_value = float(position.get("market_value", 0))
            if symbol:
                current_qty[symbol] = qty
                current_value[symbol] = market_value

        orders: List[Dict[str, str]] = []

        # 목표에 포함되지 않은 기존 보유 종목은 청산합니다.
        for symbol, qty in current_qty.items():
            if symbol not in target_weights and qty > 0:
                try:
                    order = self.order_manager.submit_market_order(symbol, qty, "sell")
                    orders.append(order)
                    self.logger.info(f"청산 주문: {symbol} sell {qty}")
                except RuntimeError as e:
                    self.logger.error(f"청산 실패: {symbol} - {e}")

        for symbol, target_weight in target_weights.items():
            if not self.risk_manager.check_position_limit(symbol, target_weight):
                self.logger.warning(f"리스크 제한 초과: {symbol} {target_weight}")
                continue

            price = current_prices.get(symbol)
            if price is None or price <= 0:
                self.logger.warning(f"현재 가격을 가져오지 못해 주문을 건너뜁니다: {symbol}")
                continue

            target_value = target_weight * account_value
            current_market_value = current_value.get(symbol, 0.0)
            value_diff = target_value - current_market_value
            qty_diff = int(abs(value_diff) // price)

            if qty_diff <= 0:
                continue

            side = "buy" if value_diff > 0 else "sell"
            if side == "sell":
                qty_diff = min(qty_diff, current_qty.get(symbol, 0))
                if qty_diff <= 0:
                    continue

            try:
                order = self.order_manager.submit_market_order(symbol, qty_diff, side)
                orders.append(order)
                self.logger.info(f"주문 실행: {symbol} {side} {qty_diff}")
            except RuntimeError as e:
                self.logger.error(f"주문 실패: {symbol} - {e}")

        return orders

    def get_current_portfolio(self) -> Dict[str, float]:
        """현재 포트폴리오 가중치를 조회합니다."""
        positions = self.order_manager.get_positions()
        portfolio: Dict[str, float] = {}
        total_value = sum(float(position.get("market_value", 0)) for position in positions)

        if total_value <= 0:
            return portfolio

        for position in positions:
            symbol = position.get("symbol", "")
            market_value = float(position.get("market_value", 0))
            if symbol and market_value > 0:
                portfolio[symbol] = market_value / total_value

        return portfolio

    def close_all_positions(self) -> List[Dict[str, str]]:
        """모든 포지션을 청산합니다."""
        orders: List[Dict[str, str]] = []
        positions = self.order_manager.get_positions()

        for position in positions:
            symbol = position.get("symbol", "")
            qty = int(float(position.get("qty", 0)))

            if qty > 0:
                try:
                    order = self.order_manager.submit_market_order(symbol, qty, "sell")
                    orders.append(order)
                    self.logger.info(f"청산 주문: {symbol} sell {qty}")
                except RuntimeError as e:
                    self.logger.error(f"청산 실패: {symbol} - {e}")

        return orders
