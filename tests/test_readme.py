"""Feature: README 안내

  README의 생활지수 표는 실제 센서 코드와 같아야 한다.
  수동 설치 안내는 통합에 필요한 파일을 빠뜨리지 않아야 한다.
"""
import re
from pathlib import Path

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
