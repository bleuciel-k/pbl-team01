"""Tests for BattleDataLoader and patterns.json in app.battle_engine (DES-005 / T-007).

Covers REQ-001, REQ-002, NFR-003.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from app.battle_engine import BattleDataLoader
from app.models import AssetLoadError, Difficulty, PoseId

REPO_ROOT = Path(__file__).resolve().parent.parent
REPO_DATA_DIR = REPO_ROOT / "data"

EXPECTED_SE_FILES: tuple[str, ...] = (
    "attack.wav",
    "skill.wav",
    "heal.wav",
    "buff.wav",
    "dodge_success.wav",
    "damage.wav",
    "victory.wav",
    "defeat.wav",
    "select.wav",
)

EXPECTED_PATTERNS: dict[Difficulty, list[list[list[str]]]] = {
    Difficulty.EASY: [
        [
            ["slime_01", "slime_01"],
            ["mummy_03"],
            ["slime_01", "mummy_03", "slime_01"],
        ],
        [
            ["ghost_02"],
            ["slime_01", "slime_01", "slime_01"],
            ["ghost_02", "ghost_02", "ghost_02"],
        ],
        [
            ["ghost_02"],
            ["slime_01", "ghost_02", "slime_01"],
            ["zombie_04"],
        ],
    ],
    Difficulty.NORMAL: [
        [
            ["mummy_03", "mummy_03", "mummy_03"],
            ["ghost_knight_05", "ghost_knight_05"],
            ["skeleton_10", "ghost_knight_05", "skeleton_10"],
        ],
        [
            ["zombie_04", "zombie_04"],
            ["mummy_03", "madman_06", "madman_06", "madman_06", "mummy_03"],
            ["golem_07", "skeleton_10", "golem_07"],
        ],
        [
            ["slime_01", "ghost_02", "mummy_03", "ghost_02", "slime_01"],
            ["siren_11", "yukionna_08", "siren_11"],
            ["ghost_knight_05", "yukionna_08", "siren_11"],
        ],
        [
            ["mummy_03", "zombie_04", "ghost_02"],
            ["siren_11", "madman_06", "siren_11", "madman_06", "siren_11"],
            ["dracula_13"],
        ],
    ],
    Difficulty.HARD: [
        [
            ["siren_11", "medusa_14", "reaper_12", "yukionna_08", "siren_11"],
            ["zombie_04", "skeleton_10", "dread_angel_15", "ghost_knight_05", "slime_01"],
            ["demon_king_17"],
        ],
        [
            ["madman_06", "ghost_knight_05", "dracula_13", "ghost_knight_05", "skeleton_10"],
            ["mummy_03", "siren_11", "dread_angel_15", "siren_11", "ghost_02"],
            ["demon_king_17"],
        ],
        [
            ["siren_11", "medusa_14", "dracula_13", "yukionna_08", "siren_11"],
            ["ghost_02", "golem_07", "dread_angel_15", "golem_07", "slime_01"],
            ["demon_king_17"],
        ],
        [
            ["medusa_14", "madman_06", "dracula_13", "skeleton_10", "reaper_12"],
            ["zombie_04", "skeleton_10", "salvation_demon_16", "goblin_09", "mummy_03"],
            ["demon_king_17"],
        ],
        [
            ["madman_06", "madman_06", "madman_06", "madman_06", "madman_06"],
            ["mummy_03", "yukionna_08", "salvation_demon_16", "yukionna_08", "ghost_02"],
            ["demon_king_17"],
        ],
        [
            ["ghost_knight_05", "golem_07", "dracula_13", "golem_07", "ghost_knight_05"],
            ["mummy_03", "reaper_12", "salvation_demon_16", "medusa_14", "ghost_02"],
            ["demon_king_17"],
        ],
        [
            ["medusa_14", "goblin_09", "dracula_13", "yukionna_08", "reaper_12"],
            ["siren_11", "dread_angel_15", "salvation_demon_16", "skeleton_10"],
            ["demon_king_17"],
        ],
    ],
}


def _create_complete_data_dir(root: Path) -> Path:
    """Create a complete temporary data/ directory with all required assets."""
    enemy_assets_dir = root / "enemy" / "assets"
    enemy_image_dir = enemy_assets_dir / "image"
    hand_sign_dir = root / "hand_sign"
    se_dir = root / "se"

    enemy_image_dir.mkdir(parents=True, exist_ok=True)
    hand_sign_dir.mkdir(parents=True, exist_ok=True)
    se_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(
        REPO_DATA_DIR / "enemy" / "assets" / "monsters.json",
        enemy_assets_dir / "monsters.json",
    )
    shutil.copy2(
        REPO_DATA_DIR / "enemy" / "assets" / "patterns.json",
        enemy_assets_dir / "patterns.json",
    )

    monsters_raw = json.loads(
        (enemy_assets_dir / "monsters.json").read_text(encoding="utf-8")
    )
    for monster in monsters_raw:
        img_path = enemy_assets_dir / monster["image"]
        img_path.parent.mkdir(parents=True, exist_ok=True)
        img_path.write_bytes(b"PNG_DUMMY")

    for pose in PoseId:
        (hand_sign_dir / f"hand_{pose.value}.jpg").write_bytes(b"JPG_DUMMY")

    for se_name in EXPECTED_SE_FILES:
        (se_dir / se_name).write_bytes(b"RIFF_DUMMY")

    pose_templates_payload = {
        "version": "1.0",
        "similarity_threshold": 0.85,
        "top_k": 3,
        "templates": {pose.value: [[0.0] * 63] for pose in PoseId},
    }
    (root / "pose_templates.json").write_text(
        json.dumps(pose_templates_payload), encoding="utf-8"
    )
    return root


class TestBattleDataLoader(unittest.TestCase):
    """Unit tests for BattleDataLoader and patterns.json (DES-005)."""

    def test_REQ_002_patterns_json_matches_pattern_md(self) -> None:
        """REQ-002: data/enemy/assets/patterns.json conforms to design.md and pattern.md."""
        patterns_path = REPO_DATA_DIR / "enemy" / "assets" / "patterns.json"
        self.assertTrue(patterns_path.is_file(), f"Missing {patterns_path}")

        raw = json.loads(patterns_path.read_text(encoding="utf-8"))
        self.assertEqual(set(raw.keys()), {"easy", "normal", "hard"})

        for diff in Difficulty:
            entries = raw[diff.value]
            self.assertEqual(len(entries), len(EXPECTED_PATTERNS[diff]))
            for idx, entry in enumerate(entries, start=1):
                self.assertEqual(entry["pattern_id"], f"{diff.value}_{idx}")
                self.assertEqual(entry["waves"], EXPECTED_PATTERNS[diff][idx - 1])

    def test_REQ_001_REQ_002_load_monsters_from_repo_data(self) -> None:
        """REQ-001, REQ-002: load_monsters() loads all 17 monsters keyed by monster_id."""
        loader = BattleDataLoader(REPO_DATA_DIR)
        monsters = loader.load_monsters()

        self.assertEqual(len(monsters), 17)
        self.assertIn("slime_01", monsters)
        self.assertIn("demon_king_17", monsters)
        self.assertEqual(monsters["slime_01"]["name"], "スライム")
        self.assertEqual(monsters["demon_king_17"]["name"], "大魔王")
        self.assertEqual(monsters["demon_king_17"]["hp"], 100)

    def test_REQ_002_load_patterns_from_repo_data(self) -> None:
        """REQ-002: load_patterns() returns 3-wave monster_id lists for every Difficulty."""
        loader = BattleDataLoader(REPO_DATA_DIR)
        patterns = loader.load_patterns()

        self.assertEqual(set(patterns.keys()), set(Difficulty))
        self.assertEqual(patterns, EXPECTED_PATTERNS)

    def test_REQ_001_NFR_003_validate_required_assets_success(self) -> None:
        """REQ-001, NFR-003: validate_required_assets() verifies all required asset paths."""
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _create_complete_data_dir(Path(tmp))
            loader = BattleDataLoader(data_dir)
            validated = loader.validate_required_assets()

            self.assertIsInstance(validated, list)
            self.assertTrue(all(isinstance(p, Path) for p in validated))

            expected_paths = {
                data_dir / "enemy" / "assets" / "monsters.json",
                data_dir / "enemy" / "assets" / "patterns.json",
                data_dir / "pose_templates.json",
                *(
                    data_dir / "hand_sign" / f"hand_{pose.value}.jpg"
                    for pose in PoseId
                ),
                *(data_dir / "se" / se_name for se_name in EXPECTED_SE_FILES),
            }
            monsters = loader.load_monsters()
            for monster in monsters.values():
                expected_paths.add(data_dir / "enemy" / "assets" / monster["image"])

            self.assertEqual(len(expected_paths), 39)
            self.assertEqual(set(validated), expected_paths)

    def test_REQ_001_NFR_003_missing_enemy_image_raises_asset_load_error(self) -> None:
        """REQ-001, NFR-003: Missing any of the 17 enemy images raises AssetLoadError with path."""
        for image_name in ("slime.png", "demon_king.png"):
            with self.subTest(image=image_name):
                with tempfile.TemporaryDirectory() as tmp:
                    data_dir = _create_complete_data_dir(Path(tmp))
                    missing = data_dir / "enemy" / "assets" / "image" / image_name
                    missing.unlink()

                    loader = BattleDataLoader(data_dir)
                    with self.assertRaises(AssetLoadError) as ctx:
                        loader.validate_required_assets()
                    self.assertIn(str(missing), str(ctx.exception))

    def test_REQ_001_NFR_003_missing_hand_sign_image_raises_asset_load_error(self) -> None:
        """REQ-001, NFR-003: Missing any of the 10 hand sign images raises AssetLoadError with path."""
        for pose in (PoseId.PEACE, PoseId.POINT):
            with self.subTest(pose=pose.value):
                with tempfile.TemporaryDirectory() as tmp:
                    data_dir = _create_complete_data_dir(Path(tmp))
                    missing = data_dir / "hand_sign" / f"hand_{pose.value}.jpg"
                    missing.unlink()

                    loader = BattleDataLoader(data_dir)
                    with self.assertRaises(AssetLoadError) as ctx:
                        loader.validate_required_assets()
                    self.assertIn(str(missing), str(ctx.exception))

    def test_REQ_001_NFR_003_missing_se_wav_raises_asset_load_error(self) -> None:
        """REQ-001, NFR-003: Missing any required SE .wav raises AssetLoadError with path."""
        for se_name in ("attack.wav", "victory.wav"):
            with self.subTest(se=se_name):
                with tempfile.TemporaryDirectory() as tmp:
                    data_dir = _create_complete_data_dir(Path(tmp))
                    missing = data_dir / "se" / se_name
                    missing.unlink()

                    loader = BattleDataLoader(data_dir)
                    with self.assertRaises(AssetLoadError) as ctx:
                        loader.validate_required_assets()
                    self.assertIn(str(missing), str(ctx.exception))

    def test_REQ_001_missing_json_files_raise_asset_load_error(self) -> None:
        """REQ-001: Missing monsters.json, patterns.json, or pose_templates.json raises AssetLoadError with path."""
        targets = (
            Path("enemy") / "assets" / "monsters.json",
            Path("enemy") / "assets" / "patterns.json",
            Path("pose_templates.json"),
        )
        for rel_path in targets:
            with self.subTest(file=str(rel_path)):
                with tempfile.TemporaryDirectory() as tmp:
                    data_dir = _create_complete_data_dir(Path(tmp))
                    missing = data_dir / rel_path
                    missing.unlink()

                    loader = BattleDataLoader(data_dir)
                    with self.assertRaises(AssetLoadError) as ctx:
                        loader.validate_required_assets()
                    self.assertIn(str(missing), str(ctx.exception))

    def test_REQ_001_REQ_002_corrupted_json_raises_asset_load_error(self) -> None:
        """REQ-001, REQ-002: Corrupted JSON in required files raises AssetLoadError with path."""
        targets = (
            Path("enemy") / "assets" / "monsters.json",
            Path("enemy") / "assets" / "patterns.json",
            Path("pose_templates.json"),
        )
        for rel_path in targets:
            with self.subTest(file=str(rel_path)):
                with tempfile.TemporaryDirectory() as tmp:
                    data_dir = _create_complete_data_dir(Path(tmp))
                    broken = data_dir / rel_path
                    broken.write_text("{invalid json", encoding="utf-8")

                    loader = BattleDataLoader(data_dir)
                    with self.assertRaises(AssetLoadError) as ctx:
                        loader.validate_required_assets()
                    self.assertIn(str(broken), str(ctx.exception))

    def test_REQ_001_REQ_002_undefined_monster_id_raises_asset_load_error(self) -> None:
        """REQ-001, REQ-002: Undefined monster_id in patterns.json raises AssetLoadError with path."""
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _create_complete_data_dir(Path(tmp))
            patterns_path = data_dir / "enemy" / "assets" / "patterns.json"
            raw = json.loads(patterns_path.read_text(encoding="utf-8"))
            raw["easy"][0]["waves"][0][0] = "unknown_monster_99"
            patterns_path.write_text(json.dumps(raw), encoding="utf-8")

            loader = BattleDataLoader(data_dir)
            with self.assertRaises(AssetLoadError) as ctx_patterns:
                loader.load_patterns()
            self.assertIn(str(patterns_path), str(ctx_patterns.exception))
            self.assertIn("unknown_monster_99", str(ctx_patterns.exception))

            with self.assertRaises(AssetLoadError) as ctx_validate:
                loader.validate_required_assets()
            self.assertIn(str(patterns_path), str(ctx_validate.exception))
            self.assertIn("unknown_monster_99", str(ctx_validate.exception))

    def test_REQ_001_REQ_002_invalid_schema_raises_asset_load_error(self) -> None:
        """REQ-001, REQ-002: Invalid schema in monsters.json or patterns.json raises AssetLoadError."""
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _create_complete_data_dir(Path(tmp))
            patterns_path = data_dir / "enemy" / "assets" / "patterns.json"
            raw = json.loads(patterns_path.read_text(encoding="utf-8"))
            del raw["hard"]
            patterns_path.write_text(json.dumps(raw), encoding="utf-8")

            loader = BattleDataLoader(data_dir)
            with self.assertRaises(AssetLoadError) as ctx:
                loader.load_patterns()
            self.assertIn(str(patterns_path), str(ctx.exception))

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _create_complete_data_dir(Path(tmp))
            patterns_path = data_dir / "enemy" / "assets" / "patterns.json"
            raw = json.loads(patterns_path.read_text(encoding="utf-8"))
            raw["normal"][0]["waves"] = [["slime_01"], ["slime_01"]]
            patterns_path.write_text(json.dumps(raw), encoding="utf-8")

            loader = BattleDataLoader(data_dir)
            with self.assertRaises(AssetLoadError) as ctx:
                loader.load_patterns()
            self.assertIn(str(patterns_path), str(ctx.exception))

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _create_complete_data_dir(Path(tmp))
            monsters_path = data_dir / "enemy" / "assets" / "monsters.json"
            monsters_raw = json.loads(monsters_path.read_text(encoding="utf-8"))
            monsters_raw[1]["id"] = monsters_raw[0]["id"]
            monsters_path.write_text(json.dumps(monsters_raw), encoding="utf-8")

            loader = BattleDataLoader(data_dir)
            with self.assertRaises(AssetLoadError) as ctx:
                loader.load_monsters()
            self.assertIn(str(monsters_path), str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
