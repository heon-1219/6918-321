"""알파카 퀀트 프로젝트의 진입점.

이 스크립트는 초기 설정, Alpaca 연결, 전략 실행을 연결합니다.
"""

import argparse
import sys

from alpaca_quant.core import AlpacaClient, AlpacaConfig
from alpaca_quant.scheduler.bot_runner import BotRunner


def test_connection() -> None:
    """Alpaca 연결을 테스트합니다."""
    try:
        config = AlpacaConfig.from_env()
        client = AlpacaClient(config)

        # 연결 테스트
        symbols = client.get_symbols(status="active", asset_class="us_equity")
        print(f"✅ Alpaca 연결 성공! 활성 US 주식: {len(symbols)}개")

        # 계좌 정보 테스트
        account = client._request("account")
        print(f"계좌 현금: ${float(account.get('cash', 0)):.2f}")
        print(f"구매력: ${float(account.get('buying_power', 0)):.2f}")

    except Exception as e:
        print(f"❌ Alpaca 연결 실패: {e}")
        sys.exit(1)


def run_backtest() -> None:
    """백테스트를 실행합니다."""
    from alpaca_quant.backtest.engine import main as backtest_main
    backtest_main()


def run_trading_once() -> None:
    """한 번의 트레이딩을 실행합니다."""
    runner = BotRunner()
    runner.run_once()


def run_trading_loop() -> None:
    """지속적인 트레이딩 루프를 실행합니다."""
    runner = BotRunner()
    try:
        runner.run_loop()
    except KeyboardInterrupt:
        print("트레이딩 루프 중단")


def main() -> None:
    parser = argparse.ArgumentParser(description="Alpaca Quant Trading Bot")
    parser.add_argument(
        "command",
        choices=["test", "backtest", "trade-once", "trade-loop"],
        help="실행할 명령"
    )

    args = parser.parse_args()

    if args.command == "test":
        test_connection()
    elif args.command == "backtest":
        run_backtest()
    elif args.command == "trade-once":
        print("한 번의 트레이딩 실행...")
        run_trading_once()
    elif args.command == "trade-loop":
        print("지속 트레이딩 루프 시작...")
        run_trading_loop()


if __name__ == "__main__":
    main()
