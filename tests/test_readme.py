"""Feature: README 안내

  README의 생활지수 표는 실제 센서 코드와 같아야 한다.
  수동 설치 안내는 통합에 필요한 파일을 빠뜨리지 않아야 한다.
"""
import re
from pathlib import Path
from urllib.parse import unquote

from custom_components.kweather.const import _ITEMS

ROOT = Path(__file__).parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")


def _section(title: str) -> str:
    """'### 제목' 아래부터 다음 제목 전까지."""
    start = README.index(f"### {title}")
    rest = README[start + len(title) + 4 :]
    end = re.search(r"^#{2,3} ", rest, re.MULTILINE)
    return rest[: end.start()] if end else rest


def _table_rows(section: str) -> list[tuple[str, str]]:
    """표의 (코드, 항목) 쌍. 머리 줄과 구분 줄은 뺀다."""
    rows = [line for line in section.splitlines() if line.startswith("|")]
    return [tuple(cell.strip() for cell in row.split("|")[1:3]) for row in rows[2:]]


def test_life_index_table_matches_sensor_codes_and_names() -> None:
    """Scenario: 생활지수 표의 코드와 항목 이름은 센서를 만드는 코드·이름과 짝이 맞다."""
    expected = [(code, names[0]) for code, names in _ITEMS.items()]
    assert _table_rows(_section("생활지수")) == expected


def test_manual_install_copies_whole_component_folder() -> None:
    """Scenario: 수동 설치는 custom_components/kweather 폴더 전체를 복사하라고 안내한다."""
    manual = _section("Manual")
    assert "custom_components/kweather" in manual
    assert "폴더 전체" in manual
    # 파일을 하나씩 나열하면 새 파일이 생길 때 빠지므로 나열하지 않는다
    assert ".py" not in manual


def test_area_list_matches_selectable_areas() -> None:
    """Scenario: 지역 표는 설정 화면에서 고를 수 있는 지역 이름과 순서가 같다."""
    from custom_components.kweather.const import AREAS

    names = [row[1] for row in _table_rows(_section("지역"))]
    assert names == [area.name for area in AREAS.values()]


def test_version_badge_reads_manifest_version() -> None:
    """Scenario: 버전 배지는 manifest.json의 version을 읽어 와 따로 고칠 필요가 없다."""
    badge = re.search(r"^\[version-shield\]: (\S+)$", README, re.MULTILINE)
    assert badge is not None
    url = unquote(badge[1])
    assert "murianwind/kweather/master/custom_components/kweather/manifest.json" in url
    assert "query=$.version" in url


def test_hacs_install_uses_this_repository() -> None:
    """Scenario: HACS 설치 안내는 이 저장소 주소를 넣으라고 안내한다."""
    hacs = _section("HACS")
    assert "https://github.com/murianwind/kweather" in hacs
    assert "miumida/kweather" not in hacs


def test_screenshots_point_to_files_in_this_repository() -> None:
    """Scenario: 그림은 이 저장소 img 폴더의 파일을 가리키고, 그 파일이 실제로 있다."""
    images = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", README)
    assert images
    for path in images:
        assert not path.startswith("http"), path
        assert (ROOT / path).is_file(), path


def test_readme_has_no_version_history_or_support_section() -> None:
    """Scenario: README에는 예전 버전 이력 표와 후원 안내가 없다."""
    assert "Version history" not in README
    assert "Thanks your support" not in README
    assert "buymeacoffee" not in README


def test_references_include_original_repository() -> None:
    """Scenario: 참조 링크에 원래 저장소(miumida/kweather)가 있다."""
    assert "https://github.com/miumida/kweather" in _section_h2("참조 링크")


def test_manifest_points_to_this_repository_and_owner() -> None:
    """Scenario: manifest.json의 문서 링크와 담당자는 이 저장소와 murianwind다."""
    import json

    manifest = json.loads(
        (ROOT / "custom_components/kweather/manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["documentation"] == "https://github.com/murianwind/kweather"
    assert manifest["codeowners"] == ["@murianwind"]


def _section_h2(title: str) -> str:
    """'## 제목' 아래부터 다음 '##' 제목 전까지."""
    start = README.index(f"## {title}")
    rest = README[start + len(title) + 3 :]
    end = re.search(r"^## ", rest, re.MULTILINE)
    return rest[: end.start()] if end else rest


def test_display_name_note_states_ha_version() -> None:
    """Scenario: 기기 이름이 앞에 붙는 화면 이름 안내는 HA 2026.12부터라고 밝힌다."""
    line = next(l for l in _section("생활지수").splitlines() if "K-Weather 생활지수 세차지수" in l)
    assert "2026.12" in line
