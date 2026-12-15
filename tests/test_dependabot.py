"""Dependabot 설정 테스트.

Feature: 고정해 둔 GitHub 액션 버전을 Dependabot이 알려 준다
  Scenario: 설정 파일이 github-actions만 주 1회 확인한다
    Given 저장소의 .github/dependabot.yml
    When 설정을 읽으면
    Then version 2 형식이고
    And github-actions를 저장소 루트에서 매주 확인하며
    And pip은 확인하지 않는다 (Pillow 고정 버전과 따로 올라가 실패하는 PR을 막기 위해)

  Scenario: 워크플로의 액션이 모두 커밋 해시로 고정돼 있다
    Given .github/workflows 아래의 워크플로 파일
    When 각 uses: 줄을 보면
    Then 모두 40자리 커밋 해시와 버전 주석으로 고정돼 있다
"""

import re
from pathlib import Path

import yaml

GITHUB_DIR = Path(__file__).resolve().parent.parent / ".github"
CONFIG = GITHUB_DIR / "dependabot.yml"
PINNED_USES = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40} # v\S+$")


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


def _unpinned_uses(workflow_text: str) -> list[str]:
    """해시와 버전 주석으로 고정하지 않은 uses: 값을 돌려준다."""
    found = []
    for line in workflow_text.splitlines():
        match = re.match(r"^\s*(?:-\s+)?uses:\s*(.+?)\s*$", line)
        if not match or match.group(1).startswith("./"):
            continue  # 저장소 안의 로컬 액션은 고정 대상이 아니다
        if not PINNED_USES.match(match.group(1)):
            found.append(match.group(1))
    return found


def test_unpinned_uses_is_detected():
    sample = (
        "      - uses: actions/checkout@v4\n"
        "      - uses: actions/setup-python@" + "a" * 40 + "\n"
        "      - uses: actions/cache@" + "b" * 40 + " # v4.2.0\n"
        "      - uses: ./.github/actions/local\n"
        "      - uses: github/codeql-action/init@" + "c" * 40 + " # v3.28.0\n"
    )
    assert _unpinned_uses(sample) == [
        "actions/checkout@v4",
        "actions/setup-python@" + "a" * 40,
    ]


def test_workflow_actions_are_pinned_to_commit_hash():
    workflows = sorted((GITHUB_DIR / "workflows").glob("*.y*ml"))
    assert workflows, "워크플로 파일이 하나 이상 있어야 합니다"
    for workflow in workflows:
        assert _unpinned_uses(workflow.read_text(encoding="utf-8")) == [], workflow.name
