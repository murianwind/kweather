"""kweather constants."""
from datetime import timedelta
from typing import NamedTuple

DOMAIN   = "kweather"
PLATFORM = [ "sensor" ]

SW_VERSION = "1.3.4"
MODEL   = "K-Weather 생활지수"
MANUFAC = "Kweather"

BASE_URL = "https://weather.kweather.co.kr/weather/life_weather/get_life_factor_list/{}"

class Area(NamedTuple):
    """설정 화면에 보일 지역 이름과 케이웨더 지역 코드."""

    name: str
    code: str


# 지역 번호별 이름과 코드. 지역을 더하거나 바꿀 때는 이 표만 고친다.
AREAS: dict[str, Area] = {
    '01' : Area('서울/경기', '11B00000'),
    '02' : Area('강원영서', '11D10000'),
    '03' : Area('강원영동', '11D20000'),
    '04' : Area('충청북도', '11C10000'),
    '05' : Area('충청남도', '11C20000'),
    '06' : Area('경상북도', '11H10000'),
    '07' : Area('경상남도', '11H20000'),
    '08' : Area('전라북도', '11F10000'),
    '09' : Area('전라남도', '11F20000'),
    '10' : Area('제주도',   '11G00000'),
}

CONF_AREA = 'area'


def area_names() -> dict[str, str]:
    """설정 화면의 지역 선택지(지역 번호: 이름)를 돌려준다."""
    return {number: area.name for number, area in AREAS.items()}


def area_code(area: str | None) -> str | None:
    """지역 번호에 맞는 케이웨더 지역 코드를 돌려준다. 모르는 지역이면 None."""
    if area is None:
        return None
    found = AREAS.get(area)
    return found.code if found else None

# 생활지수를 다시 받는 주기
UPDATE_INTERVAL = timedelta(hours=1)

_ITEMS  = {
    "picnic"     : ["나들이", "mdi:island"],
    "lundary"    : ["빨래",   "mdi:tumble-dryer"],
    "carWash"    : ["세차",   "mdi:car-wash"],
    "fire"       : ["불조심", "mdi:fire"],
    "fitness"    : ["운동",   "mdi:weight-lifter"],
    "pollution"  : ["공해",   "mdi:blur"],
    "spoilage"   : ["부패",   "mdi:virus"],
    "uv"         : ["자외선", "mdi:weather-sunny-alert"],
    "cold"       : ["냉방",   "mdi:air-filter"],
    "heat"       : ["난방",   "mdi:hot-tub"],
    "discomfort" : ["불쾌",   "mdi:emoticon-confused-outline"],
    "influ"      : ["감기",   "mdi:emoticon-sick-outline"],
}

# 센서 속성 이름: API 응답 키의 항목 부분. 'Discription'은 케이웨더 API의 철자다.
_ATTR = {
    "Name": "Name",
    "Factor": "Factor",
    "description": "Discription",
}
