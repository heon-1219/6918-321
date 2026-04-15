# Alpaca Quant Trading Bot

S&P500 팩터 모멘텀 전략을 Alpaca 페이퍼 트레이딩에 연결하는 자동화 봇입니다.

## 설치 및 설정

1. **환경 변수 설정** (`.env` 파일 또는 시스템 환경 변수):
   ```
   APCA_API_KEY_ID=your_api_key
   APCA_API_SECRET_KEY=your_secret_key
   APCA_API_BASE_URL=https://paper-api.alpaca.markets
   ```

2. **필요한 데이터 파일 준비**:
   - `data/prices.csv`: 일별 가격 데이터 (date, symbol, price 컬럼)
   - `data/fundamentals.csv`: 펀더멘털 데이터 (symbol, price, book_value_per_share 컬럼)

## 사용법

### 연결 테스트
```bash
python main.py test
```

### 백테스트 실행
```bash
python main.py backtest --prices data/prices.csv --fundamentals data/fundamentals.csv
```

### 한 번 트레이딩 실행
```bash
python main.py trade-once
```

### 지속 트레이딩 (매일 16:00 실행)
```bash
python main.py trade-loop
```

## 프로젝트 구조

- `core/`: Alpaca API 연결, 주문 관리, 리스크 관리
- `universe/`: 투자 유니버스 (S&P500)
- `factors/`: 모멘텀, 밸류 팩터 계산
- `strategies/`: 팩터 모멘텀 전략
- `rebalancer/`: 월말 리밸런싱 로직
- `scheduler/`: 봇 실행 스케줄링
- `backtest/`: 전략 검증 엔진
- `dashboard/`: 성과 모니터링 (미구현)

## 주의사항

- **페이퍼 트레이딩 전용**: 실제 자금 사용 시 리스크를 충분히 이해하세요.
- **데이터 품질**: 전략 성과는 입력 데이터 품질에 따라 결정됩니다.
- **API 제한**: Alpaca API 호출 한계를 확인하세요.
- **리스크 관리**: 실제 운용 시 추가 리스크 관리를 구현하세요.

## 라이선스

이 프로젝트는 교육 및 연구 목적으로만 사용하세요.