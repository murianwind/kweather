"""Feature: 케이웨더 API는 TLS 인증서를 검증해 호출한다

  생활지수 값은 HTTPS로 받아 센서 상태로 그대로 보여 준다.
  응답이 위조되지 않도록 서버 인증서를 검증하는 세션으로만 요청한다.
  서버가 중간 인증서를 빠뜨려도 발급자 주소에서 받아 와 검증을 마친다.
  그래도 검증에 실패하면 값을 보여 주지 않고 오류를 남긴다.
"""
from datetime import timedelta
import ssl
from unittest.mock import patch

import aiohttp
from aiohttp.client_reqrep import ConnectionKey
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import aiohttp_client
from homeassistant.util import dt as dt_util
from homeassistant.util import ssl as ssl_util
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from yarl import URL

from custom_components.kweather.const import BASE_URL, DOMAIN, _ITEMS, area_code

from .tls_helpers import (
    AIA_URL,
    ATTACKER_AIA_URL,
    HOST,
    RENEWED_AIA_URL,
    Pki,
    der,
    handshake,
    server_context,
)

pytestmark = pytest.mark.usefixtures("resolver")

AREA = "01"
URL_API = BASE_URL.format(area_code(AREA))


def _api_response() -> dict:
    """케이웨더 API가 돌려주는 모양의 응답."""
    return {f"{key}Factor": "50" for key in _ITEMS}


def _add_entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="서울/경기",
        data={"area": AREA},
        unique_id=f"kweather-area-{AREA}",
    )
    entry.add_to_hass(hass)
    return entry


class FakeKWeatherServer:
    """중간 인증서 없이 서버 인증서 하나만 보내는 케이웨더 서버 흉내.

    요청에 쓴 TLS 설정으로 실제 OpenSSL 핸드셰이크를 해서, 검증에 실패하면
    aiohttp가 내는 인증서 오류를 그대로 낸다.
    """

    def __init__(self, aioclient_mock, cert, key) -> None:
        self.present(cert, key)
        self.ssl_used: list = []
        original = aioclient_mock.match_request

        async def match_request(method, url, **kwargs):
            if URL(url).host == HOST:
                self.ssl_used.append(kwargs.get("ssl"))
                self._handshake(kwargs.get("ssl"))
            return await original(method, url, **kwargs)

        # 세션이 만들어지기 전에 바꿔 두어야 세션이 이 함수를 쓴다.
        aioclient_mock.match_request = match_request

    def present(self, cert, key) -> None:
        """서버가 보여 줄 인증서를 바꾼다."""
        self._context = server_context(cert, key)

    def _handshake(self, client) -> None:
        if client is False:
            # 검증을 끈 요청은 어떤 인증서를 보여 줘도 통과한다.
            return
        if not isinstance(client, ssl.SSLContext):
            # ssl 인자가 없거나(None) True면 기본 검증(신뢰 목록만 사용)이다.
            client = ssl_util.create_client_context()
        try:
            handshake(client, self._context)
        except ssl.SSLError as err:
            key = ConnectionKey(HOST, 443, True, True, None, None, None)
            raise aiohttp.ClientConnectorCertificateError(key, err) from err


@pytest.fixture
def peer_certificate():
    """서버에 직접 붙어 인증서를 읽는 단계는 시험 서버의 인증서를 돌려준다."""
    with patch(
        "custom_components.kweather.tls.async_fetch_peer_certificate"
    ) as fetch:
        yield fetch


def _sensor_states(hass: HomeAssistant) -> list[str]:
    return [state.state for state in hass.states.async_all("sensor")]


async def test_api_session_verifies_tls_certificate(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Scenario: 생활지수를 받아 올 때 인증서를 검증하는 세션을 쓴다."""
    # Given 케이웨더 API가 정상 응답한다
    aioclient_mock.get(URL_API, json=_api_response())
    entry = _add_entry(hass)

    session_requests = []

    def _record(hass_arg, *args, **kwargs):
        session_requests.append((args, kwargs))
        return aiohttp_client.async_get_clientsession(hass_arg, *args, **kwargs)

    # When kweather 통합을 설정해 첫 갱신을 한다
    with patch(
        "custom_components.kweather.coordinator.async_get_clientsession",
        side_effect=_record,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    # Then API 요청에 쓴 세션은 모두 기본(인증서 검증) 세션이다
    assert session_requests, "API 세션을 한 번도 얻지 않았다"
    for args, kwargs in session_requests:
        assert args == (), args
        assert kwargs.get("verify_ssl", True) is True, kwargs
    # And 센서 12개가 API 값을 그대로 보여 준다
    assert _sensor_states(hass) == ["50"] * len(_ITEMS)


async def test_missing_intermediate_is_fetched_and_sensors_update(
    hass: HomeAssistant, aioclient_mock, pki: Pki, peer_certificate
) -> None:
    """Scenario: 서버가 중간 인증서를 빠뜨려도 받아 와서 센서 값을 보여 준다."""
    # Given 케이웨더 서버가 중간 인증서 없이 서버 인증서만 보낸다
    server = FakeKWeatherServer(aioclient_mock, pki.leaf, pki.leaf_key)
    peer_certificate.return_value = pki.leaf
    aioclient_mock.get(URL_API, json=_api_response())
    # And 서버 인증서의 발급자 주소가 진짜 중간 인증서를 준다
    aioclient_mock.get(AIA_URL, content=der(pki.intermediate))

    # When kweather 통합을 설정한다
    entry = _add_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Then 첫 요청은 기본 검증으로 실패하고, 두 번째 요청은 받아 온 설정으로 성공한다
    assert len(server.ssl_used) == 2
    assert server.ssl_used[0] is True
    assert isinstance(server.ssl_used[1], ssl.SSLContext)
    # And 센서 12개가 API 값을 보여 준다
    assert _sensor_states(hass) == ["50"] * len(_ITEMS)

    # When 다음 갱신 시각이 된다
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(hours=1, seconds=1))
    # 정기 갱신은 백그라운드 작업으로 돈다.
    await hass.async_block_till_done(wait_background_tasks=True)

    # Then 만들어 둔 설정을 다시 써서 한 번에 성공한다
    assert len(server.ssl_used) == 3
    assert server.ssl_used[2] is server.ssl_used[1]
    assert _sensor_states(hass) == ["50"] * len(_ITEMS)


async def test_unverifiable_certificate_makes_sensors_unavailable(
    hass: HomeAssistant,
    aioclient_mock,
    pki: Pki,
    peer_certificate,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Scenario: 받아 와도 검증할 수 없는 인증서면 센서는 값을 보여 주지 않고 오류를 남긴다."""
    # Given kweather가 정상 값으로 동작 중이다
    server = FakeKWeatherServer(aioclient_mock, pki.leaf, pki.leaf_key)
    peer_certificate.return_value = pki.leaf
    aioclient_mock.get(URL_API, json=_api_response())
    aioclient_mock.get(AIA_URL, content=der(pki.intermediate))
    aioclient_mock.get(ATTACKER_AIA_URL, content=der(pki.attacker_root))
    entry = _add_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _sensor_states(hass) == ["50"] * len(_ITEMS)

    # And 공격자가 끼어들어 자기 최상위 키로 서명한 인증서를 보여 준다
    server.present(pki.attacker_leaf, pki.attacker_leaf_key)
    peer_certificate.return_value = pki.attacker_leaf

    # When 다음 갱신 시각이 된다
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(hours=1, seconds=1))
    # 정기 갱신은 백그라운드 작업으로 돈다.
    await hass.async_block_till_done(wait_background_tasks=True)

    # Then 어느 요청도 인증서 검증을 끄지 않았다
    assert False not in server.ssl_used
    # And 센서 12개 모두 사용할 수 없음으로 바뀐다
    assert _sensor_states(hass) == [STATE_UNAVAILABLE] * len(_ITEMS)
    # And 인증서 검증 실패가 로그에 남는다
    assert "certificate verify failed" in caplog.text


async def test_cached_setting_is_rebuilt_when_server_certificate_changes(
    hass: HomeAssistant, aioclient_mock, pki: Pki, peer_certificate
) -> None:
    """Scenario: 서버 인증서가 바뀌어 만들어 둔 설정으로 검증에 실패하면 새로 만든다."""
    # Given 중간 인증서를 받아 와 정상 동작 중이다
    server = FakeKWeatherServer(aioclient_mock, pki.leaf, pki.leaf_key)
    peer_certificate.return_value = pki.leaf
    aioclient_mock.get(URL_API, json=_api_response())
    aioclient_mock.get(AIA_URL, content=der(pki.intermediate))
    aioclient_mock.get(RENEWED_AIA_URL, content=der(pki.renewed_intermediate))
    entry = _add_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    first_setting = server.ssl_used[1]

    # And 서버가 다른 중간 인증서로 발급한 새 인증서로 바꾼다
    server.present(pki.renewed_leaf, pki.renewed_leaf_key)
    peer_certificate.return_value = pki.renewed_leaf

    # When 다음 갱신 시각이 된다
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(hours=1, seconds=1))
    # 정기 갱신은 백그라운드 작업으로 돈다.
    await hass.async_block_till_done(wait_background_tasks=True)

    # Then 만들어 둔 설정으로 한 번 실패한 뒤 새 설정으로 성공한다
    assert server.ssl_used[2] is first_setting
    assert len(server.ssl_used) == 4
    assert isinstance(server.ssl_used[3], ssl.SSLContext)
    assert server.ssl_used[3] is not first_setting
    assert _sensor_states(hass) == ["50"] * len(_ITEMS)


@pytest.mark.parametrize(
    "failure",
    [OSError("connection reset"), ValueError("서버 인증서를 읽지 못함")],
    ids=["connection_reset", "no_peer_certificate"],
)
async def test_failure_while_completing_chain_keeps_original_error_as_reason(
    hass: HomeAssistant,
    failure: Exception,
    aioclient_mock,
    pki: Pki,
    peer_certificate,
) -> None:
    """Scenario: 중간 인증서를 받는 도중 오류가 나도 원래 인증서 오류가 설정 실패 이유로 남는다."""
    # Given 서버가 중간 인증서를 빠뜨리고, 서버 인증서를 읽는 단계도 실패한다
    FakeKWeatherServer(aioclient_mock, pki.leaf, pki.leaf_key)
    peer_certificate.side_effect = failure
    aioclient_mock.get(URL_API, json=_api_response())

    # When kweather 통합을 설정한다
    entry = _add_entry(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Then 센서는 만들어지지 않는다 (항목은 다시 시도 상태가 된다)
    assert _sensor_states(hass) == []
    # And 항목은 다시 시도 상태이고, 통합 화면에 보이는 이유는 원래 인증서 검증 실패다
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert "certificate verify failed" in entry.reason
