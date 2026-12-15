"""Feature: 케이웨더 API는 TLS 인증서를 검증해 호출한다

  생활지수 값은 HTTPS로 받아 센서 상태로 그대로 보여 준다.
  응답이 위조되지 않도록 서버 인증서를 검증하는 세션으로만 요청한다.
"""
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import aiohttp_client
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.kweather.const import BASE_URL, DOMAIN, _AREA_CD, _ITEMS

AREA = "01"


def _api_response() -> dict:
    """케이웨더 API가 돌려주는 모양의 응답."""
    return {f"{key}Factor": "50" for key in _ITEMS}


async def test_api_session_verifies_tls_certificate(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Scenario: 생활지수를 받아 올 때 인증서를 검증하는 세션을 쓴다."""
    # Given 케이웨더 API가 정상 응답한다
    aioclient_mock.get(BASE_URL.format(_AREA_CD[AREA]), json=_api_response())
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="서울/경기",
        data={"area": AREA},
        unique_id=f"kweather-area-{AREA}",
    )
    entry.add_to_hass(hass)

    session_requests = []

    def _record(hass_arg, *args, **kwargs):
        session_requests.append(kwargs)
        return aiohttp_client.async_get_clientsession(hass_arg, *args, **kwargs)

    # When kweather 통합을 설정해 첫 갱신을 한다
    with patch(
        "custom_components.kweather.sensor.async_get_clientsession",
        side_effect=_record,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    # Then API 요청에 쓴 세션은 모두 인증서 검증을 끄지 않았다
    assert session_requests, "API 세션을 한 번도 얻지 않았다"
    for kwargs in session_requests:
        assert kwargs.get("verify_ssl", True) is True, kwargs
    # And 센서는 API 값을 그대로 보여 준다
    entity_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, "sensor.kweather_picnic"
    )
    assert hass.states.get(entity_id).state == "50"
