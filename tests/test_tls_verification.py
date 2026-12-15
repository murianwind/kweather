"""Feature: 케이웨더 API는 TLS 인증서를 검증해 호출한다

  생활지수 값은 HTTPS로 받아 센서 상태로 그대로 보여 준다.
  응답이 위조되지 않도록 서버 인증서를 검증하는 세션으로만 요청한다.
  인증서 검증에 실패하면 값을 보여 주지 않고 오류를 남긴다.
"""
from datetime import timedelta
import ssl
from unittest.mock import patch

import aiohttp
from aiohttp.client_reqrep import ConnectionKey
import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import aiohttp_client
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.kweather.const import BASE_URL, DOMAIN, _AREA_CD, _ITEMS

AREA = "01"
URL = BASE_URL.format(_AREA_CD[AREA])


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


def _certificate_error() -> aiohttp.ClientConnectorCertificateError:
    """서버 인증서 검증 실패 때 aiohttp가 내는 오류."""
    key = ConnectionKey("weather.kweather.co.kr", 443, True, True, None, None, None)
    return aiohttp.ClientConnectorCertificateError(
        key, ssl.SSLCertVerificationError("certificate verify failed")
    )


def _sensor_states(hass: HomeAssistant) -> list[str]:
    return [state.state for state in hass.states.async_all("sensor")]


async def test_api_session_verifies_tls_certificate(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Scenario: 생활지수를 받아 올 때 인증서를 검증하는 세션을 쓴다."""
    # Given 케이웨더 API가 정상 응답한다
    aioclient_mock.get(URL, json=_api_response())
    entry = _add_entry(hass)

    session_requests = []

    def _record(hass_arg, *args, **kwargs):
        session_requests.append((args, kwargs))
        return aiohttp_client.async_get_clientsession(hass_arg, *args, **kwargs)

    # When kweather 통합을 설정해 첫 갱신을 한다
    with patch(
        "custom_components.kweather.sensor.async_get_clientsession",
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


async def test_certificate_error_makes_sensors_unavailable(
    hass: HomeAssistant, aioclient_mock, caplog: pytest.LogCaptureFixture
) -> None:
    """Scenario: 서버 인증서 검증에 실패하면 센서는 값을 보여 주지 않고 오류를 남긴다."""
    # Given kweather가 정상 값으로 동작 중이다
    aioclient_mock.get(URL, json=_api_response())
    entry = _add_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _sensor_states(hass) == ["50"] * len(_ITEMS)

    # And 서버 인증서 검증이 실패한다
    aioclient_mock.clear_requests()
    aioclient_mock.get(URL, exc=_certificate_error())

    # When 다음 갱신 시각이 된다
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(hours=1, seconds=1))
    await hass.async_block_till_done()

    # Then 센서 12개 모두 사용할 수 없음으로 바뀐다
    assert _sensor_states(hass) == [STATE_UNAVAILABLE] * len(_ITEMS)
    # And 인증서 오류가 로그에 남는다
    assert "certificate verify failed" in caplog.text
