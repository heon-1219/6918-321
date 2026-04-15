"""데이터 로딩 및 전처리를 담당하는 모듈.

이 파일은 S&P500 가격, 재무 데이터 등 외부 데이터를 읽고,
분석에 사용할 수 있도록 정리하는 기능을 제공합니다.
"""

import pandas as pd


def load_sp500_prices(csv_path: str) -> pd.DataFrame:
    """원시 S&P500 가격 데이터를 로드합니다.

    Args:
        csv_path: 가격 데이터 CSV 파일 경로.

    Returns:
        날짜를 인덱스로 하는 pandas DataFrame.
    """
    # TODO: 실제 데이터 로딩 로직 구현
    return pd.DataFrame()
