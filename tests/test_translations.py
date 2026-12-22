"""Feature: 설정 화면 문구 파일

  strings.json과 translations/*.json은 HA가 읽을 수 있는 JSON이어야 한다.
  설정 흐름이 중단할 때 쓰는 이유(reason)마다 문구가 있어야 한다.
  번역 파일은 strings.json과 같은 키를 가져야 하고, 문구는 비어 있으면 안 된다.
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


# HA가 내부에서 정해진 이유로 중단하는 도우미와 그 이유
HELPER_ABORT_REASONS = {
    "_abort_if_unique_id_configured(": "already_configured",
    "_async_abort_entries_match(": "already_configured",
}


def _abort_reasons_in(source: str) -> set[str]:
    reasons = set(re.findall(r'async_abort\(\s*reason\s*=\s*"([^"]+)"', source))
    reasons |= {reason for call, reason in HELPER_ABORT_REASONS.items() if call in source}
    return reasons


def _values(node: dict) -> list:
    values = []
    for value in node.values():
        values.extend(_values(value) if isinstance(value, dict) else [value])
    return values


ABORT_REASONS = _abort_reasons_in((COMPONENT_DIR / "config_flow.py").read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", TEXT_FILES, ids=lambda p: p.name)
def test_text_file_is_valid_json(path: Path) -> None:
    """Scenario: 문구 파일은 JSON으로 읽힌다."""
    assert isinstance(_load(path), dict)


@pytest.mark.parametrize("path", TEXT_FILES, ids=lambda p: p.name)
def test_every_abort_reason_has_text(path: Path) -> None:
    """Scenario: 설정 흐름이 중단하는 이유마다 문구가 있다."""
    assert ABORT_REASONS, "config_flow.py에서 중단 이유를 찾지 못했습니다"
    assert ABORT_REASONS <= set(_load(path)["config"]["abort"])


@pytest.mark.parametrize("path", TRANSLATIONS, ids=lambda p: p.name)
def test_translation_has_same_keys_as_strings(path: Path) -> None:
    """Scenario: 번역 파일은 strings.json과 같은 키를 가진다."""
    assert _key_paths(_load(path)) == _key_paths(_load(STRINGS))


@pytest.mark.parametrize("path", TEXT_FILES, ids=lambda p: p.name)
def test_no_text_is_empty(path: Path) -> None:
    """Scenario: 화면에 보일 문구는 비어 있지 않다."""
    assert all(isinstance(v, str) and v.strip() for v in _values(_load(path)))


def test_helper_abort_is_detected() -> None:
    """Scenario: HA 도우미로 중단하는 흐름도 그 이유를 문구 검사 대상에 넣는다."""
    source = 'self._abort_if_unique_id_configured()\nreturn self.async_abort(reason="x")'
    assert _abort_reasons_in(source) == {"already_configured", "x"}


@pytest.mark.parametrize("language", ["ko", "en"])
def test_translation_exists_for_language(language: str) -> None:
    """Scenario: 한국어와 영어 화면에서 쓸 번역 파일이 있다.

    커스텀 통합은 strings.json이 아니라 translations 폴더의 파일만 읽는다.
    """
    assert (COMPONENT_DIR / "translations" / f"{language}.json").is_file()


@pytest.mark.parametrize("path", TRANSLATIONS, ids=lambda p: p.name)
def test_translation_has_no_reference_keys(path: Path) -> None:
    """Scenario: 번역 파일에는 [%key:...] 참조 대신 실제 문구가 있다.

    커스텀 통합의 번역 파일에서는 참조가 풀리지 않아 그대로 화면에 보인다.
    """
    assert not [v for v in _values(_load(path)) if "[%key:" in v]
