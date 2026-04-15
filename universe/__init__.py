"""유니버스 관련 유틸리티 모듈 패키지.

이 패키지에는 투자 전략에서 사용하는 종목 리스트를
자동으로 내려받고 관리하는 코드가 포함됩니다.
"""

from .sp500 import get_sp500_symbols

__all__ = ["get_sp500_symbols"]
