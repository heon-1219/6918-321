"""시장 상태 필터 모듈.

SPY 200일 이동평균선(MA200)을 기준으로 장세를 판단합니다.

판단 규칙:
    SPY 종가 > MA200  →  상승장 (BULL)  →  TOP 10 리밸런싱 진행
    SPY 종가 < MA200  →  하락장 (BEAR)  →  전량 매도 후 현금 보유

스케줄러 연동:
    rebalancer_scheduler.py 의 run_rebalance() 가 리밸런싱 실행 전
    MarketFilter.check_and_act() 를 호출하여 장세를 먼저 확인합니다.
    BEAR 이면 청산 후 False 를 반환 → 리밸런싱 건너뜀
    BULL 이면 True 반환 → 정상 리밸런싱 진행

사용 예:
    from alpaca_quant.core.market_filter import MarketFilter
    from alpaca_quant.core.trading_executor import AlpacaAPI

    api = AlpacaAPI.from_env()
    mf  = MarketFilter(api)

    if mf.check_and_act():
        # 상승장 → 리밸런싱 실행
        from alpaca_quant.core.trading_executor import run
        run()
    else:
        # 하락장 → 이미 청산 완료, 대기
        pass
"""

from __future__ import annotations

import logging
import time
from enum import Enum
from typing import Dict, List, Optional, Tuple

import pandas as pd
import yfinance as yf

logger = logging.getLogger(__name__)

# ── 파라미터 ──────────────────────────────────────────────────
MA_PERIOD = 200          # 이동평균 기간 (거래일)
SPY_LOOKBACK = "15mo"    # yfinance 다운로드 기간 (200일 확보용)


# ════════════════════════════════════════════════════════════
# 장세 상태 Enum
# ════════════════════════════════════════════════════════════

class MarketState(Enum):
    BULL = "BULL"   # SPY > MA200 → 상승장
    BEAR = "BEAR"   # SPY < MA200 → 하락장


# ════════════════════════════════════════════════════════════
# MarketFilter 클래스
# ════════════════════════════════════════════════════════════

class MarketFilter:
    """SPY 200일 이동평균 기반 장세 판단 및 포지션 관리 클래스.

    Args:
        api:       AlpacaAPI 인스턴스 (trading_executor.AlpacaAPI)
        ma_period: 이동평균 기간 (기본 200일)
    """

    def __init__(self, api, ma_period: int = MA_PERIOD) -> None:
        self.api = api
        self.ma_period = ma_period

    # ── SPY 데이터 ──────────────────────────────────────────

    def get_spy_status(self) -> Tuple[float, float, MarketState]:
        """SPY 현재가, MA200, 장세 상태를 반환합니다.

        Returns:
            (spy_price, ma200, MarketState)
        """
        raw = yf.download("SPY", period=SPY_LOOKBACK,
                          auto_adjust=True, progress=False)

        if isinstance(raw.columns, pd.MultiIndex):
            if "Close" in raw.columns.get_level_values(0):
                close = raw["Close"].iloc[:, 0]
            else:
                close = raw.iloc[:, 0]
        else:
            close = raw["Close"] if "Close" in raw.columns else raw.iloc[:, 0]

        close = close.squeeze().dropna()

        if len(close) < self.ma_period:
            raise RuntimeError(
                f"SPY 데이터 부족: {len(close)}일 "
                f"(MA{self.ma_period} 계산에 최소 {self.ma_period}일 필요)"
            )

        spy_price = float(close.iloc[-1])
        ma200 = float(close.rolling(self.ma_period).mean().iloc[-1])
        state = MarketState.BULL if spy_price > ma200 else MarketState.BEAR

        return spy_price, ma200, state

    def is_bull_market(self) -> bool:
        """상승장 여부를 반환합니다."""
        _, _, state = self.get_spy_status()
        return state == MarketState.BULL

    # ── 포지션 청산 ─────────────────────────────────────────

    def liquidate_all(self) -> List[Dict]:
        """보유 포지션을 전량 시장가 매도합니다.

        하락장 진입 시 호출됩니다.
        BRK-B → BRK/B 심볼 매핑을 자동 적용합니다.

        Returns:
            주문 결과 리스트 [{"symbol": ..., "status": ..., ...}]
        """
        SYMBOL_MAP = {"BRK-B": "BRK/B", "BRK-A": "BRK/A"}

        positions = self.api.get("/positions")
        if not positions:
            logger.info("[MarketFilter] 청산할 포지션 없음")
            return []

        results = []
        logger.info("[MarketFilter] 하락장 청산 시작 — %d 종목", len(positions))

        for p in positions:
            sym = p["symbol"]
            alpaca_sym = SYMBOL_MAP.get(sym, sym)
            qty = p["qty"]
            try:
                order = self.api.post("/orders", {
                    "symbol": alpaca_sym,
                    "qty": qty,
                    "side": "sell",
                    "type": "market",
                    "time_in_force": "day",
                })
                oid = order.get("id", "?")[:8]
                logger.info("[청산 ✓] %s  qty=%s  id=%s", sym, qty, oid)
                results.append({"symbol": sym, "status": "sold",
                                "qty": qty, "order_id": oid})
            except RuntimeError as e:
                logger.error("[청산 ✗] %s: %s", sym, e)
                results.append({"symbol": sym, "status": "failed", "error": str(e)})

        time.sleep(1)
        return results

    # ── 핵심 메서드 ─────────────────────────────────────────

    def check_and_act(self) -> bool:
        """장세를 확인하고 BEAR이면 전량 청산합니다.

        스케줄러가 리밸런싱 실행 전 반드시 호출합니다.

        Returns:
            True  → BULL (상승장), 리밸런싱 진행 가능
            False → BEAR (하락장), 전량 청산 완료 → 리밸런싱 건너뜀
        """
        spy_price, ma200, state = self.get_spy_status()
        gap_pct = (spy_price - ma200) / ma200 * 100

        logger.info(
            "[MarketFilter] SPY $%.2f  MA%d $%.2f  괴리 %+.2f%%  → %s",
            spy_price, self.ma_period, ma200, gap_pct, state.value,
        )
        print(
            f"\n[시장 상태] SPY ${spy_price:.2f}  |  "
            f"MA{self.ma_period} ${ma200:.2f}  |  "
            f"괴리 {gap_pct:+.2f}%  |  "
            f"{'📈 상승장 (BULL)' if state == MarketState.BULL else '📉 하락장 (BEAR)'}"
        )

        if state == MarketState.BEAR:
            logger.warning(
                "[MarketFilter] 하락장 감지 — 전량 매도 후 현금 보유"
            )
            print("  → 하락장: 전량 매도 실행")
            results = self.liquidate_all()
            sold = [r["symbol"] for r in results if r["status"] == "sold"]
            failed = [r["symbol"] for r in results if r["status"] == "failed"]
            if sold:
                logger.info("[MarketFilter] 청산 완료: %s", sold)
            if failed:
                logger.warning("[MarketFilter] 청산 실패: %s", failed)
            return False

        logger.info("[MarketFilter] 상승장 — 리밸런싱 진행")
        print("  → 상승장: 리밸런싱 진행")
        return True

    # ── 상태 요약 출력 ──────────────────────────────────────

    def print_status(self) -> None:
        """현재 SPY / MA200 상태를 콘솔에 출력합니다."""
        spy_price, ma200, state = self.get_spy_status()
        gap_pct = (spy_price - ma200) / ma200 * 100
        bar = "▲" * int(abs(gap_pct) / 0.5) if gap_pct > 0 else "▼" * int(abs(gap_pct) / 0.5)

        print()
        print("┌─────────────────────────────────────────────┐")
        print(f"  SPY 현재가   : ${spy_price:.2f}")
        print(f"  MA{self.ma_period}         : ${ma200:.2f}")
        print(f"  괴리율       : {gap_pct:+.2f}%  {bar[:20]}")
        print(f"  장세 판단    : {'📈 BULL (상승장)' if state == MarketState.BULL else '📉 BEAR (하락장)'}")
        print("└─────────────────────────────────────────────┘")
