"""백테스트 엔진 모듈.

2019-01 ~ 2024-12 기간 동안 S&P500 모멘텀+PBR 전략을 검증합니다.

특징:
- 초기 자본 $800 기준 달러 단위 포트폴리오 추적
- TOP10 / TOP5 두 전략 동시 비교
- 소수점 매매 지원 (비중 기반 시뮬레이션, 정수 주수 제한 없음)
- 매월 말 리밸런싱, 다음 영업일 시가 기준 실행
- 거래 비용 0.1% 반영
- SPY 벤치마크 비교
- 총 수익률, CAGR, MDD, 샤프 지수 출력
- 결과 그래프 backtest/results/ 에 저장
"""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
import yfinance as yf

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from factors import combine_factors, momentum_score, pbr_score
from universe.sp500 import get_sp500_symbols

logger = logging.getLogger(__name__)

RESULTS_DIR = ROOT_DIR / "backtest" / "results"
CACHE_DIR = ROOT_DIR / "data"

# ── 백테스트 파라미터 ────────────────────────────────────────
START_DATE = "2019-01-01"
END_DATE = "2024-12-31"
DOWNLOAD_START = "2018-06-01"   # 6개월 모멘텀 룩백용 선행 다운로드
INITIAL_CAPITAL = 800.0         # 초기 자본 ($)
TRANSACTION_COST = 0.001        # 0.1%
RISK_FREE_RATE = 0.02           # 연 2% (샤프 계산용)
LOOKBACK_DAYS = 126             # 약 6개월

# 비교할 전략 설정: (top_n, 색상, 레이블)
STRATEGIES: List[Tuple[int, str, str]] = [
    (10, "steelblue",   "Top 10"),
    (5,  "seagreen",    "Top 5"),
]


# ── 유틸 ────────────────────────────────────────────────────

def _flatten_col(col) -> str:
    if isinstance(col, tuple) and len(col) > 0:
        return str(col[0]).strip()
    return str(col).strip()


# ── 데이터 다운로드 / 캐시 ───────────────────────────────────

def _download_prices(symbols: list[str], cache_path: Path) -> pd.DataFrame:
    """종가 데이터 다운로드 (parquet 캐시 활용)."""
    if cache_path.exists():
        logger.info("캐시에서 가격 로드: %s", cache_path.name)
        return pd.read_parquet(cache_path)

    logger.info("가격 데이터 다운로드 중 (%d 종목)...", len(symbols))
    data = yf.download(
        tickers=" ".join(symbols),
        start=DOWNLOAD_START,
        end="2025-01-01",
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

    close.columns = [_flatten_col(c) for c in close.columns]
    close.index = pd.to_datetime(close.index)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    close.to_parquet(cache_path)
    logger.info("가격 캐시 저장 완료 (%d 종목 × %d 일)", close.shape[1], close.shape[0])
    return close


def _download_book_values(symbols: list[str], cache_path: Path) -> pd.DataFrame:
    """분기 장부가치(주당) 다운로드 (parquet 캐시 활용)."""
    if cache_path.exists():
        logger.info("캐시에서 장부가치 로드: %s", cache_path.name)
        return pd.read_parquet(cache_path)

    logger.info("장부가치 데이터 수집 시작 (수 분 소요)...")
    rows = []
    failed = 0

    equity_keys = [
        "Stockholders Equity",
        "Total Stockholders Equity",
        "Common Stock Equity",
        "Total Equity Gross Minority Interest",
    ]

    for i, symbol in enumerate(symbols, 1):
        try:
            ticker = yf.Ticker(symbol)
            info = ticker.info
            shares = info.get("sharesOutstanding") or info.get("impliedSharesOutstanding")
            if not shares or shares <= 0:
                failed += 1
                continue

            bs = ticker.quarterly_balance_sheet
            if bs is None or bs.empty:
                bs = ticker.balance_sheet
            if bs is None or bs.empty:
                failed += 1
                continue

            equity_row = None
            for key in equity_keys:
                if key in bs.index:
                    equity_row = bs.loc[key]
                    break
            if equity_row is None:
                failed += 1
                continue

            for col_date, equity in equity_row.items():
                if pd.isna(equity) or float(equity) <= 0:
                    continue
                rows.append({
                    "symbol": symbol,
                    "date": pd.Timestamp(col_date).normalize(),
                    "book_value_per_share": float(equity) / float(shares),
                })

        except Exception:
            failed += 1
        finally:
            if i % 50 == 0:
                logger.info("장부가치 %d/%d 처리 중...", i, len(symbols))
            time.sleep(0.05)

    df = pd.DataFrame(rows)
    if df.empty:
        raise RuntimeError("장부가치 데이터를 수집하지 못했습니다.")

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(cache_path)
    logger.info("장부가치 캐시 저장 완료 (%d 레코드, 실패 %d)", len(df), failed)
    return df


def _download_spy(cache_path: Path) -> pd.Series:
    """SPY 종가 다운로드 (parquet 캐시 활용)."""
    if cache_path.exists():
        df = pd.read_parquet(cache_path)
        return df[df.columns[0]]

    logger.info("SPY 다운로드 중...")
    raw = yf.download("SPY", start=START_DATE, end="2025-01-01",
                      auto_adjust=True, progress=False)

    if isinstance(raw.columns, pd.MultiIndex):
        spy_close = (
            raw["Close"].iloc[:, 0]
            if "Close" in raw.columns.get_level_values(0)
            else raw.iloc[:, 0]
        )
    else:
        spy_close = raw["Close"] if "Close" in raw.columns else raw.iloc[:, 0]

    spy_close = spy_close.squeeze()
    spy_close.name = "Close"
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    spy_close.to_frame().to_parquet(cache_path)
    return spy_close


# ── 팩터 점수 히스토리 ──────────────────────────────────────

def _build_monthly_scores(
    prices: pd.DataFrame,
    bv_df: pd.DataFrame,
) -> pd.DataFrame:
    """월말별 결합 팩터 점수 DataFrame을 생성합니다."""
    bv_by_symbol: Dict[str, pd.DataFrame] = {
        sym: grp.sort_values("date").reset_index(drop=True)
        for sym, grp in bv_df.groupby("symbol")
    }

    def _get_bvps(symbol: str, as_of: pd.Timestamp) -> Optional[float]:
        if symbol not in bv_by_symbol:
            return None
        grp = bv_by_symbol[symbol]
        valid = grp[grp["date"] <= as_of]
        val = grp.iloc[0]["book_value_per_share"] if valid.empty else valid.iloc[-1]["book_value_per_share"]
        return float(val) if pd.notna(val) else None

    try:
        month_ends = prices.loc[START_DATE:END_DATE].resample("ME").last().index
    except ValueError:
        month_ends = prices.loc[START_DATE:END_DATE].resample("M").last().index

    score_rows = []
    for date in month_ends:
        hist = prices.loc[:date]
        if len(hist) < LOOKBACK_DAYS + 1:
            continue

        m_score = momentum_score(hist, lookback_days=LOOKBACK_DAYS)
        price_row = hist.iloc[-1]
        fund_rows = []
        for sym in prices.columns:
            p = price_row.get(sym)
            bvps = _get_bvps(sym, date)
            if p is None or pd.isna(p) or bvps is None or bvps <= 0:
                continue
            fund_rows.append({"symbol": sym, "price": float(p), "book_value_per_share": bvps})

        if not fund_rows:
            continue

        fund_df = pd.DataFrame(fund_rows).set_index("symbol")
        p_score = pbr_score(fund_df)["pbr_score"]
        combined = combine_factors(m_score, p_score)
        combined.name = date
        score_rows.append(combined)

    if not score_rows:
        return pd.DataFrame()

    logger.info("팩터 점수 계산 완료: %d개 월말", len(score_rows))
    return pd.DataFrame(score_rows)


# ── 포트폴리오 시뮬레이션 ──────────────────────────────────

def _simulate_portfolio(
    prices: pd.DataFrame,
    score_history: pd.DataFrame,
    top_n: int,
    initial_capital: float = INITIAL_CAPITAL,
) -> pd.Series:
    """달러 기준 포트폴리오 자산을 시뮬레이션합니다.

    소수점 매매 지원:
        비중(weight) 기반으로 자산을 배분하므로 정수 주수 제한 없이
        $800 / top_n 만큼씩 각 종목에 소수점 단위로 배분됩니다.

    리밸런싱 규칙:
        월말 신호 산출 → 다음 영업일 적용 → 턴오버 × 0.1% 비용 차감

    Args:
        prices:           전체 종가 DataFrame
        score_history:    월말별 팩터 점수 (index=월말, columns=종목)
        top_n:            선택할 상위 종목 수 (5 또는 10)
        initial_capital:  초기 투자 자본 ($)

    Returns:
        일별 포트폴리오 달러 가치 Series
    """
    prices_bt = prices.loc[START_DATE:END_DATE].copy()
    daily_ret = prices_bt.pct_change().fillna(0.0)
    all_symbols = prices_bt.columns.tolist()

    # 월말별 목표 비중 (균등)
    target_weights: Dict[pd.Timestamp, pd.Series] = {}
    for date in score_history.index:
        scores = score_history.loc[date].dropna()
        top = scores.nlargest(top_n).index
        w = pd.Series(0.0, index=all_symbols)
        valid = [s for s in top if s in all_symbols]
        if valid:
            each = 1.0 / len(valid)
            for s in valid:
                w[s] = each
        target_weights[date] = w

    rebal_date_set = set(target_weights.keys())
    days = list(prices_bt.index)
    portfolio_value = float(initial_capital)
    cur_w = pd.Series(0.0, index=all_symbols)
    value_series: Dict[pd.Timestamp, float] = {}

    for i, day in enumerate(days):
        # 전 영업일이 리밸런싱 날짜 → 오늘 새 비중 적용 + 거래 비용 차감
        if i > 0 and days[i - 1] in rebal_date_set:
            new_w = target_weights[days[i - 1]]
            turnover = (new_w - cur_w).abs().sum()
            portfolio_value *= (1.0 - turnover * TRANSACTION_COST)
            cur_w = new_w.copy()

        # 당일 수익 반영 (소수점 비중 × 수익률 = 소수점 매매 자동 반영)
        day_ret = float((cur_w * daily_ret.loc[day]).sum())
        portfolio_value *= (1.0 + day_ret)

        # 비중 드리프트 업데이트
        drifted = cur_w * (1.0 + daily_ret.loc[day])
        total = drifted.sum()
        if total > 0:
            cur_w = drifted / total

        value_series[day] = portfolio_value

    return pd.Series(value_series, name=f"top{top_n}")


# ── 성과 지표 ───────────────────────────────────────────────

def _calc_metrics(portfolio: pd.Series) -> Dict:
    """단일 전략 성과 지표를 계산합니다."""
    rets = portfolio.pct_change().dropna()
    n_years = len(rets) / 252.0
    initial = portfolio.iloc[0]
    final = portfolio.iloc[-1]

    total_ret = final / initial - 1.0
    cagr = (final / initial) ** (1.0 / n_years) - 1.0
    ann_vol = rets.std() * np.sqrt(252)
    sharpe = (cagr - RISK_FREE_RATE) / ann_vol if ann_vol > 0 else 0.0
    running_max = portfolio.cummax()
    mdd = ((portfolio - running_max) / running_max).min()

    return dict(
        initial=initial, final=final,
        total_ret=total_ret, cagr=cagr, vol=ann_vol, sharpe=sharpe, mdd=mdd,
    )


# ── 결과 시각화 ──────────────────────────────────────────────

def _plot_results(
    portfolios: Dict[str, pd.Series],
    spy: pd.Series,
    output_dir: Path,
) -> None:
    """3단 결과 그래프를 저장합니다.

    1. 달러 기준 누적 자산 (Top10 / Top5 / SPY $800 투자 시)
    2. 드로다운
    3. 연도별 수익률 막대 그래프
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams["font.family"] = ["AppleGothic", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    colors = {"Top 10": "steelblue", "Top 5": "seagreen", "SPY": "darkorange"}
    date_fmt = mdates.DateFormatter("%Y")

    # SPY도 $800 기준으로 정규화
    first_day = list(portfolios.values())[0].index[0]
    bm = spy.reindex(list(portfolios.values())[0].index, method="ffill").dropna()
    bm_dollar = bm / bm.iloc[0] * INITIAL_CAPITAL
    all_series = {**portfolios, "SPY": bm_dollar}

    fig, axes = plt.subplots(3, 1, figsize=(14, 13))
    title_parts = []
    for label, port in portfolios.items():
        m = _calc_metrics(port)
        title_parts.append(f"{label}: CAGR {m['cagr']:.1%}  MDD {m['mdd']:.1%}  Sharpe {m['sharpe']:.2f}")
    bm_m = _calc_metrics(bm_dollar)
    title_parts.append(f"SPY: CAGR {bm_m['cagr']:.1%}  MDD {bm_m['mdd']:.1%}  Sharpe {bm_m['sharpe']:.2f}")

    fig.suptitle(
        f"S&P500 모멘텀+PBR 전략 백테스트  (2019~2024)  |  초기 자본 ${INITIAL_CAPITAL:,.0f}\n"
        + "  │  ".join(title_parts),
        fontsize=10,
        fontweight="bold",
    )

    # ── 1. 달러 기준 누적 자산 ─────────────────────────────
    ax = axes[0]
    for label, series in all_series.items():
        ls = "--" if label == "SPY" else "-"
        ax.plot(series, label=label, color=colors[label], linewidth=1.8, linestyle=ls)
    ax.axhline(INITIAL_CAPITAL, color="gray", linewidth=0.7, linestyle=":")
    ax.set_ylabel("포트폴리오 가치 ($)")
    ax.set_title(f"누적 자산 (초기 자본 ${INITIAL_CAPITAL:,.0f}, 소수점 매매 적용)")
    ax.legend(loc="upper left")
    ax.grid(True, alpha=0.3)
    ax.xaxis.set_major_formatter(date_fmt)

    # ── 2. 드로다운 ─────────────────────────────────────────
    ax = axes[1]
    for label, series in all_series.items():
        dd = (series - series.cummax()) / series.cummax() * 100
        alpha = 0.4 if label == "SPY" else 0.55
        ax.fill_between(dd.index, dd.values, 0, alpha=alpha,
                        color=colors[label], label=label)
    ax.set_ylabel("드로다운 (%)")
    ax.set_title("드로다운")
    ax.legend(loc="lower left")
    ax.grid(True, alpha=0.3)
    ax.xaxis.set_major_formatter(date_fmt)

    # ── 3. 연도별 수익률 ─────────────────────────────────────
    ax = axes[2]
    try:
        freq = "YE"
        ann_data = {
            label: series.resample(freq).last().pct_change().dropna() * 100
            for label, series in all_series.items()
        }
    except ValueError:
        freq = "Y"
        ann_data = {
            label: series.resample(freq).last().pct_change().dropna() * 100
            for label, series in all_series.items()
        }

    ref_index = ann_data[list(portfolios.keys())[0]].index
    years = [str(d.year) for d in ref_index]
    n_strategies = len(all_series)
    bar_w = 0.8 / n_strategies
    x = np.arange(len(years))
    offsets = np.linspace(-(n_strategies - 1) / 2, (n_strategies - 1) / 2, n_strategies) * bar_w

    for (label, ann), offset in zip(ann_data.items(), offsets):
        aligned = ann.reindex(ref_index, method="nearest")
        ax.bar(x + offset, aligned.values, bar_w,
               label=label, color=colors[label], alpha=0.85)

    ax.set_xticks(x)
    ax.set_xticklabels(years)
    ax.set_ylabel("연간 수익률 (%)")
    ax.set_title("연도별 수익률")
    ax.legend()
    ax.grid(True, alpha=0.3, axis="y")
    ax.axhline(0, color="black", linewidth=0.8)

    plt.tight_layout()
    out_path = output_dir / "backtest_results.png"
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    logger.info("그래프 저장: %s", out_path)


# ── 진입점 ──────────────────────────────────────────────────

def run(use_cache: bool = True) -> None:
    """백테스트 전체 파이프라인을 실행합니다.

    Args:
        use_cache: False 이면 기존 캐시를 무시하고 다시 다운로드합니다.
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    symbols = get_sp500_symbols()
    logger.info("S&P500 종목 수: %d", len(symbols))

    price_cache = CACHE_DIR / "prices_backtest.parquet"
    bv_cache = CACHE_DIR / "book_values.parquet"
    spy_cache = CACHE_DIR / "spy.parquet"

    if not use_cache:
        for p in [price_cache, bv_cache, spy_cache]:
            p.unlink(missing_ok=True)

    # 1. 데이터 준비
    prices = _download_prices(symbols, price_cache)
    bv_df = _download_book_values(symbols, bv_cache)
    spy = _download_spy(spy_cache)

    # 2. 팩터 점수 (TOP5/TOP10 공유)
    logger.info("팩터 점수 히스토리 계산 중...")
    score_history = _build_monthly_scores(prices, bv_df)
    if score_history.empty:
        raise RuntimeError("팩터 점수 히스토리가 비어 있습니다.")

    # 3. 각 전략 시뮬레이션
    portfolios: Dict[str, pd.Series] = {}
    for top_n, _, label in STRATEGIES:
        logger.info("%s 시뮬레이션 중...", label)
        portfolios[label] = _simulate_portfolio(prices, score_history, top_n, INITIAL_CAPITAL)

    # 4. SPY 벤치마크 정규화 ($800 기준)
    first_idx = list(portfolios.values())[0].index
    bm = spy.reindex(first_idx, method="ffill").dropna()
    bm_dollar = bm / bm.iloc[0] * INITIAL_CAPITAL

    # 5. 성과 출력
    print()
    print("=" * 66)
    print(f"  S&P500 모멘텀+PBR 전략 백테스트  │  초기 자본 ${INITIAL_CAPITAL:,.0f}")
    print(f"  기간: {START_DATE} ~ {END_DATE}  │  거래비용: {TRANSACTION_COST:.1%}")
    print(f"  소수점 매매 적용 (비중 기반, 정수 주수 제한 없음)")
    print("=" * 66)
    print(f"{'지표':<22} {'Top 10':>12} {'Top 5':>12} {'SPY':>12}")
    print("-" * 60)

    all_metrics = {
        label: _calc_metrics(port) for label, port in portfolios.items()
    }
    all_metrics["SPY"] = _calc_metrics(bm_dollar)

    labels_order = [label for _, _, label in STRATEGIES] + ["SPY"]
    rows = [
        ("초기 자본 ($)",      "initial",   "${:.2f}"),
        ("최종 자산 ($)",      "final",     "${:.2f}"),
        ("총 수익률",          "total_ret", "{:.2%}"),
        ("연평균 수익률 CAGR", "cagr",      "{:.2%}"),
        ("연간 변동성",        "vol",       "{:.2%}"),
        ("샤프 지수",          "sharpe",    "{:.4f}"),
        ("최대 낙폭 MDD",      "mdd",       "{:.2%}"),
    ]

    for row_label, key, fmt in rows:
        vals = [fmt.format(all_metrics[l][key]) for l in labels_order]
        print(f"{row_label:<22} {vals[0]:>12} {vals[1]:>12} {vals[2]:>12}")

    print("=" * 66)

    # 6. 그래프 저장
    _plot_results(portfolios, spy, RESULTS_DIR)
    print(f"\n결과 그래프: {RESULTS_DIR / 'backtest_results.png'}")


if __name__ == "__main__":
    run()
