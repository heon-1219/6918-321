"""팩터 계산 및 모멘텀 지표를 생성하는 모듈.

이 파일은 팩터를 정의하고, 가격 및 재무 데이터를 이용해
전략에서 사용할 특징(feature)을 생성합니다.
"""

import pandas as pd


def compute_momentum(prices: pd.DataFrame, lookback_months: int) -> pd.DataFrame:
    """모멘텀 지표를 계산합니다.

    Args:
        prices: 주가 데이터프레임.
        lookback_months: 모멘텀을 계산할 기간(월).

    Returns:
        종목별 모멘텀 스코어가 포함된 DataFrame.
    """
    # TODO: 모멘텀 계산 로직 구현
    return pd.DataFrame()
