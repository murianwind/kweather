"""케이웨더 생활지수 API와 갱신 coordinator."""
import logging
import ssl

import aiohttp
from yarl import URL

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import tls
from .const import BASE_URL, CONF_AREA, DOMAIN, UPDATE_INTERVAL, _ITEMS, area_code

_LOGGER = logging.getLogger(__name__)


def async_create_coordinator(hass: HomeAssistant, entry: ConfigEntry) -> DataUpdateCoordinator:
    """설정 항목의 지역 값을 한 시간마다 받는 coordinator를 만든다."""
    api = KWeatherAPI(entry.data[CONF_AREA], hass)

    async def async_update_life_weather():
        try:
            await api.async_update()
        except Exception as err:
            raise UpdateFailed(f"[{DOMAIN}] Error communicating with API: {err}") from err

        data = dict(api.result)
        data["syncdate"] = dt_util.now().strftime("%Y-%m-%d %H:%M:%S")
        return data

    return DataUpdateCoordinator(
        hass,
        _LOGGER,
        config_entry=entry,
        name=DOMAIN,
        update_method=async_update_life_weather,
        update_interval=UPDATE_INTERVAL,
    )


def _validate_life_index(result) -> None:
    """응답이 생활지수 값을 담은 JSON 객체인지 확인하고, 아니면 이유를 담아 ValueError를 낸다."""
    if not isinstance(result, dict):
        raise ValueError(
            f"응답 형식이 올바르지 않습니다: JSON 객체 대신 "
            f"{type(result).__name__} 값을 받았습니다"
        )
    if not any(f"{key}Factor" in result for key in _ITEMS):
        raise ValueError("응답 형식이 올바르지 않습니다: 생활지수 값이 없습니다")


class KWeatherAPI:
    """KWeather API."""

    def __init__(self, area, hass):
        """Initialize the KWeather API.."""
        self._hass  = hass
        self.area   = area
        self.result = {}
        # 서버가 빠뜨린 중간 인증서를 더한 검증 설정. 필요할 때 만들고 다시 쓴다.
        self._ssl_context: ssl.SSLContext | None = None

    async def async_update(self):
        """Update function for updating api information."""
        try:
            session = async_get_clientsession(self._hass)

            url = BASE_URL.format(area_code(self.area))

            try:
                result = await self._async_get(session, url)
            except aiohttp.ClientConnectorCertificateError:
                if not await self._async_complete_certificate_chain(session, url):
                    raise
                result = await self._async_get(session, url)
            _validate_life_index(result)
            self.result = result
            #_LOGGER.error(f"[{DOMAIN}] %s", self.result)

        except Exception as ex:
            # 실패는 설정 단계에서는 HA가, 주기 갱신에서는 coordinator가 기록한다.
            # 여기서 ERROR로 남기면 설정을 다시 시도할 때마다 로그가 쌓인다.
            _LOGGER.debug("[%s] Failed to update KWeather API status Error: %s", DOMAIN, ex)
            raise

    async def _async_get(self, session, url):
        response = await session.get(
            url, timeout=30, ssl=self._ssl_context or True
        )
        response.raise_for_status()
        return await response.json()

    async def _async_complete_certificate_chain(self, session, url) -> bool:
        """서버 인증서 검증에 실패했을 때 빠진 중간 인증서를 받아 검증 설정을 만든다."""
        try:
            leaf = await tls.async_fetch_peer_certificate(URL(url).host)
            context = await tls.async_build_completing_context(self._hass, session, leaf)
        except (OSError, TimeoutError, ValueError) as err:
            # 원래 인증서 오류가 로그에 남도록 이 단계의 오류는 삼킨다.
            _LOGGER.debug("[%s] 중간 인증서를 받지 못함: %s", DOMAIN, err)
            return False
        if context is None:
            return False
        _LOGGER.debug("[%s] 서버가 빠뜨린 중간 인증서를 받아 검증에 더함", DOMAIN)
        self._ssl_context = context
        return True
