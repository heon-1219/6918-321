"""실제 트레이딩 봇 모듈.

이 모듈은 전략을 실행하고 Alpaca로 실제 주문을 내는 봇입니다.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
import yfinance as yf

from alpaca_quant.core import AlpacaClient, AlpacaConfig, OrderManager, RiskManager, TradingExecutor
from alpaca_quant.factors import combine_factors, momentum_score, pbr_score
from alpaca_quant.strategies.factor_momentum import FactorMomentumStrategy
from alpaca_quant.universe import get_sp500_symbols


class TradingBot:
    """팩터 모멘텀 전략을 Alpaca로 실행하는 트레이딩 봇."""

    def __init__(self, config_path: str = None):
        self.config = AlpacaConfig.from_env()
        self.client = AlpacaClient(self.config)
        self.order_manager = OrderManager(self.client)
        self.risk_manager = RiskManager(max_position_size=0.1)
        self.executor = TradingExecutor(self.order_manager, self.risk_manager)
        self.strategy = FactorMomentumStrategy(top_n=10)

        self._setup_logging()

        self.price_data_path = Path("data/prices.csv")
        self.fundamentals_path = Path("data/fundamentals.csv")

    def _setup_logging(self) -> None:
        """로깅을 설정합니다."""
        logging.basicConfig(
            filename="logs/trading_bot.log",
            level=logging.INFO,
            format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        )
        self.logger = logging.getLogger(__name__)

    def _ensure_symbol_index(self, fundamentals: pd.DataFrame) -> pd.DataFrame:
        if "symbol" in fundamentals.columns:
            return fundamentals.set_index("symbol")
        return fundamentals

    def _download_price_data(self, symbols: List[str], period: str = "8mo") -> pd.DataFrame:
        self.logger.info("yfinance: 가격 데이터를 다운로드합니다.")
        data = yf.download(
            tickers=" ".join(symbols),
            period=period,
            interval="1d",
            auto_adjust=True,
            threads=True,
            group_by="ticker",
        )

        if isinstance(data.columns, pd.MultiIndex):
            if "Close" in data.columns.get_level_values(0):
                close = data["Close"]
            else:
                close = data.xs("Close", axis=1, level=1, drop_level=False)
        else:
            close = data

        if isinstance(close, pd.Series):
            close = close.to_frame()

        close.columns = [str(col) for col in close.columns]
        close = close.dropna(axis=1, how="all")
        return close

    def _download_fundamentals(self, symbols: List[str]) -> pd.DataFrame:
        self.logger.info("yfinance: 펀더멘털 데이터를 다운로드합니다.")
        rows = []
        for idx, symbol in enumerate(symbols, start=1):
            try:
                ticker = yf.Ticker(symbol)
                info = ticker.info
                price = info.get("previousClose") or info.get("currentPrice")
                book_value = info.get("bookValue")

                if price is None or book_value is None or book_value == 0:
                    continue

                rows.append({
                    "symbol": symbol,
                    "price": float(price),
                    "book_value_per_share": float(book_value),
                })
            except Exception:
                continue
            finally:
                if idx % 50 == 0:
                    self.logger.info("%d/%d 종목 펀더멘털 다운로드 완료", idx, len(symbols))
                time.sleep(0.1)

        fundamentals = pd.DataFrame(rows)
        if fundamentals.empty:
            raise RuntimeError("펀더멘털 데이터를 가져오지 못했습니다.")
        return self._ensure_symbol_index(fundamentals)

    def _save_data(self, prices: pd.DataFrame, fundamentals: pd.DataFrame) -> None:
        self.price_data_path.parent.mkdir(parents=True, exist_ok=True)
        self.fundamentals_path.parent.mkdir(parents=True, exist_ok=True)
        prices.to_csv(self.price_data_path)
        fundamentals.to_csv(self.fundamentals_path)

    def _fetch_latest_quotes(self, symbols: List[str]) -> Dict[str, float]:
        if not symbols:
            return {}

        self.logger.info("현재 가격을 조회합니다.")
        data = yf.download(
            tickers=" ".join(symbols),
            period="3d",
            interval="1d",
            auto_adjust=True,
            threads=True,
            group_by="ticker",
        )

        if isinstance(data.columns, pd.MultiIndex):
            close = data["Close"] if "Close" in data.columns.get_level_values(0) else data.xs("Close", axis=1, level=1, drop_level=False)
        else:
            close = data

        if isinstance(close, pd.Series):
            close = close.to_frame()

        close.columns = [str(col) for col in close.columns]
        latest = close.ffill().iloc[-1]
        return {symbol: float(latest[symbol]) for symbol in latest.index if pd.notna(latest[symbol])}

    def _account_equity(self, account_info: Dict[str, str]) -> float:
        for key in ["equity", "portfolio_value", "cash"]:
            value = account_info.get(key)
            if value is not None:
                try:
                    return float(value)
                except (TypeError, ValueError):
                    continue
        return 0.0

    def load_latest_data(self) -> tuple[pd.DataFrame, pd.DataFrame]:
        try:
            if self.price_data_path.exists() and self.fundamentals_path.exists():
                prices = pd.read_csv(self.price_data_path, parse_dates=["date"], index_col="date")
                fundamentals = pd.read_csv(self.fundamentals_path)
                fundamentals = self._ensure_symbol_index(fundamentals)
                self.logger.info("CSV 데이터 로드 완료")
                return prices, fundamentals
        except Exception as exc:
            self.logger.warning(f"CSV 데이터 로드 실패: {exc}")

        symbols = get_sp500_symbols()
        prices = self._download_price_data(symbols)
        fundamentals = self._download_fundamentals(symbols)
        self._save_data(prices, fundamentals)
        self.logger.info("실시간 데이터 로드 완료")
        return prices, fundamentals

    def generate_signals(self, prices: pd.DataFrame, fundamentals: pd.DataFrame) -> pd.Series:
        scores = self.strategy.generate_scores(prices, fundamentals)
        selected = self.strategy.select_universe(scores)
        self.logger.info(f"선택된 종목: {list(selected)}")
        return scores

    def calculate_target_positions(self, scores: pd.Series, top_n: int = 10) -> Dict[str, float]:
        selected_symbols = scores.nlargest(top_n).index
        return {symbol: 1.0 / top_n for symbol in selected_symbols}

    def execute_trading(self) -> List[Dict[str, str]]:
        try:
            account_info = self.order_manager.get_account_info()
            account_value = self._account_equity(account_info)

            prices, fundamentals = self.load_latest_data()
            scores = self.generate_signals(prices, fundamentals)
            target_positions = self.calculate_target_positions(scores)

            current_positions = self.order_manager.get_positions()
            quote_symbols = list({*target_positions.keys(), *[pos.get("symbol", "") for pos in current_positions]})
            current_prices = self._fetch_latest_quotes([symbol for symbol in quote_symbols if symbol])

            orders = self.executor.execute_rebalance(
                target_positions,
                current_positions,
                current_prices,
                account_value,
            )

            self.logger.info(f"트레이딩 실행 완료: {len(orders)}개 주문")
            return orders
        except Exception as e:
            self.logger.error(f"트레이딩 실행 실패: {e}")
            raise

    def emergency_stop(self) -> List[Dict[str, str]]:
        self.logger.warning("긴급 정지 실행")
        return self.executor.close_all_positions()

    def get_account_status(self) -> Dict[str, str]:
        return self.order_manager.get_account_info()
