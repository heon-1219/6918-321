"""S&P500 전체 종목에 대해 모멘텀 + PBR 팩터를 계산하고 상위 10개를 출력합니다."""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path
from typing import List

import pandas as pd
import yfinance as yf

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from universe.sp500 import get_sp500_symbols
from factors import combine_factors, momentum_score, pbr_score, select_top_n


logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def download_price_data(symbols: List[str], period: str = "7mo") -> pd.DataFrame:
    """yfinance를 사용해 가격 데이터를 다운로드합니다."""
    logger.info("가격 데이터 다운로드 시작")
    data = yf.download(
        tickers=" ".join(symbols),
        period=period,
        interval="1d",
        auto_adjust=True,
        threads=True,
    )

    if isinstance(data.columns, pd.MultiIndex):
        # yfinance 기본값: (Price, Ticker) 순서 → data["Close"] 로 추출
        if "Close" in data.columns.get_level_values(0):
            close = data["Close"]
        # group_by="ticker" 형태: (Ticker, Price) 순서 → xs 로 추출
        elif "Close" in data.columns.get_level_values(1):
            close = data.xs("Close", axis=1, level=1)
        else:
            close = data
    else:
        close = data[["Close"]] if "Close" in data.columns else data

    if isinstance(close, pd.Series):
        close = close.to_frame()

    # MultiIndex 또는 튜플 원소를 가진 컬럼을 모두 단순 문자열 티커로 정규화
    def _flatten_col(col) -> str:
        if isinstance(col, tuple) and len(col) > 0:
            return str(col[0]).strip()
        return str(col).strip()

    close.columns = [_flatten_col(col) for col in close.columns]
    return close


def fetch_fundamentals(symbols: List[str]) -> pd.DataFrame:
    """yfinance에서 책값을 포함한 펀더멘털을 수집합니다."""
    rows = []
    failure_count = 0
    logger.info("펀더멘털 데이터 수집 시작")

    for idx, symbol in enumerate(symbols, start=1):
        try:
            ticker = yf.Ticker(symbol)
            info = ticker.info
            price = info.get("previousClose") or info.get("currentPrice")
            book_value = info.get("bookValue")

            if price is None or book_value is None or book_value == 0:
                failure_count += 1
                continue

            rows.append({"symbol": symbol, "price": price, "book_value_per_share": book_value})
        except Exception:
            failure_count += 1
        finally:
            if idx % 50 == 0:
                logger.info("%d/%d 종목 처리 중...", idx, len(symbols))
            time.sleep(0.1)

    df = pd.DataFrame(rows).set_index("symbol")
    df.index = [str(idx).strip() for idx in df.index]
    logger.info("펀더멘털 데이터 수집 완료: %d 종목, 실패: %d", len(df), failure_count)
    if failure_count > 0:
        logger.info("실패한 종목은 데이터 누락 또는 yfinance 제한 때문일 수 있습니다.")
    return df


def main() -> None:
    symbols = get_sp500_symbols()
    logger.info("S&P500 심볼 갯수: %d", len(symbols))

    prices = download_price_data(symbols)
    if prices.empty:
        raise RuntimeError("가격 데이터를 다운로드하지 못했습니다.")

    fundamentals = fetch_fundamentals(symbols)
    if fundamentals.empty:
        raise RuntimeError("펀더멘털 데이터를 수집하지 못했습니다.")

    momentum_scores = momentum_score(prices)
    pbr_scores = pbr_score(fundamentals)["pbr_score"]

    combined_scores = combine_factors(momentum_scores, pbr_scores)
    top_symbols = select_top_n(combined_scores, n=10)

    print("=== 상위 10개 종목 ===")
    for rank, symbol in enumerate(top_symbols, start=1):
        print(f"{rank:2d}. {symbol} -> 점수: {combined_scores.loc[symbol]:.6f}")


if __name__ == "__main__":
    main()
