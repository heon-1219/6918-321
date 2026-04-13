import yfinance as yf
import pandas as pd
import csv


def get_sp500_symbols() -> list[str]:
    """S&P500 종목 심볼 리스트를 가져옵니다."""
    # S&P500 ETF인 SPY의 구성 종목 상위 대신
    # 하드코딩된 안정적인 방법 사용
    sp500 = pd.read_csv(
        'https://raw.githubusercontent.com/datasets/s-and-p-500-companies/master/data/constituents.csv'
    )
    symbols = sp500['Symbol'].str.replace('.', '-', regex=False).tolist()
    return symbols


def save_sp500_symbols(path: str = 'data/sp500_symbols.csv') -> None:
    symbols = get_sp500_symbols()
    pd.DataFrame({'symbol': symbols}).to_csv(path, index=False)
    print(f"저장 완료: {len(symbols)}개 종목 → {path}")


if __name__ == "__main__":
    save_sp500_symbols()
