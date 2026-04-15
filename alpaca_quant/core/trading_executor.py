"""팩터 기반 자동 리밸런싱 트레이딩 실행기.

실행 흐름:
  1. alpaca_quant/.env 에서 Alpaca 키 로드
  2. yfinance에서 가격 + 펀더멘털 수집 → 모멘텀 + PBR 팩터 점수 계산
  3. TOP 10 종목 선별
  4. 현재 보유 포지션 확인
  5. 탈락 종목 전량 매도 → 신규 종목 notional 기반 소수점 매수
  6. 주문 결과 + 포지션 로그 출력

사용법:
    cd ~/Desktop/6918-321
    PYTHONPATH=. python3 alpaca_quant/core/trading_executor.py
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
import yfinance as yf
from dotenv import load_dotenv

# ── 프로젝트 루트 경로 설정 ──────────────────────────────────
ROOT_DIR = Path(__file__).resolve().parent.parent.parent
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from factors import combine_factors, momentum_score, pbr_score, select_top_n
from universe.sp500 import get_sp500_symbols

# ── 로깅 ────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# ── 파라미터 ──────────────────────────────────────────────────
TOP_N = 10
TOTAL_CAPITAL = 800.0       # 총 투자 금액 ($)
ALLOC_PER_STOCK = TOTAL_CAPITAL / TOP_N   # 종목당 배분 ($80)

# yfinance 심볼 → Alpaca 심볼 변환 테이블
# yfinance는 BRK-B, Alpaca는 BRK/B 처럼 표기가 다른 경우 여기에 추가
SYMBOL_MAP: Dict[str, str] = {
    "BRK-B": "BRK/B",
    "BRK-A": "BRK/A",
}


def _to_alpaca_symbol(symbol: str) -> str:
    """yfinance 심볼을 Alpaca 주문용 심볼로 변환합니다."""
    return SYMBOL_MAP.get(symbol, symbol)


# ════════════════════════════════════════════════════════════
# Alpaca REST API 헬퍼
# ════════════════════════════════════════════════════════════

class AlpacaAPI:
    """Alpaca REST API 호출 헬퍼 (base_url은 /v2 포함된 값 그대로 사용)."""

    def __init__(self, key_id: str, secret_key: str, base_url: str) -> None:
        self.key_id = key_id
        self.secret_key = secret_key
        self.base = base_url.rstrip("/")

    @classmethod
    def from_env(cls, env_path: Path = ENV_PATH) -> "AlpacaAPI":
        load_dotenv(env_path)
        key_id = os.environ.get("APCA_API_KEY_ID", "")
        secret = os.environ.get("APCA_API_SECRET_KEY", "")
        base = os.environ.get("APCA_API_BASE_URL", "https://paper-api.alpaca.markets/v2")
        if not key_id or not secret:
            raise RuntimeError(f".env 파일에 API 키가 없습니다: {env_path}")
        return cls(key_id, secret, base)

    def _headers(self) -> Dict[str, str]:
        return {
            "APCA-API-KEY-ID": self.key_id,
            "APCA-API-SECRET-KEY": self.secret_key,
            "Content-Type": "application/json",
        }

    def get(self, path: str) -> any:
        url = f"{self.base}/{path.lstrip('/')}"
        req = urllib.request.Request(url, headers=self._headers())
        try:
            with urllib.request.urlopen(req) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"GET /{path} 실패 {e.code}: {body}")

    def post(self, path: str, body: Dict) -> Dict:
        url = f"{self.base}/{path.lstrip('/')}"
        data = json.dumps(body).encode()
        req = urllib.request.Request(url, data=data, headers=self._headers(), method="POST")
        try:
            with urllib.request.urlopen(req) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"POST /{path} 실패 {e.code}: {body}")


# ════════════════════════════════════════════════════════════
# 팩터 점수 계산 → TOP 10 선별
# ════════════════════════════════════════════════════════════

def _download_prices(symbols: List[str]) -> pd.DataFrame:
    """최근 7개월 종가 다운로드."""
    logger.info("가격 데이터 다운로드 중 (%d 종목)...", len(symbols))
    data = yf.download(
        tickers=" ".join(symbols),
        period="7mo",
        interval="1d",
        auto_adjust=True,
        threads=True,
    )
    if isinstance(data.columns, pd.MultiIndex):
        if "Close" in data.columns.get_level_values(0):
            close = data["Close"]
        elif "Close" in data.columns.get_level_values(1):
            close = data.xs("Close", axis=1, level=1)
        else:
            close = data
    else:
        close = data[["Close"]] if "Close" in data.columns else data

    if isinstance(close, pd.Series):
        close = close.to_frame()

    close.columns = [
        str(c[0]).strip() if isinstance(c, tuple) else str(c).strip()
        for c in close.columns
    ]
    return close


def _fetch_fundamentals(symbols: List[str]) -> pd.DataFrame:
    """yfinance에서 현재 시점 PBR 펀더멘털 수집."""
    logger.info("펀더멘털 수집 중 (수 분 소요)...")
    rows = []
    failed = 0
    for i, sym in enumerate(symbols, 1):
        try:
            info = yf.Ticker(sym).info
            price = info.get("previousClose") or info.get("currentPrice")
            bv = info.get("bookValue")
            if price and bv and bv > 0:
                rows.append({"symbol": sym, "price": float(price),
                             "book_value_per_share": float(bv)})
        except Exception:
            failed += 1
        finally:
            if i % 50 == 0:
                logger.info("펀더멘털 %d/%d 처리 중...", i, len(symbols))
            time.sleep(0.05)
    logger.info("펀더멘털 수집 완료: %d 종목, 실패: %d", len(rows), failed)
    return pd.DataFrame(rows).set_index("symbol")


def get_top_n_symbols(n: int = TOP_N) -> List[str]:
    """팩터 점수 기준 상위 N개 종목을 반환합니다."""
    symbols = get_sp500_symbols()
    logger.info("S&P500 심볼: %d 종목", len(symbols))

    prices = _download_prices(symbols)
    fund_df = _fetch_fundamentals(symbols)

    m_score = momentum_score(prices)
    p_score = pbr_score(fund_df)["pbr_score"]
    combined = combine_factors(m_score, p_score)
    top = list(select_top_n(combined, n=n))

    logger.info("TOP %d: %s", n, top)
    return top


# ════════════════════════════════════════════════════════════
# 포지션 출력
# ════════════════════════════════════════════════════════════

def print_positions(positions: List[Dict]) -> None:
    if not positions:
        print("  보유 포지션 없음")
        return
    print(f"  {'심볼':<8} {'수량':>10} {'평균단가':>12} {'현재가':>12} "
          f"{'평가손익':>12} {'수익률':>8}")
    print("  " + "-" * 66)
    for p in positions:
        print(
            f"  {p['symbol']:<8}"
            f" {float(p['qty']):>10.4f}"
            f" ${float(p['avg_entry_price']):>10.2f}"
            f" ${float(p['current_price']):>10.2f}"
            f" ${float(p['unrealized_pl']):>10.2f}"
            f" {float(p['unrealized_plpc'])*100:>7.2f}%"
        )


# ════════════════════════════════════════════════════════════
# 리밸런싱 실행
# ════════════════════════════════════════════════════════════

def execute_rebalance(
    api: AlpacaAPI,
    target_symbols: List[str],
    alloc_per_stock: float = ALLOC_PER_STOCK,
) -> None:
    """탈락 종목 매도 → 신규 종목 소수점 매수.

    매수 방식: notional (달러 금액 지정) → Alpaca가 소수점 주수로 자동 변환
    매도 방식: qty (보유 전량, 소수점 포함)
    """
    positions = api.get("/positions")
    current: Dict[str, Dict] = {p["symbol"]: p for p in positions}
    current_set = set(current.keys())
    target_set = set(target_symbols)

    to_sell = sorted(current_set - target_set)
    to_buy  = sorted(target_set - current_set)
    to_hold = sorted(current_set & target_set)

    print()
    print("=" * 62)
    print(f"  리밸런싱  │  종목당 ${alloc_per_stock:.2f}  │  소수점 매매 (notional)")
    print("=" * 62)
    print(f"  유지 {len(to_hold):2d}개: {to_hold or '없음'}")
    print(f"  매도 {len(to_sell):2d}개: {to_sell or '없음'}")
    print(f"  매수 {len(to_buy):2d}개: {to_buy or '없음'}")
    print("-" * 62)

    sell_ok, sell_fail = [], []
    buy_ok,  buy_fail  = [], []

    # ── 1. 매도: 탈락 종목 전량 청산 ───────────────────────
    for sym in to_sell:
        alpaca_sym = _to_alpaca_symbol(sym)
        qty_str = current[sym]["qty"]
        try:
            order = api.post("/orders", {
                "symbol": alpaca_sym,
                "qty": qty_str,
                "side": "sell",
                "type": "market",
                "time_in_force": "day",
            })
            oid = order.get("id", "?")[:8]
            mapped = f" → {alpaca_sym}" if alpaca_sym != sym else ""
            logger.info("[매도] %s%s  qty=%.6f  id=%s", sym, mapped, float(qty_str), oid)
            print(f"  [매도 ✓] {sym:<8}{(' → ' + alpaca_sym) if alpaca_sym != sym else '':<12}  qty={float(qty_str):.6f}  id={oid}")
            sell_ok.append(sym)
        except RuntimeError as e:
            logger.error("[매도 실패] %s  %s", sym, e)
            print(f"  [매도 ✗] {sym:<8}  오류: {e}")
            sell_fail.append(sym)

    if to_sell:
        time.sleep(1)   # 매도 주문 제출 후 짧은 대기

    # ── 2. 매수: 신규 종목 notional 소수점 매수 ────────────
    for sym in to_buy:
        alpaca_sym = _to_alpaca_symbol(sym)
        try:
            order = api.post("/orders", {
                "symbol": alpaca_sym,
                "notional": f"{alloc_per_stock:.2f}",
                "side": "buy",
                "type": "market",
                "time_in_force": "day",
            })
            oid = order.get("id", "?")[:8]
            mapped = f" → {alpaca_sym}" if alpaca_sym != sym else ""
            logger.info("[매수] %s%s  notional=$%.2f  id=%s", sym, mapped, alloc_per_stock, oid)
            print(f"  [매수 ✓] {sym:<8}{(' → ' + alpaca_sym) if alpaca_sym != sym else '':<12}  notional=${alloc_per_stock:.2f}  id={oid}")
            buy_ok.append(sym)
        except RuntimeError as e:
            logger.error("[매수 실패] %s  %s", sym, e)
            print(f"  [매수 ✗] {sym:<8}  오류: {e}")
            buy_fail.append(sym)

    print("-" * 62)
    print(f"  매도 완료: {len(sell_ok)}건  실패: {len(sell_fail)}건")
    print(f"  매수 완료: {len(buy_ok)}건  실패: {len(buy_fail)}건")
    print("=" * 62)


# ════════════════════════════════════════════════════════════
# 메인 진입점
# ════════════════════════════════════════════════════════════

def run() -> None:
    """트레이딩 실행기 전체 파이프라인."""

    # 1. Alpaca 연결 확인
    api = AlpacaAPI.from_env()
    account = api.get("/account")
    equity = float(account.get("equity", 0))

    print()
    print("=" * 62)
    print("  Alpaca Paper Trading 연결 성공")
    print(f"  계좌번호: {account.get('account_number')}")
    print(f"  총 자산 : ${equity:,.2f}  |  현금: ${float(account.get('cash', 0)):,.2f}")
    print("=" * 62)

    # 2. 실행 전 포지션
    print("\n[실행 전 포지션]")
    before_positions = api.get("/positions")
    print_positions(before_positions)

    # 3. 팩터 점수 → TOP 10
    logger.info("팩터 점수 계산 시작...")
    target_symbols = get_top_n_symbols(TOP_N)

    print()
    print("=== 목표 TOP 10 종목 ===")
    for i, sym in enumerate(target_symbols, 1):
        print(f"  {i:2d}. {sym:<8}  배분: ${ALLOC_PER_STOCK:.2f}")

    # 4. 리밸런싱 실행 (매도 → 매수)
    execute_rebalance(api, target_symbols, ALLOC_PER_STOCK)

    # 5. 체결 대기 후 포지션 확인
    logger.info("체결 대기 중 (3초)...")
    time.sleep(3)

    print("\n[실행 후 포지션]")
    after_positions = api.get("/positions")
    print_positions(after_positions)

    # 6. 최종 계좌 상태
    account_after = api.get("/account")
    print()
    print("=== 최종 계좌 상태 ===")
    print(f"  총 자산  : ${float(account_after.get('equity', 0)):,.2f}")
    print(f"  현금     : ${float(account_after.get('cash', 0)):,.2f}")
    print(f"  구매력   : ${float(account_after.get('buying_power', 0)):,.2f}")
    today_pl = float(account_after.get("equity", 0)) - float(account_after.get("last_equity", 0))
    print(f"  오늘 P&L : ${today_pl:+,.2f}")


if __name__ == "__main__":
    run()
