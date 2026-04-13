"""백테스트 엔진 모듈.

이 모듈은 2019년부터 2024년까지 데이터를 사용해
모멘텀+PBR 전략을 검증하는 기능을 제공합니다.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Dict

import pandas as pd

from factors import combine_factors, momentum_score, pbr_score
from rebalancer import monthly_rebalance


def load_price_data(path: str, start_date: str = "2019-01-01", end_date: str = "2024-12-31") -> pd.DataFrame:
    """CSV에서 가격 데이터를 로드합니다."""
    prices = pd.read_csv(
        Path(path),
        parse_dates=["date"],
        index_col="date",
    )
    prices = prices.sort_index()
    prices = prices.loc[start_date:end_date]
    return prices


def load_fundamentals(path: str) -> pd.DataFrame:
    """CSV에서 기초 재무 데이터를 로드합니다."""
    sample = pd.read_csv(Path(path), nrows=0)
    parse_dates = ["date"] if "date" in sample.columns else None
    fundamentals = pd.read_csv(Path(path), parse_dates=parse_dates)
    if "symbol" not in fundamentals.columns:
        raise ValueError("fundamentals CSV에는 'symbol' 컬럼이 필요합니다.")
    return fundamentals


def _latest_fundamentals_asof(fundamentals: pd.DataFrame, date: pd.Timestamp) -> pd.DataFrame:
    if "date" not in fundamentals.columns:
        return fundamentals.set_index("symbol")

    fundamentals = fundamentals.copy()
    fundamentals["date"] = pd.to_datetime(fundamentals["date"])
    available = fundamentals[fundamentals["date"] <= date]
    if available.empty:
        raise ValueError(f"{date.date()} 이전의 펀더멘털 데이터가 없습니다.")

    latest = (
        available.sort_values(["symbol", "date"]).
        groupby("symbol", as_index=False).last().
        set_index("symbol")
    )
    return latest


def _build_score_history(prices: pd.DataFrame, fundamentals: pd.DataFrame, lookback_days: int = 126) -> pd.DataFrame:
    if not isinstance(prices.index, pd.DatetimeIndex):
        raise ValueError("prices.index는 DatetimeIndex여야 합니다.")

    month_ends = prices.resample("M").last().index
    score_rows = []

    for date in month_ends:
        hist = prices.loc[:date]
        if len(hist) < lookback_days + 1:
            continue

        momentum = momentum_score(hist, lookback_days=lookback_days)
        latest_fundamentals = _latest_fundamentals_asof(fundamentals, date)
        pbr_scores = pbr_score(latest_fundamentals[["price", "book_value_per_share"]])["pbr_score"]

        combined = combine_factors(momentum, pbr_scores)
        combined.name = date
        score_rows.append(combined)

    if not score_rows:
        return pd.DataFrame()

    return pd.DataFrame(score_rows)


def simulate_portfolio(prices: pd.DataFrame, score_history: pd.DataFrame, top_n: int = 10) -> pd.DataFrame:
    positions = monthly_rebalance(score_history, n=top_n)
    weights = positions.div(positions.sum(axis=1), axis=0).fillna(0)
    weights = weights.reindex(prices.index, method="ffill").fillna(0)

    daily_returns = prices.pct_change().fillna(0)
    portfolio_returns = (weights.shift(1).fillna(0) * daily_returns).sum(axis=1)
    portfolio_value = (1.0 + portfolio_returns).cumprod()
    return portfolio_value.to_frame(name="portfolio_value")


def performance_metrics(portfolio_value: pd.DataFrame) -> Dict[str, float]:
    returns = portfolio_value["portfolio_value"].pct_change().dropna()
    if returns.empty:
        return {"total_return": 0.0, "annualized_return": 0.0, "max_drawdown": 0.0}

    total_return = portfolio_value["portfolio_value"].iloc[-1] - 1.0
    annualized_return = portfolio_value["portfolio_value"].iloc[-1] ** (252.0 / len(returns)) - 1.0
    running_max = portfolio_value["portfolio_value"].cummax()
    drawdown = (portfolio_value["portfolio_value"] - running_max) / running_max
    max_drawdown = drawdown.min()

    return {
        "total_return": float(total_return),
        "annualized_return": float(annualized_return),
        "max_drawdown": float(max_drawdown),
    }


def run_backtest(
    price_csv: str,
    fundamentals_csv: str,
    start_date: str = "2019-01-01",
    end_date: str = "2024-12-31",
    top_n: int = 10,
) -> Dict[str, pd.DataFrame]:
    prices = load_price_data(price_csv, start_date, end_date)
    fundamentals = load_fundamentals(fundamentals_csv)
    score_history = _build_score_history(prices, fundamentals)
    portfolio_value = simulate_portfolio(prices, score_history, top_n=top_n)
    metrics = performance_metrics(portfolio_value)
    return {
        "score_history": score_history,
        "portfolio_value": portfolio_value,
        "metrics": metrics,
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="S&P500 모멘텀+PBR 전략 백테스트")
    parser.add_argument("--prices", required=True, help="일별 가격 데이터 CSV 파일 경로")
    parser.add_argument("--fundamentals", required=True, help="펀더멘털 데이터 CSV 파일 경로")
    parser.add_argument("--start", default="2019-01-01", help="백테스트 시작 날짜")
    parser.add_argument("--end", default="2024-12-31", help="백테스트 종료 날짜")
    parser.add_argument("--top_n", type=int, default=10, help="리밸런싱 시 선택할 종목 수")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    result = run_backtest(
        price_csv=args.prices,
        fundamentals_csv=args.fundamentals,
        start_date=args.start,
        end_date=args.end,
        top_n=args.top_n,
    )

    print("=== 백테스트 결과 ===")
    print(f"기간: {args.start} ~ {args.end}")
    print(f"총 수익률: {result['metrics']['total_return']:.2%}")
    print(f"연환산 수익률: {result['metrics']['annualized_return']:.2%}")
    print(f"최대 낙폭: {result['metrics']['max_drawdown']:.2%}")

if __name__ == "__main__":
    main()
