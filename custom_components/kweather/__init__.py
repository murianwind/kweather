""" K-Weather Living Jisu Sensor For Home Assistant """
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import device_registry as dr
import homeassistant.helpers.config_validation as cv

from .const import CONF_AREA, DOMAIN, PLATFORM, area_code
from .coordinator import async_create_coordinator

# 통합 구성 요소 화면으로만 설정한다. YAML에 있으면 지우라고 알린다.
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Set up kweather from a config entry."""
    area = entry.data.get(CONF_AREA)
    if area_code(area) is None:
        raise ConfigEntryError(f"알 수 없는 지역 코드입니다: {area}")

    # 첫 갱신은 플랫폼으로 넘기기 전에 한다. 여기서 실패하면 항목이 '다시 시도' 상태가 되어
    # Home Assistant가 나중에 다시 설정한다(플랫폼 안에서 실패하면 다시 시도하지 않는다).
    coordinator = async_create_coordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORM)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORM)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Allow the user to remove any kweather device from the device page.

    A removed device and its sensors are created again when the entry reloads.
    """
    return True
