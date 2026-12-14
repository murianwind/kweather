"""kweather 테스트 공용 설정."""
import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """custom_components/kweather를 불러올 수 있게 한다."""
    yield
