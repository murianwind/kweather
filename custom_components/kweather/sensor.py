"""Support for K-Weather Living Jisu Sensors."""
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MODEL, MANUFAC, SW_VERSION, _ITEMS, _ATTR


async def async_setup_entry(hass, config_entry, async_add_devices):
    """Add a entity from a config_entry."""
    coordinator = config_entry.runtime_data
    async_add_devices(kweatherSensor(coordinator, key) for key in _ITEMS)


class kweatherSensor(CoordinatorEntity, SensorEntity):

    def __init__(self, coordinator, id):
        """Pass coordinator to CoordinatorEntity."""
        super().__init__(coordinator)

        self._id = id
        # 새로 설치할 때 쓸 엔티티 ID. 이미 등록된 센서는 기존 ID를 그대로 쓴다.
        self.entity_id = 'sensor.kweather_{}'.format(id.lower())
        self._attr_name = "{}지수".format(_ITEMS[id][0])


    @property
    def unique_id(self):
        """Return the entity ID."""
        return 'sensor.kweather_{}'.format(self._id.lower())


    @property
    def icon(self):
        """Icon to use in the frontend, if any."""
        return _ITEMS[self._id][1]

    @property
    def native_value(self):
        """지수 값. 받지 못했으면 '-'."""
        return str(self.coordinator.data.get("{}{}".format(self._id, "Factor"), '-'))


    @property
    def extra_state_attributes(self):
        """Attributes."""

        # 빈 단위 속성은 기록 화면의 표시를 지금처럼 두려고 내보낸다. native 단위로 주면
        # 숫자 센서로 취급되어 '-' 값을 쓸 수 없으므로 일반 속성으로 둔다.
        attr = {"unit_of_measurement": ""}

        for name, key in _ATTR.items():
            attr[name] = self.coordinator.data.get("{}{}".format(self._id, key), '-')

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
