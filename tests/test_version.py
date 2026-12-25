"""Feature: 버전 표기

  기기 화면에 보이는 버전은 manifest.json의 버전과 같다.
"""
import json
from pathlib import Path

from custom_components.kweather.const import SW_VERSION

MANIFEST = Path(__file__).parent.parent / "custom_components/kweather/manifest.json"


def test_device_version_matches_manifest_version() -> None:
    """Scenario: manifest.json의 version과 기기 정보의 SW_VERSION이 같다."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert SW_VERSION == manifest["version"]
