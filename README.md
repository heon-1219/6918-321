# 6918 - 321
Stake:

Chang, Seheon 3.5 <br>
Kim, Hwanseung  2.5 <br>
Jang, Hagyoung 2 // sagichem <br>
Lee, Hojung TBD <br>
Park, Janitor TBD <br>

## S&P500 팩터 모멘텀 전략 봇 프로젝트 구조

```
/README.md
/data
  /raw
  /processed
  /external
/src
  /data
  /features
  /models
  /strategies
  /backtest
  /bot
  /utils
/notebooks
/tests
/docs
/scripts
/config
/output
/references
```

- `data/`: 원시 및 처리된 데이터 저장소
- `src/`: 전략, 모델, 백테스트 및 봇 실행 코드를 포함
- `notebooks/`: 분석 및 개발용 Jupyter 노트북
- `tests/`: 단위 테스트 및 검증 스크립트
- `docs/`: 문서 및 설계 노트
- `scripts/`: 배치 실행 및 자동화 스크립트
- `config/`: 설정 파일
- `output/`: 결과, 리포트, 시각화 출력
- `references/`: 전략 참고 자료 및 논문

## 주요 템플릿 파일 역할

- `src/data/load_data.py`: 원시 데이터를 로드하고 분석용으로 정리합니다.
- `src/features/factor_engineering.py`: 모멘텀과 기타 팩터를 계산합니다.
- `src/models/model.py`: 포트폴리오 선택 또는 모델링 로직을 구현합니다.
- `src/strategies/momentum_strategy.py`: 전략 신호 생성 및 리밸런싱 규칙을 정의합니다.
- `src/backtest/backtester.py`: 전략 성과를 시뮬레이션하여 결과를 평가합니다.- `backtest/engine.py`: 2019~2024년 데이터를 사용해 모멘텀+PBR 전략을 백테스트합니다.- `src/bot/trading_bot.py`: 전체 실행 흐름을 연결하고 실행 진입점을 제공합니다.
- `src/utils/helpers.py`: 공통 유틸리티 함수와 데이터 변환 함수를 모아둡니다.
- `scripts/run_backtest.py`: 터미널에서 백테스트를 실행하는 엔트리포인트입니다.

> 앞으로 코드를 작성할 때는 각 파일, 클래스, 함수의 목적을 명확한 주석과 docstring으로 남겨주세요.
