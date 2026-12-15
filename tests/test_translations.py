"""Feature: 설정 화면 문구 파일

  strings.json과 translations/*.json은 HA가 읽을 수 있는 JSON이어야 한다.
  설정 흐름이 중단할 때 쓰는 이유(reason)마다 문구가 있어야 한다.
  번역 파일은 strings.json과 같은 키를 가져야 한다.
"""
import json
import re
from pathlib import Path

import pytest

COMPONENT_DIR = Path(__file__).parent.parent / "custom_components" / "kweather"
STRINGS = COMPONENT_DIR / "strings.json"
TRANSLATIONS = sorted((COMPONENT_DIR / "translations").glob("*.json"))
TEXT_FILES = [STRINGS, *TRANSLATIONS]


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _key_paths(node: dict, prefix: str = "") -> set[str]:
    paths = set()
    for key, value in node.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict):
            paths |= _key_paths(value, f"{path}.")
        else:
            paths.add(path)
    return paths


def _abort_reasons_in_flow() -> set[str]:
    source = (COMPONENT_DIR / "config_flow.py").read_text(encoding="utf-8")
    return set(re.findall(r'async_abort\(\s*reason\s*=\s*"([^"]+)"', source))


@pytest.mark.parametrize("path", TEXT_FILES, ids=lambda p: p.name)
def test_text_file_is_valid_json(path: Path) -> None:
    """Scenario: 문구 파일은 JSON으로 읽힌다."""
    assert isinstance(_load(path), dict)


@pytest.mark.parametrize("path", TEXT_FILES, ids=lambda p: p.name)
def test_every_abort_reason_has_text(path: Path) -> None:
    """Scenario: 설정 흐름이 중단하는 이유마다 문구가 있다."""
    reasons = _abort_reasons_in_flow()
    assert reasons, "config_flow.py에서 중단 이유를 찾지 못했습니다"
    assert reasons <= set(_load(path)["config"]["abort"])


@pytest.mark.parametrize("path", TRANSLATIONS, ids=lambda p: p.name)
def test_translation_has_same_keys_as_strings(path: Path) -> None:
    """Scenario: 번역 파일은 strings.json과 같은 키를 가진다."""
    assert _key_paths(_load(path)) == _key_paths(_load(STRINGS))
