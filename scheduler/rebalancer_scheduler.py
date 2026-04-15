"""매월 마지막 거래일 자동 리밸런싱 스케줄러.

실행 규칙:
- 매월 마지막 거래일 15:50 ET (미국 동부시간)에 실행
- Alpaca /calendar API로 공휴일 포함한 정확한 마지막 거래일 산출
- 장이 열린 날만 실행 (공휴일 자동 제외)
- 실행 로그 logs/scheduler.log 에 저장
- 다음 실행 예정일 콘솔 + 로그 출력

사용법:
    cd ~/Desktop/6918-321
    PYTHONPATH=. python3 scheduler/rebalancer_scheduler.py
"""

from __future__ import annotations

import datetime
import json
import logging
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

# ── 경로 설정 ────────────────────────────────────────────────
ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / "alpaca_quant" / ".env"
LOG_PATH = ROOT_DIR / "logs" / "scheduler.log"

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv

# ── 로깅: 파일 + 콘솔 동시 출력 ─────────────────────────────
LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

_fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s",
                          datefmt="%Y-%m-%d %H:%M:%S")
_file_h = logging.FileHandler(LOG_PATH, encoding="utf-8")
_file_h.setFormatter(_fmt)
_stream_h = logging.StreamHandler(sys.stdout)
_stream_h.setFormatter(_fmt)

logger = logging.getLogger("scheduler")
logger.setLevel(logging.INFO)
logger.addHandler(_file_h)
logger.addHandler(_stream_h)

# ── 파라미터 ──────────────────────────────────────────────────
ET = ZoneInfo("America/New_York")
EXEC_HOUR = 15
EXEC_MINUTE = 50


# ════════════════════════════════════════════════════════════
# Alpaca 캘린더 API
# ════════════════════════════════════════════════════════════

def _alpaca_headers() -> dict:
    load_dotenv(ENV_PATH)
    return {
        "APCA-API-KEY-ID":     os.environ["APCA_API_KEY_ID"],
        "APCA-API-SECRET-KEY": os.environ["APCA_API_SECRET_KEY"],
    }


def _alpaca_base() -> str:
    load_dotenv(ENV_PATH)
    return os.environ.get(
        "APCA_API_BASE_URL", "https://paper-api.alpaca.markets/v2"
    ).rstrip("/")


def get_market_calendar(start: str, end: str) -> list[dict]:
    """Alpaca /calendar API로 시장 개장일 목록을 조회합니다.

    Args:
        start: 'YYYY-MM-DD'
        end:   'YYYY-MM-DD'

    Returns:
        [{"date": "2024-01-02", "open": "09:30", "close": "16:00"}, ...]
    """
    url = f"{_alpaca_base()}/calendar?start={start}&end={end}"
    req = urllib.request.Request(url, headers=_alpaca_headers())
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"캘린더 조회 실패 {e.code}: {e.read().decode()}")


def is_market_open_today() -> bool:
    """오늘이 시장 개장일인지 확인합니다."""
    today = datetime.date.today().isoformat()
    return len(get_market_calendar(today, today)) > 0


def get_last_trading_day(year: int, month: int) -> datetime.date:
    """해당 연월의 마지막 거래일을 반환합니다.

    Alpaca 캘린더 기준으로 공휴일을 자동 제외합니다.
    """
    first = datetime.date(year, month, 1)
    if month == 12:
        last = datetime.date(year, 12, 31)
    else:
        last = datetime.date(year, month + 1, 1) - datetime.timedelta(days=1)

    calendar = get_market_calendar(first.isoformat(), last.isoformat())
    if not calendar:
        raise RuntimeError(f"{year}-{month:02d} 개장일을 찾을 수 없습니다.")

    return datetime.date.fromisoformat(calendar[-1]["date"])


# ════════════════════════════════════════════════════════════
# 스케줄 계산
# ════════════════════════════════════════════════════════════

def get_next_execution_dt() -> datetime.datetime:
    """다음 실행 예정 시각을 ET 기준 datetime으로 반환합니다.

    현재 달의 마지막 거래일 15:50 ET가 아직 안 지났으면 그 시각,
    이미 지났으면 다음 달의 마지막 거래일 15:50 ET를 반환합니다.
    """
    now_et = datetime.datetime.now(tz=ET)

    def _make_exec_dt(y: int, m: int) -> datetime.datetime:
        ltd = get_last_trading_day(y, m)
        return datetime.datetime(y, m, ltd.day, EXEC_HOUR, EXEC_MINUTE,
                                 tzinfo=ET)

    exec_dt = _make_exec_dt(now_et.year, now_et.month)

    if now_et >= exec_dt:
        # 이번 달 실행 시각이 지났으면 다음 달로
        if now_et.month == 12:
            exec_dt = _make_exec_dt(now_et.year + 1, 1)
        else:
            exec_dt = _make_exec_dt(now_et.year, now_et.month + 1)

    return exec_dt


# ════════════════════════════════════════════════════════════
# 대기 루프
# ════════════════════════════════════════════════════════════

def sleep_until(target: datetime.datetime) -> None:
    """목표 시각까지 대기합니다.

    남은 시간에 따라 수면 간격을 조절합니다:
    - > 1시간  : 1시간마다 로그
    - 1시간~1분 : 1분마다 로그
    - < 1분    : 정밀 대기
    """
    while True:
        now = datetime.datetime.now(tz=ET)
        remaining = (target - now).total_seconds()

        if remaining <= 0:
            break

        if remaining > 3600:
            hours = remaining / 3600
            logger.info("대기 중 — 다음 실행까지 %.1f 시간 (목표: %s ET)",
                        hours, target.strftime("%Y-%m-%d %H:%M"))
            time.sleep(min(3600, remaining - 60))

        elif remaining > 60:
            logger.info("대기 중 — 다음 실행까지 %.0f 분", remaining / 60)
            time.sleep(min(60, remaining - 5))

        else:
            logger.info("실행 임박 — %.0f 초 후 시작", remaining)
            time.sleep(max(1, remaining - 1))


# ════════════════════════════════════════════════════════════
# 실행 로직
# ════════════════════════════════════════════════════════════

def run_rebalance() -> None:
    """리밸런싱 1회 실행.

    실행 순서:
      1. 장 개장 여부 확인 (공휴일 제외)
      2. MarketFilter — SPY MA200 기준 장세 판단
         - BEAR → 전량 매도 후 종료
         - BULL → 아래 리밸런싱 진행
      3. trading_executor.run() — TOP 10 팩터 리밸런싱
    """
    logger.info("━" * 60)
    logger.info("리밸런싱 실행 시작 — %s ET",
                datetime.datetime.now(tz=ET).strftime("%Y-%m-%d %H:%M:%S"))
    logger.info("━" * 60)

    # 1. 장 개장 여부 재확인
    if not is_market_open_today():
        logger.warning("오늘은 시장 휴장일 — 실행 건너뜀")
        return

    try:
        # 2. 시장 상태 필터 (BEAR 이면 청산 후 조기 종료)
        from alpaca_quant.core.trading_executor import AlpacaAPI
        from alpaca_quant.core.market_filter import MarketFilter

        api = AlpacaAPI.from_env()
        mf = MarketFilter(api)

        if not mf.check_and_act():
            logger.warning("하락장 — 리밸런싱 건너뜀 (현금 보유)")
            return

        # 3. 상승장 → TOP 10 리밸런싱 실행
        from alpaca_quant.core.trading_executor import run
        run()
        logger.info("리밸런싱 완료")

    except Exception as exc:
        logger.error("리밸런싱 중 오류 발생: %s", exc, exc_info=True)

    logger.info("━" * 60)


# ════════════════════════════════════════════════════════════
# 메인 루프
# ════════════════════════════════════════════════════════════

def main() -> None:
    """스케줄러 메인 루프."""
    logger.info("스케줄러 시작 — 로그: %s", LOG_PATH)

    while True:
        try:
            next_dt = get_next_execution_dt()
            next_dt_kst = next_dt.astimezone(ZoneInfo("Asia/Seoul"))

            logger.info("다음 실행 예정일: %s ET  (%s KST)",
                        next_dt.strftime("%Y-%m-%d %H:%M"),
                        next_dt_kst.strftime("%Y-%m-%d %H:%M"))

            print()
            print("┌─────────────────────────────────────────────┐")
            print(f"  다음 실행 예정:  {next_dt.strftime('%Y-%m-%d %H:%M')} ET")
            print(f"                   {next_dt_kst.strftime('%Y-%m-%d %H:%M')} KST")
            print(f"  로그 파일:       {LOG_PATH}")
            print("└─────────────────────────────────────────────┘")

            sleep_until(next_dt)
            run_rebalance()

            # 실행 직후 동일 시각 재진입 방지 (60초 대기)
            time.sleep(60)

        except KeyboardInterrupt:
            logger.info("스케줄러 종료 (Ctrl+C)")
            print("\n스케줄러 종료")
            break

        except Exception as exc:
            logger.error("스케줄러 오류: %s — 60초 후 재시도", exc, exc_info=True)
            time.sleep(60)


if __name__ == "__main__":
    main()
