"""Tests verifying T-019 updates to docs/specs/game/status.md and flow.md.

Covers CR-001, CR-002, CR-003 / REQ-005, REQ-006, REQ-008.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
STATUS_MD_PATH = REPO_ROOT / "docs" / "specs" / "game" / "status.md"
FLOW_MD_PATH = REPO_ROOT / "docs" / "specs" / "game" / "flow.md"


def _split_body_and_changelog(text: str) -> tuple[str, str]:
    """Split a markdown document into body and trailing changelog section."""
    marker = "## 変更履歴"
    idx = text.find(marker)
    if idx == -1:
        return text, ""
    return text[:idx], text[idx:]


def _extract_section(text: str, start_heading: str, end_heading: str) -> str:
    """Extract text between start_heading and end_heading (exclusive)."""
    start_idx = text.find(start_heading)
    if start_idx == -1:
        return ""
    end_idx = text.find(end_heading, start_idx + len(start_heading))
    if end_idx == -1:
        return text[start_idx:]
    return text[start_idx:end_idx]


def _extract_mermaid_block(text: str) -> str:
    """Extract the first mermaid fenced code block from markdown text."""
    match = re.search(r"```mermaid\s*(.*?)```", text, flags=re.DOTALL)
    return match.group(1) if match else ""


class TestStatusSpecT019(unittest.TestCase):
    """T-019: Verify docs/specs/game/status.md reflects CR-001 and requirements.md v1.6."""

    def setUp(self) -> None:
        self.text = STATUS_MD_PATH.read_text(encoding="utf-8")
        self.body, self.changelog = _split_body_and_changelog(self.text)
        self.protagonist_section = _extract_section(self.body, "## 主人公", "# 敵")

    def test_REQ_005_status_protagonist_spd_is_25(self) -> None:
        """REQ-005 (CR-001): Protagonist SPD is updated from 20 to 25 while HP/ATK/DEF remain consistent."""
        self.assertTrue(self.protagonist_section, "Missing '## 主人公' section in status.md")
        self.assertRegex(self.protagonist_section, r"(?m)^HP:\s*30\s*$")
        self.assertRegex(self.protagonist_section, r"(?m)^ATK:\s*15\s*$")
        self.assertRegex(self.protagonist_section, r"(?m)^DEF:\s*5\s*$")
        self.assertRegex(self.protagonist_section, r"(?m)^SPD:\s*25\s*$")
        self.assertNotRegex(self.protagonist_section, r"(?m)^SPD:\s*20\s*$")

    def test_REQ_005_status_skill_accuracy_values(self) -> None:
        """REQ-005 (CR-001): 一刀両断 ACC is 1.0, 正拳突き ACC is 0.75, and マジックショット ACC remains 1.1."""
        itto_section = _extract_section(self.protagonist_section, "**一刀両断**", "**正拳突き**")
        seiken_section = _extract_section(self.protagonist_section, "**正拳突き**", "**マジックショット**")
        magic_section = _extract_section(self.protagonist_section, "**マジックショット**", "**ラブアンドピース**")

        self.assertRegex(itto_section, r"命中率ACC:\s*1\.0(?:\s|$)")
        self.assertNotRegex(itto_section, r"命中率ACC:\s*1\.1(?:\s|$)")

        self.assertRegex(seiken_section, r"命中率ACC:\s*0\.75(?:\s|$)")
        self.assertNotRegex(seiken_section, r"命中率ACC:\s*0\.8(?:\s|$)")

        self.assertRegex(magic_section, r"命中率ACC:\s*1\.1(?:\s|$)")

    def test_REQ_005_status_version_and_changelog_present(self) -> None:
        """REQ-005: status.md includes version header referencing requirements.md v1.6 and trailing changelog."""
        header = "\n".join(self.text.splitlines()[:10])
        self.assertRegex(header, r"バージョン:\s*v\d+\.\d+")
        self.assertIn("requirements.md v1.6", header)
        self.assertIn("## 変更履歴", self.changelog)


class TestFlowSpecT019(unittest.TestCase):
    """T-019: Verify docs/specs/game/flow.md reflects CR-001, CR-002, CR-003 and requirements.md v1.6."""

    def setUp(self) -> None:
        self.text = FLOW_MD_PATH.read_text(encoding="utf-8")
        self.body, self.changelog = _split_body_and_changelog(self.text)
        self.mermaid = _extract_mermaid_block(self.body)
        self.phase1 = _extract_section(self.body, "### フェーズ1: 主人公のターン", "### フェーズ2: 敵のターン")
        self.phase2 = _extract_section(self.body, "### フェーズ2: 敵のターン", "### フェーズ3: ラウンド終了時処理")
        self.wave_section = _extract_section(self.body, "## 3. ウェーブ遷移・勝敗判定", "## 変更履歴")

    def test_REQ_005_REQ_006_flow_pose_hold_duration_is_2_5_seconds(self) -> None:
        """REQ-005, REQ-006 (CR-003): Pose hold duration is 2.5 seconds in flowchart and both turn phases."""
        self.assertIn("2.5秒", self.mermaid)
        self.assertIn("2.5秒", self.phase1)
        self.assertIn("2.5秒", self.phase2)
        self.assertNotIn("3秒", self.body)

    def test_REQ_006_flow_fast_sign_bonus_specified(self) -> None:
        """REQ-006 (CR-001): Fast Sign Bonus (HP+1 cap 30, MP+2 cap 100, excluded on 0s match) is specified."""
        self.assertIn("Fast Sign Bonus", self.mermaid)
        self.assertIn("Fast Sign Bonus", self.phase2)
        self.assertRegex(self.phase2, r"HP.*?\+1")
        self.assertRegex(self.phase2, r"MP.*?\+2")
        self.assertRegex(self.phase2, r"0秒.*?対象外")
        self.assertNotIn("仮置き・要較正", self.body)

    def test_REQ_005_REQ_008_flow_player_action_2_0s_wait(self) -> None:
        """REQ-005, REQ-008 (CR-002): 2.0-second wait after player action message before next transition."""
        self.assertIn("2.0秒", self.mermaid)
        self.assertIn("2.0秒", self.phase1)
        self.assertRegex(self.phase1, r"待機中.*ポーズ入力")

    def test_REQ_006_flow_enemy_attack_1_5s_wait_and_demon_king_triple_hit(self) -> None:
        """REQ-006 (CR-002): 1.5-second wait after enemy attack announce; Demon King 3-hit waits only before 1st hit."""
        self.assertIn("1.5秒", self.mermaid)
        self.assertIn("1.5秒", self.phase2)
        self.assertIn("大魔王", self.phase2)
        self.assertIn("終末世界、独り。", self.phase2)
        self.assertRegex(self.phase2, r"1撃目.*のみ")

    def test_REQ_006_flow_enemy_non_attack_1_0s_wait(self) -> None:
        """REQ-006 (CR-002): 1.0-second wait after non-attack skill announce before applying SE and effect."""
        self.assertIn("1.0秒", self.mermaid)
        self.assertIn("1.0秒", self.phase2)
        self.assertRegex(self.phase2, r"1\.0秒.*(?:効果音|SE)")

    def test_REQ_008_flow_wave_transition_mp_plus_10_without_enemy_turn(self) -> None:
        """REQ-008 (CR-001): Wave transition without enemy turn still restores MP +10 (cap 100)."""
        self.assertRegex(self.wave_section, r"敵ターンを経ずに.*MP.*?\+?10")
        self.assertIn("100", self.wave_section)

    def test_REQ_005_REQ_006_REQ_008_flow_version_and_changelog_present(self) -> None:
        """REQ-005, REQ-006, REQ-008: flow.md includes version header referencing requirements.md v1.6 and changelog."""
        header = "\n".join(self.text.splitlines()[:10])
        self.assertRegex(header, r"バージョン:\s*v\d+\.\d+")
        self.assertIn("requirements.md v1.6", header)
        self.assertIn("## 変更履歴", self.changelog)


if __name__ == "__main__":
    unittest.main()
