"""S&P500 팩터 모멘텀 전략 대시보드.

표시 내용:
    1. 시장 필터 상태 (SPY MA200 BULL/BEAR)
    2. 다음 리밸런싱 예정일
    3. 현재 TOP 10 종목 & 팩터 점수
    4. 알파카 현재 포지션 & 수익률
    5. 백테스트 결과 (TOP10 vs TOP5 vs SPY)

실행:
    cd ~/Desktop/6918-321
    PYTHONPATH=. streamlit run dashboard/app.py
"""

from __future__ import annotations

import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

# ── 경로 설정 ────────────────────────────────────────────────
ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / "alpaca_quant" / ".env"
DATA_DIR = ROOT_DIR / "data"

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

ET = ZoneInfo("America/New_York")

# ════════════════════════════════════════════════════════════
# Alpaca API (인라인 — trading_executor 없이도 동작)
# ════════════════════════════════════════════════════════════

class _AlpacaAPI:
    def __init__(self, key_id: str, secret: str, base: str) -> None:
        self.key_id  = key_id
        self.secret  = secret
        self.base    = base.rstrip("/")

    @classmethod
    def from_env(cls) -> "_AlpacaAPI":
        load_dotenv(ENV_PATH)
        return cls(
            key_id=os.environ["APCA_API_KEY_ID"],
            secret=os.environ["APCA_API_SECRET_KEY"],
            base=os.environ.get("APCA_API_BASE_URL",
                                "https://paper-api.alpaca.markets/v2"),
        )

    def _headers(self) -> Dict[str, str]:
        return {
            "APCA-API-KEY-ID": self.key_id,
            "APCA-API-SECRET-KEY": self.secret,
        }

    def get(self, path: str):
        url = f"{self.base}/{path.lstrip('/')}"
        req = urllib.request.Request(url, headers=self._headers())
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"GET {path} 실패 {e.code}: {e.read().decode()}")


# ════════════════════════════════════════════════════════════
# 캐시 데이터 로더
# ════════════════════════════════════════════════════════════

BACKTEST_START = "2019-01-01"
BACKTEST_END   = "2024-12-31"
LOOKBACK_DAYS  = 126
TRANSACTION_COST = 0.001
INITIAL_CAPITAL  = 800.0


@st.cache_data(ttl=300, show_spinner="알파카 계좌 조회 중...")
def load_alpaca_account() -> Tuple[Dict, List[Dict]]:
    """계좌 정보 + 포지션 목록을 반환합니다."""
    api = _AlpacaAPI.from_env()
    account   = api.get("/account")
    positions = api.get("/positions")
    return account, positions


@st.cache_data(ttl=300, show_spinner="시장 상태 확인 중...")
def load_market_status() -> Tuple[float, float, str]:
    """(spy_price, ma200, 'BULL'|'BEAR') 를 반환합니다."""
    try:
        import yfinance as yf
        raw = yf.download("SPY", period="15mo", auto_adjust=True, progress=False)
        if isinstance(raw.columns, pd.MultiIndex):
            close = raw["Close"].iloc[:, 0]
        else:
            close = raw["Close"] if "Close" in raw.columns else raw.iloc[:, 0]
        close = close.squeeze().dropna()
        spy_price = float(close.iloc[-1])
        ma200     = float(close.rolling(200).mean().iloc[-1])
        state     = "BULL" if spy_price > ma200 else "BEAR"
        return spy_price, ma200, state
    except Exception as e:
        raise RuntimeError(f"시장 상태 조회 실패: {e}")


@st.cache_data(ttl=300, show_spinner="다음 리밸런싱 일정 계산 중...")
def load_next_rebalance() -> Tuple[datetime.datetime, datetime.datetime]:
    """(next_et, next_kst) 를 반환합니다."""
    try:
        from scheduler.rebalancer_scheduler import get_next_execution_dt
        next_et  = get_next_execution_dt()
        next_kst = next_et.astimezone(ZoneInfo("Asia/Seoul"))
        return next_et, next_kst
    except Exception as e:
        raise RuntimeError(f"리밸런싱 일정 조회 실패: {e}")


@st.cache_data(ttl=600, show_spinner="TOP 10 팩터 점수 계산 중 (수 분 소요)...")
def load_top10_scores() -> pd.DataFrame:
    """현재 시점 팩터 점수 상위 10개 종목 DataFrame을 반환합니다."""
    try:
        import yfinance as yf
        from universe.sp500 import get_sp500_symbols

        symbols = get_sp500_symbols()

        # 가격 다운로드
        raw = yf.download(
            tickers=" ".join(symbols),
            period="7mo", interval="1d",
            auto_adjust=True, threads=True, progress=False,
        )
        if isinstance(raw.columns, pd.MultiIndex):
            close = raw["Close"] if "Close" in raw.columns.get_level_values(0) \
                else raw.xs("Close", axis=1, level=1)
        else:
            close = raw[["Close"]] if "Close" in raw.columns else raw

        close.columns = [
            str(c[0]).strip() if isinstance(c, tuple) else str(c).strip()
            for c in close.columns
        ]
        close = close.dropna(axis=1, how="all")

        # 모멘텀 점수
        def _momentum(prices: pd.DataFrame, lb: int = LOOKBACK_DAYS) -> pd.Series:
            if len(prices) < lb + 1:
                return pd.Series(dtype=float)
            ret = prices.pct_change(lb).iloc[-1]
            ret = ret.replace([float("inf"), float("-inf")], float("nan")).dropna()
            mu, sd = ret.mean(), ret.std()
            return (ret - mu) / sd if sd > 0 else pd.Series(0.0, index=ret.index)

        m_score = _momentum(close)

        # PBR 점수 (book values 캐시 활용)
        bv_path = DATA_DIR / "book_values.parquet"
        p_score: pd.Series
        if bv_path.exists():
            bv_df = pd.read_parquet(bv_path)
            latest_bv: Dict[str, float] = (
                bv_df.sort_values("date")
                     .groupby("symbol")["book_value_per_share"]
                     .last()
                     .to_dict()
            )
            price_now = close.iloc[-1]
            pbr_vals  = {}
            for sym in m_score.index:
                bvps  = latest_bv.get(sym)
                price = price_now.get(sym)
                if bvps and bvps > 0 and price and price > 0:
                    pbr_vals[sym] = price / bvps
            pbr_s = pd.Series(pbr_vals)
            inv_pbr = 1.0 / pbr_s
            mu, sd = inv_pbr.mean(), inv_pbr.std()
            p_score = (inv_pbr - mu) / sd if sd > 0 else pd.Series(0.0, index=pbr_s.index)
        else:
            p_score = pd.Series(dtype=float)

        # 팩터 결합
        if not p_score.empty:
            common  = m_score.index.intersection(p_score.index)
            combined = (m_score[common] + p_score[common]) / 2.0
        else:
            combined = m_score

        combined = combined.dropna().sort_values(ascending=False)
        top10 = combined.head(10).index.tolist()

        rows = []
        for rank, sym in enumerate(top10, 1):
            rows.append({
                "순위": rank,
                "종목": sym,
                "모멘텀": round(float(m_score.get(sym, float("nan"))), 3),
                "PBR역수": round(float(p_score.get(sym, float("nan"))), 3)
                          if not p_score.empty else "—",
                "결합점수": round(float(combined.get(sym, float("nan"))), 3),
            })
        return pd.DataFrame(rows).set_index("순위")

    except ImportError:
        # factors / universe 모듈이 없는 브랜치에서 실행될 때 안내
        raise RuntimeError(
            "universe / factors 모듈을 찾을 수 없습니다.\n"
            "dev 브랜치를 병합한 후 재실행하세요."
        )


@st.cache_data(ttl=3600, show_spinner="백테스트 시뮬레이션 중...")
def load_backtest() -> Tuple[pd.Series, pd.Series, pd.Series]:
    """(top10_pv, top5_pv, spy_pv) 백테스트 결과 Series를 반환합니다."""
    prices_path = DATA_DIR / "prices_backtest.parquet"
    spy_path    = DATA_DIR / "spy.parquet"
    bv_path     = DATA_DIR / "book_values.parquet"

    if not prices_path.exists() or not spy_path.exists():
        raise RuntimeError(
            "백테스트 캐시 파일이 없습니다.\n"
            "dev 브랜치에서 `python backtest/engine.py`를 먼저 실행하세요."
        )

    prices = pd.read_parquet(prices_path)
    spy_df = pd.read_parquet(spy_path)
    spy    = spy_df["Close"] if "Close" in spy_df.columns else spy_df.iloc[:, 0]

    # 월말 팩터 점수 재계산
    def _momentum_score(hist: pd.DataFrame) -> pd.Series:
        if len(hist) < LOOKBACK_DAYS + 1:
            return pd.Series(dtype=float)
        ret = hist.pct_change(LOOKBACK_DAYS).iloc[-1]
        ret = ret.replace([float("inf"), float("-inf")], float("nan")).dropna()
        mu, sd = ret.mean(), ret.std()
        return (ret - mu) / sd if sd > 0 else pd.Series(0.0, index=ret.index)

    # book values (PBR 점수)
    bv_lookup: Dict[str, float] = {}
    if bv_path.exists():
        bv_df = pd.read_parquet(bv_path)
        bv_lookup = (
            bv_df.sort_values("date")
                 .groupby("symbol")["book_value_per_share"]
                 .last()
                 .to_dict()
        )

    prices_bt = prices.loc[BACKTEST_START:BACKTEST_END]
    try:
        month_ends = prices_bt.resample("ME").last().index
    except ValueError:
        month_ends = prices_bt.resample("M").last().index

    score_history: Dict[pd.Timestamp, pd.Series] = {}
    for date in month_ends:
        hist = prices.loc[:date]
        if len(hist) < LOOKBACK_DAYS + 1:
            continue
        m_sc = _momentum_score(hist)
        if bv_lookup:
            price_row = hist.iloc[-1]
            pbr_vals  = {}
            for sym in m_sc.index:
                bvps  = bv_lookup.get(sym)
                price = price_row.get(sym)
                if bvps and bvps > 0 and price and price > 0:
                    pbr_vals[sym] = price / bvps
            pbr_s = pd.Series(pbr_vals)
            if not pbr_s.empty:
                inv = 1.0 / pbr_s
                mu, sd = inv.mean(), inv.std()
                p_sc = (inv - mu) / sd if sd > 0 else pd.Series(0.0, index=pbr_s.index)
                common   = m_sc.index.intersection(p_sc.index)
                combined = (m_sc[common] + p_sc[common]) / 2.0
            else:
                combined = m_sc
        else:
            combined = m_sc
        score_history[date] = combined.dropna()

    score_df = pd.DataFrame(score_history).T

    def _simulate(top_n: int) -> pd.Series:
        all_syms   = prices_bt.columns.tolist()
        daily_ret  = prices_bt.pct_change().fillna(0.0)
        target_w: Dict[pd.Timestamp, pd.Series] = {}
        for date, row in score_df.iterrows():
            sc    = row.dropna().nlargest(top_n)
            w     = pd.Series(0.0, index=all_syms)
            valid = [s for s in sc.index if s in all_syms]
            if valid:
                for s in valid:
                    w[s] = 1.0 / len(valid)
            target_w[date] = w

        rebal_set = set(target_w.keys())
        days      = list(prices_bt.index)
        pv        = float(INITIAL_CAPITAL)
        cur_w     = pd.Series(0.0, index=all_syms)
        vals: Dict[pd.Timestamp, float] = {}
        for i, day in enumerate(days):
            if i > 0 and days[i - 1] in rebal_set:
                new_w    = target_w[days[i - 1]]
                turnover = (new_w - cur_w).abs().sum()
                pv      *= 1.0 - turnover * TRANSACTION_COST
                cur_w    = new_w.copy()
            day_ret  = float((cur_w * daily_ret.loc[day]).sum())
            pv      *= 1.0 + day_ret
            drifted  = cur_w * (1.0 + daily_ret.loc[day])
            total    = drifted.sum()
            if total > 0:
                cur_w = drifted / total
            vals[day] = pv
        return pd.Series(vals, name=f"top{top_n}")

    top10_pv = _simulate(10)
    top5_pv  = _simulate(5)

    spy_bt = spy.loc[BACKTEST_START:BACKTEST_END]
    spy_pv = spy_bt / spy_bt.iloc[0] * INITIAL_CAPITAL
    spy_pv.name = "SPY"

    return top10_pv, top5_pv, spy_pv


# ════════════════════════════════════════════════════════════
# 성과 지표 계산
# ════════════════════════════════════════════════════════════

def _calc_metrics(pv: pd.Series) -> Dict[str, str]:
    rets   = pv.pct_change().dropna()
    n_yr   = len(rets) / 252.0
    total  = pv.iloc[-1] / pv.iloc[0] - 1.0
    cagr   = (pv.iloc[-1] / pv.iloc[0]) ** (1.0 / n_yr) - 1.0 if n_yr > 0 else 0.0
    vol    = rets.std() * (252 ** 0.5)
    sharpe = (cagr - 0.02) / vol if vol > 0 else 0.0
    roll_max = pv.cummax()
    mdd    = float(((pv - roll_max) / roll_max).min())
    return {
        "누적수익": f"{total:+.1%}",
        "CAGR":    f"{cagr:+.1%}",
        "변동성":  f"{vol:.1%}",
        "샤프":    f"{sharpe:.2f}",
        "MDD":     f"{mdd:.1%}",
        "최종($)": f"${pv.iloc[-1]:.2f}",
    }


# ════════════════════════════════════════════════════════════
# 페이지 레이아웃
# ════════════════════════════════════════════════════════════

st.set_page_config(
    page_title="6918-321 Dashboard",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.title("📈 6918-321  S&P500 팩터 모멘텀 대시보드")
st.caption(f"기준 시각: {datetime.datetime.now(tz=ET).strftime('%Y-%m-%d %H:%M ET')}")

# ── 새로고침 버튼 ─────────────────────────────────────────
if st.button("🔄 전체 새로고침"):
    st.cache_data.clear()
    st.rerun()

st.divider()

# ════════════════════════════════════════════════════════════
# 섹션 1: 시장 필터 상태  +  다음 리밸런싱
# ════════════════════════════════════════════════════════════

col_mkt, col_reb = st.columns(2)

with col_mkt:
    st.subheader("시장 필터 상태")
    with st.spinner("SPY MA200 확인 중..."):
        try:
            spy_price, ma200, mkt_state = load_market_status()
            gap = (spy_price - ma200) / ma200 * 100
            is_bull = mkt_state == "BULL"

            state_label = "📈 상승장 (BULL)" if is_bull else "📉 하락장 (BEAR)"
            state_color = "normal" if is_bull else "inverse"

            st.metric("장세 판단", state_label,
                      delta=f"MA200 대비 {gap:+.2f}%",
                      delta_color=state_color)

            inner_col1, inner_col2 = st.columns(2)
            with inner_col1:
                st.metric("SPY 현재가", f"${spy_price:.2f}")
            with inner_col2:
                st.metric("MA200", f"${ma200:.2f}")

            if is_bull:
                st.success("SPY가 MA200 위 → 리밸런싱 정상 진행")
            else:
                st.error("SPY가 MA200 아래 → 전량 매도 후 현금 보유")

        except Exception as e:
            st.error(f"시장 상태 조회 실패\n{e}")

with col_reb:
    st.subheader("다음 리밸런싱 예정일")
    with st.spinner("스케줄 계산 중..."):
        try:
            next_et, next_kst = load_next_rebalance()
            now_et = datetime.datetime.now(tz=ET)
            remaining = next_et - now_et
            days_left = remaining.days
            hours_left = remaining.seconds // 3600

            st.metric(
                "ET 기준",
                next_et.strftime("%Y-%m-%d  %H:%M"),
                delta=f"D-{days_left}  ({hours_left}시간 후)",
                delta_color="off",
            )
            st.metric("KST 기준", next_kst.strftime("%Y-%m-%d  %H:%M"))

            prog = max(0.0, min(1.0, 1.0 - remaining.total_seconds() /
                                (30 * 24 * 3600)))
            st.progress(prog, text=f"이번 달 경과: {prog*100:.0f}%")

        except Exception as e:
            st.error(f"리밸런싱 일정 조회 실패\n{e}")

st.divider()

# ════════════════════════════════════════════════════════════
# 섹션 2: 알파카 포지션
# ════════════════════════════════════════════════════════════

st.subheader("알파카 Paper Trading 포지션")

try:
    account, positions = load_alpaca_account()

    # 계좌 요약 메트릭
    m1, m2, m3, m4 = st.columns(4)
    equity      = float(account.get("equity", 0))
    cash        = float(account.get("cash", 0))
    last_equity = float(account.get("last_equity", 0))
    today_pl    = equity - last_equity
    m1.metric("총 자산",    f"${equity:,.2f}")
    m2.metric("현금",       f"${cash:,.2f}")
    m3.metric("오늘 P&L",   f"${today_pl:+,.2f}",
              delta=f"{today_pl/last_equity*100:+.2f}%" if last_equity else "",
              delta_color="normal")
    m4.metric("포지션 수",  f"{len(positions)}개")

    if positions:
        rows = []
        for p in positions:
            plpc = float(p.get("unrealized_plpc", 0)) * 100
            rows.append({
                "종목":     p["symbol"],
                "수량":     round(float(p["qty"]), 4),
                "평균단가": f"${float(p['avg_entry_price']):.2f}",
                "현재가":   f"${float(p['current_price']):.2f}",
                "평가금액": f"${float(p['market_value']):.2f}",
                "평가손익": f"${float(p['unrealized_pl']):+.2f}",
                "수익률":   f"{plpc:+.2f}%",
            })
        pos_df = pd.DataFrame(rows)
        st.dataframe(
            pos_df,
            use_container_width=True,
            hide_index=True,
            column_config={
                "수익률": st.column_config.TextColumn("수익률"),
            },
        )
    else:
        st.info("현재 보유 포지션이 없습니다.")

except Exception as e:
    st.error(f"알파카 포지션 조회 실패\n{e}")

st.divider()

# ════════════════════════════════════════════════════════════
# 섹션 3: TOP 10 종목 & 팩터 점수
# ════════════════════════════════════════════════════════════

st.subheader("현재 TOP 10 종목  (팩터 점수 기준)")
st.caption("모멘텀(6개월) + PBR역수 결합 점수 | book_values 캐시 활용")

try:
    top10_df = load_top10_scores()
    st.dataframe(
        top10_df,
        use_container_width=True,
        column_config={
            "모멘텀":   st.column_config.NumberColumn("모멘텀 (z-score)",  format="%.3f"),
            "PBR역수":  st.column_config.TextColumn("PBR역수 (z-score)"),
            "결합점수": st.column_config.NumberColumn("결합점수",           format="%.3f"),
        },
    )
except Exception as e:
    st.warning(f"TOP 10 조회 실패: {e}")

st.divider()

# ════════════════════════════════════════════════════════════
# 섹션 4: 백테스트 결과
# ════════════════════════════════════════════════════════════

st.subheader(f"백테스트 결과  ({BACKTEST_START[:4]} – {BACKTEST_END[:4]})")
st.caption(f"초기 자본 ${INITIAL_CAPITAL:.0f} · 거래 비용 {TRANSACTION_COST*100:.1f}% · 소수점 매매 · 월말 리밸런싱")

try:
    top10_pv, top5_pv, spy_pv = load_backtest()

    # ── 성과 지표 테이블 ──
    metrics = {
        "TOP 10": _calc_metrics(top10_pv),
        "TOP 5":  _calc_metrics(top5_pv),
        "SPY":    _calc_metrics(spy_pv),
    }
    metrics_df = pd.DataFrame(metrics).T
    st.dataframe(metrics_df, use_container_width=True)

    # ── 차트 탭 ──
    tab_cum, tab_dd, tab_yr = st.tabs(["누적 수익", "낙폭 (Drawdown)", "연도별 수익"])

    with tab_cum:
        fig = go.Figure()
        for pv, name, color in [
            (top10_pv, "TOP 10", "#2563eb"),
            (top5_pv,  "TOP 5",  "#16a34a"),
            (spy_pv,   "SPY",    "#9ca3af"),
        ]:
            norm = pv / pv.iloc[0]
            fig.add_trace(go.Scatter(
                x=pv.index, y=norm,
                mode="lines", name=name,
                line=dict(color=color, width=2),
                hovertemplate="%{x|%Y-%m-%d}<br>%{y:.3f}x<extra></extra>",
            ))
        fig.add_hline(y=1.0, line_dash="dot", line_color="#6b7280")
        fig.update_layout(
            title="누적 수익 (초기값 = 1.0)",
            xaxis_title="", yaxis_title="배율",
            height=420, margin=dict(l=0, r=0, t=40, b=0),
            legend=dict(orientation="h", y=1.02, x=1, xanchor="right"),
            hovermode="x unified",
        )
        st.plotly_chart(fig, use_container_width=True)

    with tab_dd:
        fig2 = go.Figure()
        for pv, name, color in [
            (top10_pv, "TOP 10", "#2563eb"),
            (top5_pv,  "TOP 5",  "#16a34a"),
            (spy_pv,   "SPY",    "#9ca3af"),
        ]:
            dd = (pv - pv.cummax()) / pv.cummax() * 100
            fig2.add_trace(go.Scatter(
                x=dd.index, y=dd,
                mode="lines", name=name,
                line=dict(color=color, width=2),
                fill="tozeroy", fillcolor=color.replace("#", "rgba(").replace("eb", "eb,0.08)")
                    if color != "#9ca3af" else "rgba(156,163,175,0.08)",
                hovertemplate="%{x|%Y-%m-%d}<br>%{y:.1f}%<extra></extra>",
            ))
        fig2.update_layout(
            title="낙폭 (%)",
            xaxis_title="", yaxis_title="낙폭 (%)",
            height=360, margin=dict(l=0, r=0, t=40, b=0),
            legend=dict(orientation="h", y=1.02, x=1, xanchor="right"),
            hovermode="x unified",
        )
        st.plotly_chart(fig2, use_container_width=True)

    with tab_yr:
        years = sorted(set(top10_pv.index.year))
        yr_data = {"연도": [], "TOP 10 (%)": [], "TOP 5 (%)": [], "SPY (%)": []}
        for yr in years:
            for pv, key in [(top10_pv, "TOP 10 (%)"),
                            (top5_pv,  "TOP 5 (%)"),
                            (spy_pv,   "SPY (%)")]:
                sub = pv[pv.index.year == yr]
                ret = (sub.iloc[-1] / sub.iloc[0] - 1) * 100 if len(sub) > 1 else 0.0
                yr_data[key].append(round(ret, 1))
            yr_data["연도"].append(yr)
        yr_df = pd.DataFrame(yr_data).set_index("연도")

        fig3 = go.Figure()
        colors = {"TOP 10 (%)": "#2563eb", "TOP 5 (%)": "#16a34a", "SPY (%)": "#9ca3af"}
        for col in ["TOP 10 (%)", "TOP 5 (%)", "SPY (%)"]:
            fig3.add_trace(go.Bar(
                name=col.replace(" (%)", ""),
                x=yr_df.index, y=yr_df[col],
                marker_color=colors[col],
                hovertemplate="%{x}<br>%{y:.1f}%<extra></extra>",
            ))
        fig3.add_hline(y=0, line_color="#374151", line_width=0.8)
        fig3.update_layout(
            title="연도별 수익률 (%)",
            barmode="group",
            xaxis=dict(tickmode="linear", dtick=1),
            yaxis_title="수익률 (%)",
            height=380, margin=dict(l=0, r=0, t=40, b=0),
            legend=dict(orientation="h", y=1.02, x=1, xanchor="right"),
        )
        st.plotly_chart(fig3, use_container_width=True)

except Exception as e:
    st.error(f"백테스트 로딩 실패: {e}")

# ── 하단 정보 ────────────────────────────────────────────────
st.divider()
st.caption(
    "6918-321 · S&P500 팩터 모멘텀 전략  |  "
    "Paper Trading (Alpaca)  |  "
    "데이터: yfinance / Alpaca Calendar API"
)
