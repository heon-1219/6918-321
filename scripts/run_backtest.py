"""백테스트 실행을 위한 스크립트 파일.

이 스크립트는 프로젝트의 기본 실행 흐름을 정의하며,
명령행에서 쉽게 실행할 수 있도록 작성합니다.
"""

from src.bot.trading_bot import TradingBot


if __name__ == "__main__":
    bot = TradingBot()
    bot.execute()
