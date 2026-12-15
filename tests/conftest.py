"""kweather 테스트 공용 설정."""
from pathlib import Path
from unittest.mock import patch

import pytest

from .tls_helpers import Pki

# 발급자 주소를 찾으면 나오는 인터넷 주소 (시험용)
PUBLIC_ADDRESS = "1.1.1.1"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """custom_components/kweather를 불러올 수 있게 한다."""
    yield


@pytest.fixture
def pki(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Pki:
    """Given 시험용 최상위 인증서만 신뢰한다."""
    pki = Pki.create()
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", pki.trust_root_file(tmp_path))
    return pki


@pytest.fixture
def resolver():
    """발급자 주소의 호스트 이름은 기본으로 인터넷 주소로 찾아진다."""
    with patch(
        "custom_components.kweather.tls.async_resolve_addresses",
        return_value=[PUBLIC_ADDRESS],
    ) as resolve:
        yield resolve
