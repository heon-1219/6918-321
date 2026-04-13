"""주문 관리 모듈.

이 모듈은 Alpaca 주문 생성, 취소, 상태 확인 로직을 캡슐화합니다.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Dict, List, Optional

from .client import AlpacaClient


class OrderManager:
    """Alpaca 주문 관리 클래스."""

    def __init__(self, client: AlpacaClient):
        self.client = client

    def _post_request(self, path: str, data: Dict[str, str]) -> Dict[str, str]:
        """POST 요청을 보냅니다."""
        url = f"{self.client.config.base_url}/v2/{path.lstrip('/')}"
        headers = {
            "APCA-API-KEY-ID": self.client.config.api_key_id,
            "APCA-API-SECRET-KEY": self.client.config.api_secret_key,
            "Content-Type": "application/json",
        }

        json_data = json.dumps(data).encode("utf-8")
        request = urllib.request.Request(url, data=json_data, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(request) as response:
                payload = response.read().decode("utf-8")
                return json.loads(payload)
        except urllib.error.HTTPError as exc:
            content = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"Alpaca 주문 실패: {exc.code} {exc.reason} - {content}")

    def submit_market_order(self, symbol: str, qty: int, side: str) -> Dict[str, str]:
        """시장가 주문을 생성합니다."""
        order_data = {
            "symbol": symbol,
            "qty": str(qty),
            "side": side,
            "type": "market",
            "time_in_force": "day",
        }
        return self._post_request("orders", order_data)

    def submit_limit_order(self, symbol: str, qty: int, side: str, limit_price: float) -> Dict[str, str]:
        """지정가 주문을 생성합니다."""
        order_data = {
            "symbol": symbol,
            "qty": str(qty),
            "side": side,
            "type": "limit",
            "time_in_force": "day",
            "limit_price": str(limit_price),
        }
        return self._post_request("orders", order_data)

    def cancel_order(self, order_id: str) -> bool:
        """주문을 취소합니다."""
        url = f"{self.client.config.base_url}/v2/orders/{order_id}"
        headers = {
            "APCA-API-KEY-ID": self.client.config.api_key_id,
            "APCA-API-SECRET-KEY": self.client.config.api_secret_key,
        }

        request = urllib.request.Request(url, headers=headers, method="DELETE")
        try:
            with urllib.request.urlopen(request) as response:
                return response.status == 204
        except urllib.error.HTTPError:
            return False

    def get_positions(self) -> List[Dict[str, str]]:
        """현재 포지션 목록을 조회합니다."""
        return self.client._request("positions")

    def get_account_info(self) -> Dict[str, str]:
        """계좌 정보를 조회합니다."""
        return self.client._request("account")
