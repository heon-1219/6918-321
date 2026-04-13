"""Alpaca API 클라이언트 모듈.

이 모듈은 Alpaca REST API와 통신하여 자산 조회와
거래 가능 여부 확인을 지원합니다.
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional


class AlpacaConfig:
    """Alpaca API 설정을 캡슐화합니다."""

    def __init__(
        self,
        api_key_id: str,
        api_secret_key: str,
        base_url: str = "https://paper-api.alpaca.markets",
    ) -> None:
        self.api_key_id = api_key_id
        self.api_secret_key = api_secret_key
        self.base_url = base_url.rstrip("/")

    @classmethod
    def from_env(cls) -> "AlpacaConfig":
        return cls(
            api_key_id=os.getenv("APCA_API_KEY_ID", ""),
            api_secret_key=os.getenv("APCA_API_SECRET_KEY", ""),
            base_url=os.getenv("APCA_API_BASE_URL", "https://paper-api.alpaca.markets"),
        )

    def validate(self) -> None:
        if not self.api_key_id or not self.api_secret_key:
            raise ValueError("APCA_API_KEY_ID와 APCA_API_SECRET_KEY 환경 변수를 설정해야 합니다.")


class AlpacaClient:
    """Alpaca REST API 클라이언트."""

    def __init__(self, config: AlpacaConfig) -> None:
        config.validate()
        self.config = config

    def _request(self, path: str, params: Optional[Dict[str, str]] = None) -> Any:
        url = f"{self.config.base_url}/v2/{path.lstrip('/')}"
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"

        headers = {
            "APCA-API-KEY-ID": self.config.api_key_id,
            "APCA-API-SECRET-KEY": self.config.api_secret_key,
            "Content-Type": "application/json",
        }

        request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(request) as response:
                payload = response.read().decode("utf-8")
                return json.loads(payload)
        except urllib.error.HTTPError as exc:
            content = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"Alpaca API 요청 실패: {exc.code} {exc.reason} - {content}")
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Alpaca API 연결 실패: {exc.reason}")

    def get_assets(
        self,
        status: str = "active",
        asset_class: str = "us_equity",
        exchange: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        params: Dict[str, str] = {"status": status, "asset_class": asset_class}
        if exchange:
            params["exchange"] = exchange
        return self._request("assets", params=params)

    def get_symbols(
        self,
        status: str = "active",
        asset_class: str = "us_equity",
        tradable_only: bool = True,
        exchange: Optional[str] = None,
    ) -> List[str]:
        assets = self.get_assets(status=status, asset_class=asset_class, exchange=exchange)
        symbols: List[str] = []
        for asset in assets:
            if tradable_only and not asset.get("tradable", False):
                continue
            symbol = asset.get("symbol")
            if symbol:
                symbols.append(symbol)
        return symbols

    def get_asset(self, symbol: str) -> Dict[str, Any]:
        return self._request(f"assets/{urllib.parse.quote(symbol)}")

    def is_asset_tradable(self, symbol: str) -> bool:
        asset = self.get_asset(symbol)
        return bool(asset.get("tradable", False))

    def get_account(self) -> Dict[str, Any]:
        """계좌 정보를 조회합니다."""
        return self._request("account")

    def filter_tradable_symbols(self, symbols: List[str]) -> List[str]:
        tradable: List[str] = []
        for symbol in symbols:
            try:
                if self.is_asset_tradable(symbol):
                    tradable.append(symbol)
            except RuntimeError:
                continue
        return tradable
