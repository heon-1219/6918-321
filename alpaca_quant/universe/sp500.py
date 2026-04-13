"""S&P 500 투자 유니버스를 생성하는 모듈."""

from __future__ import annotations

import pandas as pd
from typing import List

_SP500_CSV_URL = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/master/data/constituents.csv"


def get_sp500_symbols() -> List[str]:
    """S&P 500 구성 종목 티커를 반환합니다."""
    try:
        df = pd.read_csv(_SP500_CSV_URL)
        if "Symbol" in df.columns:
            return sorted(df["Symbol"].astype(str).str.strip().tolist())
        if "symbol" in df.columns:
            return sorted(df["symbol"].astype(str).str.strip().tolist())
    except Exception as exc:
        raise RuntimeError(f"S&P500 종목 리스트를 가져오지 못했습니다: {exc}")

    raise RuntimeError("S&P500 구성 종목 컬럼을 찾을 수 없습니다.")


def save_sp500_symbols(path: str) -> None:
    symbols = get_sp500_symbols()
    pd.DataFrame({"symbol": symbols}).to_csv(path, index=False)
