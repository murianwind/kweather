"""Dependabot 설정 테스트.

Feature: 고정해 둔 GitHub 액션 버전을 Dependabot이 알려 준다
  Scenario: 설정 파일이 github-actions만 주 1회 확인한다
    Given 저장소의 .github/dependabot.yml
    When 설정을 읽으면
    Then version 2 형식이고
    And github-actions를 저장소 루트에서 매주 확인하며
    And pip은 확인하지 않는다 (Pillow 고정 버전과 따로 올라가 실패하는 PR을 막기 위해)
"""

from pathlib import Path

import yaml

CONFIG = Path(__file__).resolve().parent.parent / ".github" / "dependabot.yml"


def _updates() -> list[dict]:
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    assert config["version"] == 2
    return config["updates"]


def test_github_actions_checked_weekly_from_root():
    actions = [u for u in _updates() if u["package-ecosystem"] == "github-actions"]
    assert len(actions) == 1, "github-actions 설정이 정확히 하나 있어야 합니다"
    assert actions[0]["directory"] == "/"
    assert actions[0]["schedule"]["interval"] == "weekly"


def test_only_github_actions_is_watched():
    ecosystems = {u["package-ecosystem"] for u in _updates()}
    assert ecosystems == {"github-actions"}
