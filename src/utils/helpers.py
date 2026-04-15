"""공통 헬퍼 함수 및 유틸리티를 모아 둔 모듈.

이 파일에는 여러 모듈에서 재사용 가능한 변환, 검증 또는
데이터 처리 도우미 함수를 둡니다.
"""

import pandas as pd


def ensure_datetime_index(df: pd.DataFrame, date_col: str = "date") -> pd.DataFrame:
    """데이터프레임의 인덱스를 datetime 타입으로 변환합니다."""
    # TODO: 날짜 인덱스 검사 및 변환 로직 구현
    return df
