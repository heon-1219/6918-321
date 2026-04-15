# 프로젝트 구조 및 역할

이 문서는 각 폴더와 주요 파일의 역할을 설명합니다.

- `src/data/load_data.py`: 원시 데이터를 로드하고 정리합니다.
- `src/features/factor_engineering.py`: 팩터와 모멘텀 지표를 계산합니다.
- `src/models/model.py`: 팩터 기반 선택 모델을 정의합니다.
- `src/strategies/momentum_strategy.py`: 모멘텀 전략 로직을 작성합니다.
- `src/backtest/backtester.py`: 전략 성과를 시뮬레이션합니다.
- `src/bot/trading_bot.py`: 실행 흐름을 연결하고, 전략을 관리합니다.
- `src/utils/helpers.py`: 공통 유틸리티 함수와 데이터 변환을 제공합니다.
- `universe/sp500.py`: S&P500 종목 리스트를 가져오는 유니버스 관리 모듈입니다.
- `rebalancer/rebalancer.py`: 월말 자동 리밸런싱 로직을 제공합니다.
- `backtest/engine.py`: 2019~2024년 데이터를 사용해 전략을 검증하는 백테스트 엔진입니다.
- `scripts/run_backtest.py`: 명령행에서 백테스트를 실행하는 진입점입니다.
- `config/config.yaml`: 기본 설정 값을 정의합니다.
- `tests/`: 주요 모듈의 기능을 검증하는 테스트를 작성합니다.

> 앞으로 코드를 작성할 때는 각 모듈의 역할을 주석과 함수/클래스 문서화 문자열로 명확히 남겨주세요.
