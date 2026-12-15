"""Support for K-Weather Living Jisu Sensors."""
import logging
import ssl
import requests
import voluptuous as vol
import async_timeout
import aiohttp
from yarl import URL

import homeassistant.helpers.config_validation as cv

from datetime import datetime
from homeassistant.components.sensor import PLATFORM_SCHEMA
from homeassistant.const import (CONF_NAME, CONF_MONITORED_CONDITIONS)
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.entity import Entity
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import Throttle

from . import tls
from .const import (
    DOMAIN, MODEL, MANUFAC, SW_VERSION, BASE_URL, CONF_AREA, _ITEMS, _ATTR,
    UPDATE_INTERVAL, area_code,
)

_LOGGER = logging.getLogger(__name__)

PLATFORM_SCHEMA = PLATFORM_SCHEMA.extend({
    vol.Required(CONF_AREA): cv.string,
    vol.Optional(CONF_MONITORED_CONDITIONS):
        vol.All(cv.ensure_list, [vol.In(_ITEMS)]),
})

async def async_setup_entry(hass, config_entry, async_add_devices):
    """Add a entity from a config_entry."""
    area = config_entry.data[CONF_AREA]

    sensors = []

    api = KWeatherAPI(area, hass)

    async def async_update_life_weather():
        try:
            # handled by the data update coordinator.
            await api.async_update()

            data = api.result

            rtn = {}

            for key in data:
                rtn[key] = data[key]

            #_LOGGER.error(f"[{DOMAIN}] async_update_life_weather() Error, %s", rtn )

            dt = datetime.now()
            syncdate = dt.strftime("%Y-%m-%d %H:%M:%S")
            rtn['syncdate'] = syncdate

            return rtn
        except Exception as err:
            raise UpdateFailed(f"[{DOMAIN}] Error communicating with API: {err}") from err

    coordinator = DataUpdateCoordinator(
        hass,
        _LOGGER,
        # Name of the data. For logging purposes.
        name="kweather",
        update_method=async_update_life_weather,
        # Polling interval. Will only be polled if there are subscribers.
        update_interval=UPDATE_INTERVAL,
    )

    await coordinator.async_config_entry_first_refresh()

    for key in _ITEMS:
       sensors += [ kweatherSensor(coordinator, key) ]

    async_add_devices(sensors, True)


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
            _LOGGER.error(f'[{DOMAIN}]Failed to update KWeather API status Error: %s', ex)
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


class kweatherSensor(CoordinatorEntity, SensorEntity):

    def __init__(self, coordinator, id):
        """Pass coordinator to CoordinatorEntity."""
        super().__init__(coordinator)

        dt = datetime.now()
        self._id = id
        self._name = None
        self._syncdate = dt.strftime("%Y-%m-%d %H:%M:%S")


    @property
    def unique_id(self):
        """Return the entity ID."""
        return 'sensor.kweather_{}'.format(self._id.lower())


    @property
    def name(self):
        """Return the name of the sensor, if any."""
        if self._name is None:
            self._name = "{}지수".format(_ITEMS[self._id][0])
            return 'kweather_{}'.format(self._id.lower())
        else:
            return self._name

    @property
    def icon(self):
        """Icon to use in the frontend, if any."""
        return _ITEMS[self._id][1]

    @property
    def state(self):
        return str(self.coordinator.data.get("{}{}".format(self._id, "Factor"), '-'))

    @property
    def unit_of_measurement(self):
        """Return the unit of measurement of this sensor."""
        return ""


    async def async_update(self):
        """Get the latest state of the sensor."""
        if self.coordinator is None:
            return

        dt = datetime.now()
        self._syncdate = dt.strftime("%Y-%m-%d %H:%M:%S")


    @property
    def extra_state_attributes(self):
        """Attributes."""

        attr = {}

        for key in _ATTR:
            attr[key] = self.coordinator.data.get("{}{}".format(self._id, key), '-')

        attr["syncdate"] = self.coordinator.data.get("syncdate", '-')

        return attr

    @property
    def device_info(self):
        """Return information about the device."""
        return {
            "identifiers": {(DOMAIN, "living_jisu")},
            "name": 'K-Weather 생활지수',
            "sw_version": SW_VERSION,
            "manufacturer": MANUFAC,
            "model": MODEL,
        }
