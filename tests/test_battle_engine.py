"""Tests for BattleDataLoader and BattleEngine in app.battle_engine (DES-005 / T-007, DES-006 / T-008, DES-007 / T-009, DES-008 / T-010).

Covers REQ-001, REQ-002, REQ-004, REQ-005, REQ-006, REQ-008, REQ-009, NFR-003.
"""

from __future__ import annotations

import json
import math
import random
import shutil
import tempfile
import unittest
from pathlib import Path

from app.battle_engine import BattleDataLoader, BattleEngine
from app.models import (
    ALL_DODGE_POSES,
    AssetLoadError,
    BattleActionResult,
    Difficulty,
    DodgePrompt,
    GamePhase,
    PoseId,
    StatusEffect,
    StatusType,
)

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

EXPECTED_BGM_FILES: tuple[str, ...] = (
    "BGM_Title.mp3",
    "BGM_Battle_Easy.mp3",
    "BGM_Battle_Normal.mp3",
    "BGM_Battle_Hard.mp3",
    "BGM_Boss_Easy.mp3",
    "BGM_Boss_Normal.mp3",
    "BGM_Boss_Hard.mp3",
)

EXPECTED_PATTERNS: dict[Difficulty, list[list[list[str]]]] = {
    Difficulty.EASY: [
        [
            ["slime_01", "slime_01"],
            ["mummy_03"],
            ["ghost_knight_05"],
        ],
        [
            ["ghost_02"],
            ["slime_01", "slime_01", "slime_01"],
            ["golem_07"],
        ],
        [
            ["ghost_02"],
            ["slime_01", "ghost_02", "slime_01"],
            ["madman_06"],
        ],
    ],
    Difficulty.NORMAL: [
        [
            ["mummy_03", "mummy_03", "mummy_03"],
            ["ghost_knight_05", "ghost_knight_05"],
            ["reaper_12"],
        ],
        [
            ["zombie_04", "zombie_04"],
            ["mummy_03", "madman_06", "madman_06", "madman_06", "mummy_03"],
            ["medusa_14"],
        ],
        [
            ["slime_01", "ghost_02", "mummy_03", "ghost_02", "slime_01"],
            ["siren_11", "yukionna_08", "siren_11"],
            ["dread_angel_15"],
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
    bgm_dir = root / "bgm"

    enemy_image_dir.mkdir(parents=True, exist_ok=True)
    hand_sign_dir.mkdir(parents=True, exist_ok=True)
    se_dir.mkdir(parents=True, exist_ok=True)
    bgm_dir.mkdir(parents=True, exist_ok=True)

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

    for bgm_name in EXPECTED_BGM_FILES:
        (bgm_dir / bgm_name).write_bytes(b"\xff\xfb\xb0\x00" + b"\x00" * 16)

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

    def test_REQ_002_final_wave_spawns_boss_monster_for_all_difficulties(self) -> None:
        """REQ-002: Wave 3 of every pattern spawns a single difficulty-appropriate boss monster."""
        boss_pool = {
            Difficulty.EASY: {"ghost_knight_05", "golem_07", "madman_06"},
            Difficulty.NORMAL: {"reaper_12", "medusa_14", "dread_angel_15", "dracula_13"},
            Difficulty.HARD: {"demon_king_17"},
        }
        patterns = BattleDataLoader(REPO_DATA_DIR).load_patterns()
        for diff, pattern_list in patterns.items():
            for waves in pattern_list:
                self.assertEqual(len(waves[-1]), 1, f"{diff.value} final wave must have 1 boss")
                self.assertIn(waves[-1][0], boss_pool[diff])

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
                *(data_dir / "bgm" / bgm_name for bgm_name in EXPECTED_BGM_FILES),
            }
            monsters = loader.load_monsters()
            for monster in monsters.values():
                expected_paths.add(data_dir / "enemy" / "assets" / monster["image"])

            self.assertEqual(len(expected_paths), 46)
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

    def test_REQ_001_REQ_002_NFR_003_missing_bgm_mp3_raises_asset_load_error(self) -> None:
        """REQ-001, REQ-002, NFR-003: Missing any of the 7 required BGM .mp3 files raises AssetLoadError with path."""
        for bgm_name in EXPECTED_BGM_FILES:
            with self.subTest(bgm=bgm_name):
                with tempfile.TemporaryDirectory() as tmp:
                    data_dir = _create_complete_data_dir(Path(tmp))
                    missing = data_dir / "bgm" / bgm_name
                    missing.unlink()

                    loader = BattleDataLoader(data_dir)
                    with self.assertRaises(AssetLoadError) as ctx:
                        loader.validate_required_assets()
                    self.assertIn(str(missing), str(ctx.exception))

    def test_REQ_001_REQ_002_NFR_003_validate_required_assets_on_repo_data(self) -> None:
        """REQ-001, REQ-002, NFR-003: Repository data/ directory passes validate_required_assets() with all 46 files."""
        loader = BattleDataLoader(REPO_DATA_DIR)
        validated = loader.validate_required_assets()
        self.assertEqual(len(validated), 46)
        for bgm_name in EXPECTED_BGM_FILES:
            self.assertIn(REPO_DATA_DIR / "bgm" / bgm_name, validated)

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


class TestBattleEngineInitAndTarget(unittest.TestCase):
    """Unit tests for BattleEngine initialization, difficulty, and target control (DES-006 / T-008)."""

    @classmethod
    def setUpClass(cls) -> None:
        loader = BattleDataLoader(REPO_DATA_DIR)
        cls.monsters = loader.load_monsters()
        cls.patterns = loader.load_patterns()

    def _make_three_enemy_engine(self) -> BattleEngine:
        custom_patterns = {
            Difficulty.EASY: [[["slime_01", "mummy_03", "ghost_02"], ["slime_01"], ["slime_01"]]],
            Difficulty.NORMAL: [[["slime_01", "mummy_03", "ghost_02"], ["slime_01"], ["slime_01"]]],
            Difficulty.HARD: [[["slime_01", "mummy_03", "ghost_02"], ["slime_01"], ["slime_01"]]],
        }
        return BattleEngine(self.monsters, custom_patterns, rng=random.Random(0))

    def test_REQ_002_REQ_004_start_battle_default_normal_initializes_player_and_wave1(
        self,
    ) -> None:
        """REQ-002, REQ-004: Default start_battle() applies NORMAL, HP=30/MP=10, and Wave 1."""
        seed = 42
        expected_pattern = random.Random(seed).choice(self.patterns[Difficulty.NORMAL])
        expected_wave1 = expected_pattern[0]

        engine = BattleEngine(self.monsters, self.patterns, rng=random.Random(seed))
        snapshot = engine.start_battle()

        self.assertEqual(snapshot.difficulty, Difficulty.NORMAL)
        self.assertEqual(snapshot.wave_index, 1)
        self.assertEqual(snapshot.total_waves, 3)
        self.assertEqual(snapshot.phase, GamePhase.PLAYER_TURN)
        self.assertIsNone(snapshot.dodge_prompt)
        self.assertEqual(snapshot.selected_target_index, 0)

        # Player initial state: HP=30, MP=10 (0 + 10 turn-1 start), no statuses, not charged
        player = snapshot.player
        self.assertEqual(player.hp, 30)
        self.assertEqual(player.max_hp, 30)
        self.assertEqual(player.mp, 10)
        self.assertEqual(player.max_mp, 100)
        self.assertEqual(player.atk, 15)
        self.assertEqual(player.def_, 5)
        self.assertEqual(player.spd, 20)
        self.assertEqual(player.statuses, [])
        self.assertFalse(player.is_charged)

        # Wave 1 enemies match the seeded NORMAL pattern and master definitions
        self.assertEqual([e.monster_id for e in snapshot.enemies], expected_wave1)
        self.assertEqual(len({e.instance_id for e in snapshot.enemies}), len(expected_wave1))
        for enemy, monster_id in zip(snapshot.enemies, expected_wave1):
            master = self.monsters[monster_id]
            self.assertEqual(enemy.name, master["name"])
            self.assertEqual(enemy.image_path, master["image"])
            self.assertEqual(enemy.hp, master["hp"])
            self.assertEqual(enemy.max_hp, master["maxHp"])
            self.assertEqual(enemy.atk, master["atk"])
            self.assertEqual(enemy.def_, master["def"])
            self.assertEqual(enemy.spd, master["spd"])
            self.assertEqual(enemy.statuses, [])
            self.assertFalse(enemy.is_charged)
            self.assertFalse(enemy.endure_used)
            self.assertTrue(enemy.alive)

        # Snapshot can be serialized to JSON
        serialized = json.dumps(snapshot.to_dict(), ensure_ascii=False)
        self.assertIn('"phase": "player_turn"', serialized)

    def test_REQ_002_start_battle_seeded_rng_and_all_difficulties(self) -> None:
        """REQ-002: Seeded RNG reproduces selection and selects valid patterns per Difficulty."""
        for difficulty in Difficulty:
            with self.subTest(difficulty=difficulty):
                engine_a = BattleEngine(self.monsters, self.patterns, rng=random.Random(7))
                engine_b = BattleEngine(self.monsters, self.patterns, rng=random.Random(7))

                snap_a = engine_a.start_battle(difficulty)
                snap_b = engine_b.start_battle(difficulty)

                self.assertEqual(snap_a.difficulty, difficulty)
                self.assertEqual(
                    [e.monster_id for e in snap_a.enemies],
                    [e.monster_id for e in snap_b.enemies],
                )

                valid_wave1_sets = [pattern[0] for pattern in self.patterns[difficulty]]
                self.assertIn([e.monster_id for e in snap_a.enemies], valid_wave1_sets)

                # Multiple seeds should cover more than a single pattern candidate
                observed = set()
                for seed in range(50):
                    eng = BattleEngine(self.monsters, self.patterns, rng=random.Random(seed))
                    snap = eng.start_battle(difficulty)
                    observed.add(tuple(e.monster_id for e in snap.enemies))
                self.assertGreater(len(observed), 1)

    def test_REQ_002_start_battle_invalid_difficulty_raises_value_error(self) -> None:
        """REQ-002: Undefined or non-Difficulty values raise ValueError in start_battle()."""
        engine = BattleEngine(self.monsters, self.patterns, rng=random.Random(1))
        for invalid in ("extreme", "normal", None, 123):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    engine.start_battle(invalid)  # type: ignore[arg-type]

        partial_patterns = {Difficulty.EASY: self.patterns[Difficulty.EASY]}
        engine_missing = BattleEngine(self.monsters, partial_patterns, rng=random.Random(1))
        with self.assertRaises(ValueError):
            engine_missing.start_battle(Difficulty.HARD)

    def test_REQ_004_get_snapshot_requires_start_and_returns_defensive_copy(self) -> None:
        """REQ-004: get_snapshot() requires battle start and protects internal state from mutation."""
        engine = self._make_three_enemy_engine()
        with self.assertRaises(RuntimeError):
            engine.get_snapshot()

        started = engine.start_battle(Difficulty.EASY)
        snap = engine.get_snapshot()
        self.assertEqual(snap, started)

        snap.player.hp = 1
        snap.enemies[0].hp = 0
        snap.enemies[0].alive = False

        fresh = engine.get_snapshot()
        self.assertEqual(fresh.player.hp, 30)
        self.assertEqual(fresh.enemies[0].hp, self.monsters["slime_01"]["hp"])
        self.assertTrue(fresh.enemies[0].alive)

    def test_REQ_002_REQ_004_start_battle_resets_previous_state(self) -> None:
        """REQ-002, REQ-004: Calling start_battle() again resets player, target, and wave state."""
        engine = BattleEngine(self.monsters, self.patterns, rng=random.Random(3))
        engine.start_battle(Difficulty.EASY)
        engine.select_target_relative(1)

        restarted = engine.start_battle(Difficulty.HARD)
        self.assertEqual(restarted.difficulty, Difficulty.HARD)
        self.assertEqual(restarted.wave_index, 1)
        self.assertEqual(restarted.phase, GamePhase.PLAYER_TURN)
        self.assertEqual(restarted.player.hp, 30)
        self.assertEqual(restarted.player.mp, 10)
        self.assertEqual(restarted.selected_target_index, 0)
        valid_hard_wave1 = [p[0] for p in self.patterns[Difficulty.HARD]]
        self.assertIn([e.monster_id for e in restarted.enemies], valid_hard_wave1)

    def test_REQ_005_REQ_008_select_target_relative_wraps_and_skips_dead_enemies(self) -> None:
        """REQ-005, REQ-008: select_target_relative() cycles only over alive enemies (AC-008-3)."""
        engine = self._make_three_enemy_engine()
        snap = engine.start_battle(Difficulty.NORMAL)
        self.assertEqual(snap.selected_target_index, 0)

        # All 3 alive: forward wrap 0 -> 1 -> 2 -> 0
        self.assertEqual(engine.select_target_relative(1).selected_target_index, 1)
        self.assertEqual(engine.select_target_relative(1).selected_target_index, 2)
        self.assertEqual(engine.select_target_relative(1).selected_target_index, 0)

        # Backward wrap 0 -> 2 -> 1
        self.assertEqual(engine.select_target_relative(-1).selected_target_index, 2)
        self.assertEqual(engine.select_target_relative(-1).selected_target_index, 1)

        # Mark enemy 1 as defeated (HP=0, alive=False) and reset selection to 0
        engine.select_target_index(0)
        engine._enemies[1].hp = 0
        engine._enemies[1].alive = False

        # Forward skips dead index 1: 0 -> 2 -> 0
        self.assertEqual(engine.select_target_relative(1).selected_target_index, 2)
        self.assertEqual(engine.select_target_relative(1).selected_target_index, 0)

        # Backward skips dead index 1: 0 -> 2 -> 0
        self.assertEqual(engine.select_target_relative(-1).selected_target_index, 2)
        self.assertEqual(engine.select_target_relative(-1).selected_target_index, 0)

        # Even if only hp == 0 (alive flag stale), treat as unselectable
        engine._enemies[0].hp = 0
        self.assertEqual(engine.select_target_relative(1).selected_target_index, 2)
        self.assertEqual(engine.select_target_relative(-1).selected_target_index, 2)
        self.assertEqual(engine.get_snapshot().selected_target_index, 2)

    def test_REQ_005_REQ_008_select_target_index_selects_alive_and_ignores_dead_or_invalid(
        self,
    ) -> None:
        """REQ-005, REQ-008: select_target_index() allows alive enemies and rejects HP 0 or out-of-range."""
        engine = self._make_three_enemy_engine()
        engine.start_battle(Difficulty.NORMAL)

        self.assertEqual(engine.select_target_index(2).selected_target_index, 2)
        self.assertEqual(engine.select_target_index(1).selected_target_index, 1)
        self.assertEqual(engine.select_target_index(0).selected_target_index, 0)

        # Defeat enemy 1; selecting index 1 must keep current selection (0)
        engine._enemies[1].hp = 0
        engine._enemies[1].alive = False
        self.assertEqual(engine.select_target_index(1).selected_target_index, 0)

        # Selecting alive enemy 2 still succeeds
        self.assertEqual(engine.select_target_index(2).selected_target_index, 2)

        # Out-of-range indices (including negative) must not change selection
        for bad_index in (-1, -2, 3, 99):
            with self.subTest(bad_index=bad_index):
                self.assertEqual(
                    engine.select_target_index(bad_index).selected_target_index,
                    2,
                )

        self.assertEqual(engine.get_snapshot().selected_target_index, 2)


class _SequenceRandom(random.Random):
    """Deterministic Random subclass returning predefined values from random()."""

    def __init__(self, values: list[float], default: float = 0.0) -> None:
        super().__init__(0)
        self._values = list(values)
        self._default = default

    def random(self) -> float:
        if self._values:
            return self._values.pop(0)
        return self._default

    def choice(self, seq):  # type: ignore[override]
        return seq[0]


class TestBattleEnginePlayerSkills(unittest.TestCase):
    """Unit tests for BattleEngine player turn actions and formulas (DES-007 / T-009)."""

    @classmethod
    def setUpClass(cls) -> None:
        loader = BattleDataLoader(REPO_DATA_DIR)
        cls.monsters = loader.load_monsters()

    def _make_engine(
        self,
        waves: list[list[str]],
        rng: random.Random | None = None,
    ) -> BattleEngine:
        patterns = {
            Difficulty.EASY: [waves],
            Difficulty.NORMAL: [waves],
            Difficulty.HARD: [waves],
        }
        return BattleEngine(
            self.monsters,
            patterns,
            rng=rng if rng is not None else _SequenceRandom([], default=0.0),
        )

    def test_REQ_005_calculate_damage_formula_critical_cap_and_edge_cases(self) -> None:
        """REQ-005: calculate_damage() computes min(99, floor(a^2 / (a + DEF))) with 3x crit."""
        engine = self._make_engine([["slime_01"], ["slime_01"], ["slime_01"]])

        # Normal damage cases
        self.assertEqual(engine.calculate_damage(15, 0), 15)
        self.assertEqual(engine.calculate_damage(15, 3), 12)  # floor(225 / 18) = 12
        self.assertEqual(engine.calculate_damage(21, 2), 19)  # floor(441 / 23) = 19

        # Critical triples power a -> 3a
        self.assertEqual(
            engine.calculate_damage(12, 3, is_critical=True),
            33,  # a=36, floor(1296 / 39) = 33
        )

        # Max damage is capped at 99
        self.assertEqual(engine.calculate_damage(150, 0), 99)
        self.assertEqual(engine.calculate_damage(50, 5, is_critical=True), 99)

        # Zero or negative power returns 0 without division-by-zero
        self.assertEqual(engine.calculate_damage(0, 0), 0)
        self.assertEqual(engine.calculate_damage(0, 10), 0)
        self.assertEqual(engine.calculate_damage(-5, 5), 0)

    def test_REQ_005_calculate_hit_rate_formula_cap_and_edge_cases(self) -> None:
        """REQ-005: calculate_hit_rate() computes min(1.0, ACC * SPD / (SPD + EnemySPD))."""
        engine = self._make_engine([["slime_01"], ["slime_01"], ["slime_01"]])

        self.assertAlmostEqual(
            engine.calculate_hit_rate(0.9, 20, 1),
            0.9 * 20 / 21,
            places=6,
        )
        # Enemy SPD == 0 (e.g. Golem): HitRate == ACC
        self.assertAlmostEqual(
            engine.calculate_hit_rate(0.5, 20, 0),
            0.5,
            places=6,
        )
        # Capped at 1.0
        self.assertEqual(engine.calculate_hit_rate(1.5, 20, 0), 1.0)
        # Zero attacker or zero total SPD avoids ZeroDivisionError
        self.assertEqual(engine.calculate_hit_rate(0.9, 0, 0), 0.0)
        self.assertEqual(engine.calculate_hit_rate(0.9, 0, 10), 0.0)
        self.assertEqual(engine.calculate_hit_rate(0.0, 20, 5), 0.0)

    def test_REQ_005_REQ_008_itto_ryodan_single_target_hit_miss_and_status_modifiers(
        self,
    ) -> None:
        """REQ-005, REQ-008: Itto Ryodan (PEACE) attacks selected target with 100% ATK, ACC 1.1, MP 0."""
        # Hit case targeting index 1 (mummy_03: HP 27, DEF 2, SPD 2)
        engine = self._make_engine(
            [["slime_01", "mummy_03"], ["slime_01"], ["slime_01"]],
            rng=_SequenceRandom([0.1]),
        )
        engine.start_battle(Difficulty.NORMAL)
        engine.select_target_index(1)

        result = engine.execute_player_pose(PoseId.PEACE)
        self.assertIsInstance(result, BattleActionResult)
        self.assertTrue(result.accepted)
        self.assertEqual(result.snapshot.player.mp, 10)  # MP cost 0
        self.assertEqual(result.snapshot.enemies[0].hp, 10)  # Untargeted enemy untouched
        self.assertEqual(result.snapshot.enemies[1].hp, 27 - 13)  # floor(15^2 / (15 + 2)) = 13
        self.assertEqual(result.snapshot.phase, GamePhase.ENEMY_TURN_PREPARE)
        self.assertIn("attack", result.sound_events)
        self.assertTrue(len(result.logs) > 0)

        # Miss case against faster enemy (ghost_02 SPD 8: hit_rate = 1.1 * 20 / 28 = 0.7857..., roll 0.95 >= 0.7857)
        miss_engine = self._make_engine(
            [["ghost_02"], ["slime_01"], ["slime_01"]],
            rng=_SequenceRandom([0.95]),
        )
        miss_engine.start_battle(Difficulty.NORMAL)
        miss_result = miss_engine.execute_player_pose(PoseId.PEACE)
        self.assertTrue(miss_result.accepted)
        self.assertEqual(miss_result.snapshot.enemies[0].hp, 15)
        self.assertEqual(miss_result.snapshot.phase, GamePhase.ENEMY_TURN_PREPARE)

        # Status modifiers (player ATK_UP 1.5x, enemy DEF_UP 1.5x)
        mod_engine = self._make_engine(
            [["ghost_knight_05"], ["slime_01"], ["slime_01"]],
            rng=_SequenceRandom([0.0]),
        )
        mod_engine.start_battle(Difficulty.NORMAL)
        mod_engine._player.statuses.append(StatusEffect(StatusType.ATK_UP, 2))
        mod_engine._enemies[0].statuses.append(StatusEffect(StatusType.DEF_UP, 2))
        mod_result = mod_engine.execute_player_pose(PoseId.PEACE)
        expected_a = 15 * 1.5  # 22.5
        expected_def = 10 * 1.5  # 15.0
        expected_dmg = math.floor((expected_a ** 2) / (expected_a + expected_def))
        self.assertEqual(mod_result.snapshot.enemies[0].hp, 50 - expected_dmg)

    def test_REQ_005_seiken_zuki_single_target_hit_and_miss(self) -> None:
        """REQ-005: Seiken Zuki (PUNCH) deals 140% ATK with ACC 0.8 and 0 MP."""
        # Hit (hit_rate = 0.8 * 20 / 22 = 0.7272..., roll 0.7 < 0.7272)
        engine = self._make_engine(
            [["mummy_03"], ["slime_01"], ["slime_01"]],
            rng=_SequenceRandom([0.7]),
        )
        engine.start_battle(Difficulty.NORMAL)
        result = engine.execute_player_pose(PoseId.PUNCH)

        self.assertTrue(result.accepted)
        self.assertEqual(result.snapshot.player.mp, 10)
        self.assertEqual(result.snapshot.enemies[0].hp, 27 - 19)  # floor(21^2 / 23) = 19
        self.assertEqual(result.snapshot.phase, GamePhase.ENEMY_TURN_PREPARE)
        self.assertIn("attack", result.sound_events)

        # Miss (roll 0.75 >= 0.7272)
        miss_engine = self._make_engine(
            [["mummy_03"], ["slime_01"], ["slime_01"]],
            rng=_SequenceRandom([0.75]),
        )
        miss_engine.start_battle(Difficulty.NORMAL)
        miss_result = miss_engine.execute_player_pose(PoseId.PUNCH)
        self.assertTrue(miss_result.accepted)
        self.assertEqual(miss_result.snapshot.enemies[0].hp, 27)
        self.assertEqual(miss_result.snapshot.phase, GamePhase.ENEMY_TURN_PREPARE)

    def test_REQ_005_magic_shot_aoe_mp_cost_and_critical_10_percent(self) -> None:
        """REQ-005: Magic Shot (GUN) costs 15 MP, hits all alive enemies at 80% ATK with 10% crit (3x)."""
        # Two alive enemies + one already dead enemy (middle):
        # Enemy 0 (mummy_03: HP 27, DEF 2): hit roll 0.1, crit roll 0.05 (< 0.10 -> crit 3x -> dmg 34 -> HP 0)
        # Enemy 1 (slime_01): already dead -> skipped
        # Enemy 2 (zombie_04: HP 40, DEF 5): hit roll 0.1, crit roll 0.50 (>= 0.10 -> normal -> dmg 8 -> HP 32)
        engine = self._make_engine(
            [["mummy_03", "slime_01", "zombie_04"], ["slime_01"], ["slime_01"]],
            rng=_SequenceRandom([0.1, 0.05, 0.1, 0.50]),
        )
        engine.start_battle(Difficulty.NORMAL)
        engine._player.mp = 20
        engine._enemies[1].hp = 0
        engine._enemies[1].alive = False

        result = engine.execute_player_pose(PoseId.GUN)
        self.assertTrue(result.accepted)
        self.assertEqual(result.snapshot.player.mp, 5)  # 20 - 15
        self.assertEqual(result.snapshot.enemies[0].hp, 0)
        self.assertFalse(result.snapshot.enemies[0].alive)
        self.assertEqual(result.snapshot.enemies[1].hp, 0)
        self.assertEqual(result.snapshot.enemies[2].hp, 40 - 8)
        self.assertTrue(result.snapshot.enemies[2].alive)
        # Selected target was dead enemy 0, so it must shift to remaining alive enemy 2
        self.assertEqual(result.snapshot.selected_target_index, 2)
        self.assertEqual(result.snapshot.phase, GamePhase.ENEMY_TURN_PREPARE)
        self.assertIn("skill", result.sound_events)

    def test_REQ_005_love_and_peace_heals_15_caps_at_max_and_cures_poison(self) -> None:
        """REQ-005: Love and Peace (HEART) costs 30 MP, heals +15 HP (capped), cures POISON, preserves charge."""
        engine = self._make_engine([["mummy_03"], ["slime_01"], ["slime_01"]])
        engine.start_battle(Difficulty.NORMAL)
        engine._player.hp = 10
        engine._player.mp = 35
        engine._player.is_charged = True
        engine._player.statuses = [
            StatusEffect(StatusType.POISON, 3),
            StatusEffect(StatusType.DEF_UP, 2),
        ]

        result = engine.execute_player_pose(PoseId.HEART)
        self.assertTrue(result.accepted)
        self.assertEqual(result.snapshot.player.mp, 5)  # 35 - 30
        # Poison cured before end-of-turn poison check -> HP stays 10 + 15 = 25
        self.assertEqual(result.snapshot.player.hp, 25)
        self.assertEqual(
            [s.status_type for s in result.snapshot.player.statuses],
            [StatusType.DEF_UP],
        )
        # Non-attack skill must not consume charge flag
        self.assertTrue(result.snapshot.player.is_charged)
        self.assertEqual(result.snapshot.phase, GamePhase.ENEMY_TURN_PREPARE)
        self.assertIn("heal", result.sound_events)

        # Healing caps at max_hp (30)
        engine._phase = GamePhase.PLAYER_TURN
        engine._player.mp = 30
        result2 = engine.execute_player_pose(PoseId.HEART)
        self.assertTrue(result2.accepted)
        self.assertEqual(result2.snapshot.player.hp, 30)

    def test_REQ_005_guard_form_applies_def_up_2_turns_and_stacks(self) -> None:
        """REQ-005: Guard Form (GUARD) costs 10 MP, applies DEF_UP (2 turns), does not consume charge."""
        engine = self._make_engine([["mummy_03"], ["slime_01"], ["slime_01"]])
        engine.start_battle(Difficulty.NORMAL)
        engine._player.is_charged = True

        result = engine.execute_player_pose(PoseId.GUARD)
        self.assertTrue(result.accepted)
        self.assertEqual(result.snapshot.player.mp, 0)  # 10 - 10
        self.assertEqual(
            result.snapshot.player.statuses,
            [StatusEffect(StatusType.DEF_UP, 2)],
        )
        self.assertTrue(result.snapshot.player.is_charged)
        self.assertEqual(result.snapshot.phase, GamePhase.ENEMY_TURN_PREPARE)
        self.assertIn("buff", result.sound_events)

        # Second Guard Form stacks DEF_UP
        engine._phase = GamePhase.PLAYER_TURN
        engine._player.mp = 10
        result2 = engine.execute_player_pose(PoseId.GUARD)
        self.assertTrue(result2.accepted)
        self.assertEqual(len(result2.snapshot.player.statuses), 2)
        self.assertTrue(
            all(
                s == StatusEffect(StatusType.DEF_UP, 2)
                for s in result2.snapshot.player.statuses
            )
        )

    def test_REQ_005_charge_power_boosts_next_attack_1_8x_and_recovers_mp(self) -> None:
        """REQ-005: Charge Power (PHONE) sets is_charged, adds +10 MP (cap 100), and boosts next attack 1.8x."""
        engine = self._make_engine(
            [["zombie_04"], ["slime_01"], ["slime_01"]],
            rng=_SequenceRandom([0.0]),
        )
        engine.start_battle(Difficulty.NORMAL)
        engine._player.mp = 95

        charge_result = engine.execute_player_pose(PoseId.PHONE)
        self.assertTrue(charge_result.accepted)
        self.assertTrue(charge_result.snapshot.player.is_charged)
        self.assertEqual(charge_result.snapshot.player.mp, 100)  # 95 + 10 capped at 100
        self.assertEqual(charge_result.snapshot.phase, GamePhase.ENEMY_TURN_PREPARE)
        self.assertIn("buff", charge_result.sound_events)

        # Next attack (Seiken Zuki: 140% * 1.8 = 252% of 15 = 37.8 vs zombie DEF 5 -> floor(37.8^2 / 42.8) = 33)
        engine._phase = GamePhase.PLAYER_TURN
        attack_result = engine.execute_player_pose(PoseId.PUNCH)
        self.assertTrue(attack_result.accepted)
        self.assertFalse(attack_result.snapshot.player.is_charged)
        self.assertEqual(attack_result.snapshot.enemies[0].hp, 40 - 33)

    def test_REQ_005_hero_smash_guaranteed_hit_main_300_and_splash_70(self) -> None:
        """REQ-005: Hero Smash (SMASH) costs 90 MP, always hits, deals 300% to target and 70% to others."""
        # Even with rng returning 0.9999 and player SPD_DOWN, Hero Smash must 100% hit
        engine = self._make_engine(
            [["zombie_04", "goblin_09"], ["slime_01"], ["slime_01"]],
            rng=_SequenceRandom([0.9999, 0.9999]),
        )
        engine.start_battle(Difficulty.NORMAL)
        engine._player.mp = 90
        engine._player.statuses.append(StatusEffect(StatusType.SPD_DOWN, 3))
        engine.select_target_index(1)  # Target goblin_09 (HP 60, DEF 10, SPD 25)

        result = engine.execute_player_pose(PoseId.SMASH)
        self.assertTrue(result.accepted)
        self.assertEqual(result.snapshot.player.mp, 0)
        # Main target goblin_09: a=45, DEF=10 -> floor(2025 / 55) = 36 -> HP 24
        self.assertEqual(result.snapshot.enemies[1].hp, 60 - 36)
        # Other enemy zombie_04: a=10.5, DEF=5 -> floor(110.25 / 15.5) = 7 -> HP 33
        self.assertEqual(result.snapshot.enemies[0].hp, 40 - 7)
        self.assertEqual(result.snapshot.phase, GamePhase.ENEMY_TURN_PREPARE)
        self.assertIn("skill", result.sound_events)

    def test_REQ_005_insufficient_mp_rejects_without_consuming_turn(self) -> None:
        """REQ-005: Skills with insufficient MP return accepted=False, notify dialog, and keep PLAYER_TURN (AC-005-4)."""
        cases = (
            (PoseId.GUN, 14),
            (PoseId.HEART, 29),
            (PoseId.GUARD, 9),
            (PoseId.SMASH, 89),
        )
        for pose, mp in cases:
            with self.subTest(pose=pose.value, mp=mp):
                engine = self._make_engine([["mummy_03"], ["slime_01"], ["slime_01"]])
                engine.start_battle(Difficulty.NORMAL)
                engine._player.mp = mp
                engine._player.statuses.append(StatusEffect(StatusType.POISON, 2))

                result = engine.execute_player_pose(pose)
                self.assertFalse(result.accepted)
                self.assertEqual(result.snapshot.phase, GamePhase.PLAYER_TURN)
                self.assertEqual(result.snapshot.player.mp, mp)
                # Turn not consumed -> no poison damage taken
                self.assertEqual(result.snapshot.player.hp, 30)
                self.assertEqual(result.sound_events, [])
                self.assertTrue(
                    any("MP" in line for line in result.logs),
                    f"Expected MP shortage message in logs, got {result.logs}",
                )

    def test_REQ_005_dodge_only_poses_rejected_without_consuming_turn(self) -> None:
        """REQ-005: Dodge-only poses (GOOD, OK, POINT) are rejected and keep PLAYER_TURN (AC-005-5)."""
        for pose in (PoseId.GOOD, PoseId.OK, PoseId.POINT):
            with self.subTest(pose=pose.value):
                engine = self._make_engine([["mummy_03"], ["slime_01"], ["slime_01"]])
                engine.start_battle(Difficulty.NORMAL)
                engine._player.statuses.append(StatusEffect(StatusType.POISON, 2))

                result = engine.execute_player_pose(pose)
                self.assertFalse(result.accepted)
                self.assertEqual(result.snapshot.phase, GamePhase.PLAYER_TURN)
                self.assertEqual(result.snapshot.player.hp, 30)
                self.assertEqual(result.snapshot.player.mp, 10)
                self.assertEqual(result.snapshot.enemies[0].hp, 27)
                self.assertEqual(result.sound_events, [])

    def test_REQ_005_REQ_009_player_poison_damage_and_defeat_after_action(self) -> None:
        """REQ-005, REQ-009: Poison deals 15% max HP after player action and triggers LOSE when HP <= 0 (AC-009-1)."""
        # Non-lethal poison damage: HP 30 -> 26 (floor(30 * 0.15) = 4)
        engine = self._make_engine(
            [["mummy_03"], ["slime_01"], ["slime_01"]],
            rng=_SequenceRandom([0.0]),
        )
        engine.start_battle(Difficulty.NORMAL)
        engine._player.statuses.append(StatusEffect(StatusType.POISON, 2))

        result = engine.execute_player_pose(PoseId.PEACE)
        self.assertTrue(result.accepted)
        self.assertEqual(result.snapshot.player.hp, 26)
        self.assertEqual(result.snapshot.phase, GamePhase.ENEMY_TURN_PREPARE)
        self.assertIn("damage", result.sound_events)

        # Lethal poison damage even if last enemy is killed on the same action -> LOSE takes precedence (flow.md)
        lethal_engine = self._make_engine(
            [["slime_01"]],
            rng=_SequenceRandom([0.0]),
        )
        lethal_engine.start_battle(Difficulty.NORMAL)
        lethal_engine._player.hp = 3
        lethal_engine._player.statuses.append(StatusEffect(StatusType.POISON, 2))

        lethal_result = lethal_engine.execute_player_pose(PoseId.PEACE)
        self.assertTrue(lethal_result.accepted)
        self.assertEqual(lethal_result.snapshot.player.hp, 0)
        self.assertEqual(lethal_result.snapshot.phase, GamePhase.LOSE)
        self.assertIn("defeat", lethal_result.sound_events)

    def test_REQ_008_demon_king_endures_once_at_hp_1_then_falls(self) -> None:
        """REQ-008: Demon King endures lethal damage once at HP 1 (when HP > 1), then dies on next hit."""
        engine = self._make_engine(
            [["demon_king_17"]],
            rng=_SequenceRandom([0.0, 0.0]),
        )
        engine.start_battle(Difficulty.HARD)
        engine._enemies[0].hp = 5
        engine._player.mp = 90

        # First lethal hit (HP 5 -> endures at HP 1)
        res1 = engine.execute_player_pose(PoseId.SMASH)
        self.assertTrue(res1.accepted)
        self.assertEqual(res1.snapshot.enemies[0].hp, 1)
        self.assertTrue(res1.snapshot.enemies[0].alive)
        self.assertTrue(res1.snapshot.enemies[0].endure_used)
        self.assertEqual(res1.snapshot.phase, GamePhase.ENEMY_TURN_PREPARE)

        # Second hit while HP == 1 -> defeated -> WIN
        engine._phase = GamePhase.PLAYER_TURN
        res2 = engine.execute_player_pose(PoseId.PEACE)
        self.assertTrue(res2.accepted)
        self.assertEqual(res2.snapshot.enemies[0].hp, 0)
        self.assertFalse(res2.snapshot.enemies[0].alive)
        self.assertEqual(res2.snapshot.phase, GamePhase.WIN)
        self.assertIn("victory", res2.sound_events)

        # Also verify: if Demon King is already at HP 1 before endure_used is set, endure does NOT trigger
        engine2 = self._make_engine(
            [["demon_king_17"]],
            rng=_SequenceRandom([0.0]),
        )
        engine2.start_battle(Difficulty.HARD)
        engine2._enemies[0].hp = 1
        res3 = engine2.execute_player_pose(PoseId.PEACE)
        self.assertEqual(res3.snapshot.enemies[0].hp, 0)
        self.assertFalse(res3.snapshot.enemies[0].alive)
        self.assertEqual(res3.snapshot.phase, GamePhase.WIN)

    def test_REQ_008_wave_transition_carries_over_state_and_final_wave_wins(self) -> None:
        """REQ-008: Clearing a wave advances to next wave with state carryover +10 MP, final wave sets WIN (AC-008-1)."""
        engine = self._make_engine(
            [["slime_01"], ["ghost_02"], ["slime_01"]],
            rng=_SequenceRandom([0.0, 0.0, 0.0]),
        )
        engine.start_battle(Difficulty.EASY)
        engine._player.hp = 20
        engine._player.mp = 25
        engine._player.statuses = [StatusEffect(StatusType.DEF_UP, 2)]

        # Kill Wave 1 slime_01 (HP 10, DEF 0) with Itto Ryodan (dmg 15)
        w1 = engine.execute_player_pose(PoseId.PEACE)
        self.assertTrue(w1.accepted)
        self.assertEqual(w1.snapshot.wave_index, 2)
        self.assertEqual(w1.snapshot.phase, GamePhase.PLAYER_TURN)
        self.assertEqual([e.monster_id for e in w1.snapshot.enemies], ["ghost_02"])
        self.assertEqual(w1.snapshot.selected_target_index, 0)
        # Carryover: HP 20, MP 25 + 10 = 35, DEF_UP preserved
        self.assertEqual(w1.snapshot.player.hp, 20)
        self.assertEqual(w1.snapshot.player.mp, 35)
        self.assertEqual(w1.snapshot.player.statuses, [StatusEffect(StatusType.DEF_UP, 2)])

        # Kill Wave 2 ghost_02 (HP 15, DEF 3) with Seiken Zuki (dmg floor(441/24)=18)
        w2 = engine.execute_player_pose(PoseId.PUNCH)
        self.assertTrue(w2.accepted)
        self.assertEqual(w2.snapshot.wave_index, 3)
        self.assertEqual(w2.snapshot.phase, GamePhase.PLAYER_TURN)
        self.assertEqual([e.monster_id for e in w2.snapshot.enemies], ["slime_01"])
        self.assertEqual(w2.snapshot.player.mp, 45)  # 35 + 10

        # Kill Final Wave 3 slime_01 -> WIN
        w3 = engine.execute_player_pose(PoseId.PEACE)
        self.assertTrue(w3.accepted)
        self.assertEqual(w3.snapshot.wave_index, 3)
        self.assertEqual(w3.snapshot.phase, GamePhase.WIN)
        self.assertIn("victory", w3.sound_events)

    def test_REQ_009_rejects_pose_outside_player_turn(self) -> None:
        """REQ-009: execute_player_pose() returns accepted=False when phase != PLAYER_TURN (AC-009-3)."""
        for phase in (
            GamePhase.ENEMY_TURN_PREPARE,
            GamePhase.ENEMY_DODGE,
            GamePhase.WIN,
            GamePhase.LOSE,
        ):
            with self.subTest(phase=phase.value):
                engine = self._make_engine([["slime_01"], ["slime_01"], ["slime_01"]])
                engine.start_battle(Difficulty.EASY)
                engine._phase = phase

                result = engine.execute_player_pose(PoseId.PEACE)
                self.assertFalse(result.accepted)
                self.assertEqual(result.snapshot.phase, phase)
                self.assertEqual(result.snapshot.enemies[0].hp, 10)
                self.assertEqual(result.snapshot.player.hp, 30)
                self.assertEqual(result.snapshot.player.mp, 10)
                self.assertEqual(result.sound_events, [])


class _ControllableRandom(random.Random):
    """Deterministic Random subclass for controlling random(), choice(), and sample()."""

    def __init__(
        self,
        random_values: list[float] | None = None,
        choice_indices: list[int] | None = None,
        sample_indices: list[list[int]] | None = None,
        default_random: float = 0.0,
    ) -> None:
        super().__init__(0)
        self._random_values = list(random_values or [])
        self._choice_indices = list(choice_indices or [])
        self._sample_indices = [list(idxs) for idxs in (sample_indices or [])]
        self._default_random = default_random

    def random(self) -> float:
        if self._random_values:
            return self._random_values.pop(0)
        return self._default_random

    def choice(self, seq):  # type: ignore[override]
        idx = self._choice_indices.pop(0) if self._choice_indices else 0
        return seq[idx % len(seq)]

    def sample(self, population, k, *, counts=None):  # type: ignore[override]
        pop_list = list(population)
        if self._sample_indices:
            indices = self._sample_indices.pop(0)
            return [pop_list[i] for i in indices]
        return pop_list[:k]


class TestBattleEngineEnemyTurnAndDodge(unittest.TestCase):
    """Unit tests for BattleEngine enemy turn, dodge resolution, special skills, and round end (DES-008 / T-010)."""

    @classmethod
    def setUpClass(cls) -> None:
        loader = BattleDataLoader(REPO_DATA_DIR)
        cls.monsters = loader.load_monsters()

    def _make_engine(
        self,
        waves: list[list[str]],
        rng: random.Random | None = None,
    ) -> BattleEngine:
        patterns = {
            Difficulty.EASY: [waves],
            Difficulty.NORMAL: [waves],
            Difficulty.HARD: [waves],
        }
        return BattleEngine(
            self.monsters,
            patterns,
            rng=rng if rng is not None else _ControllableRandom(),
        )

    def test_REQ_006_REQ_009_phase_mismatch_returns_rejected_without_mutation(self) -> None:
        """REQ-006, REQ-009: prepare_next_enemy_action and resolve_enemy_dodge reject invalid phases (AC-009-3)."""
        engine = self._make_engine([["slime_01"], ["slime_01"], ["slime_01"]])
        engine.start_battle(Difficulty.EASY)

        for phase in (
            GamePhase.PLAYER_TURN,
            GamePhase.ENEMY_DODGE,
            GamePhase.WIN,
            GamePhase.LOSE,
        ):
            with self.subTest(method="prepare", phase=phase.value):
                engine._phase = phase
                res = engine.prepare_next_enemy_action()
                self.assertFalse(res.accepted)
                self.assertEqual(res.snapshot.phase, phase)
                self.assertEqual(res.sound_events, [])

        for phase in (
            GamePhase.PLAYER_TURN,
            GamePhase.ENEMY_TURN_PREPARE,
            GamePhase.WIN,
            GamePhase.LOSE,
        ):
            with self.subTest(method="resolve", phase=phase.value):
                engine._phase = phase
                res = engine.resolve_enemy_dodge(True)
                self.assertFalse(res.accepted)
                self.assertEqual(res.snapshot.phase, phase)
                self.assertEqual(res.sound_events, [])

    def test_REQ_006_REQ_008_alive_enemy_order_skips_dead_and_resolves_dodge_success_and_failure(
        self,
    ) -> None:
        """REQ-006, REQ-008: Alive enemies act in order, dead enemies are skipped, dodge prompt has 5.0s limit (AC-006-1, AC-006-2, AC-006-3, AC-008-3)."""
        # choice_indices: [0 (start_battle pattern), 2 (enemy 0 dodge pose GUN), 7 (enemy 2 dodge pose GOOD)]
        engine = self._make_engine(
            [["slime_01", "ghost_02", "goblin_09"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(
                random_values=[0.0, 0.0],
                choice_indices=[0, 2, 7],
            ),
        )
        engine.start_battle(Difficulty.NORMAL)
        # Mark middle enemy (ghost_02) dead before enemy turn
        engine._enemies[1].hp = 0
        engine._enemies[1].alive = False
        engine._phase = GamePhase.ENEMY_TURN_PREPARE

        # Enemy 0 (slime_01): prepare attack -> DodgePrompt 5.0s
        prep0 = engine.prepare_next_enemy_action()
        self.assertTrue(prep0.accepted)
        self.assertEqual(prep0.snapshot.phase, GamePhase.ENEMY_DODGE)
        prompt0 = prep0.snapshot.dodge_prompt
        self.assertIsInstance(prompt0, DodgePrompt)
        assert prompt0 is not None
        self.assertEqual(prompt0.enemy_instance_id, engine._enemies[0].instance_id)
        self.assertEqual(prompt0.enemy_name, "スライム")
        self.assertEqual(prompt0.skill_name, "こうげき")
        self.assertIn(prompt0.target_pose, ALL_DODGE_POSES)
        self.assertEqual(prompt0.target_pose, ALL_DODGE_POSES[2])
        self.assertEqual(prompt0.time_limit_seconds, 5.0)
        self.assertEqual(prompt0.remaining_seconds, 5.0)
        self.assertEqual(prompt0.hit_index, 1)
        self.assertEqual(prompt0.total_hits, 1)

        # Resolve enemy 0 dodge SUCCESS -> 0 damage, dodge_success SE, moves to next alive enemy (skipping dead index 1)
        res0 = engine.resolve_enemy_dodge(True)
        self.assertTrue(res0.accepted)
        self.assertEqual(res0.snapshot.player.hp, 30)
        self.assertIn("dodge_success", res0.sound_events)
        self.assertEqual(res0.snapshot.phase, GamePhase.ENEMY_TURN_PREPARE)
        self.assertIsNone(res0.snapshot.dodge_prompt)

        # Next enemy must be goblin_09 (index 2), skipping dead ghost_02 (index 1)
        prep2 = engine.prepare_next_enemy_action()
        self.assertTrue(prep2.accepted)
        self.assertEqual(prep2.snapshot.phase, GamePhase.ENEMY_DODGE)
        prompt2 = prep2.snapshot.dodge_prompt
        assert prompt2 is not None
        self.assertEqual(prompt2.enemy_instance_id, engine._enemies[2].instance_id)
        self.assertEqual(prompt2.enemy_name, "ゴブリン")
        self.assertEqual(prompt2.target_pose, ALL_DODGE_POSES[7])

        # Apply DEF_UP on player to confirm DEF status affects incoming damage
        # Goblin ATK=20, player DEF=5*1.5=7.5 -> floor(400 / 27.5) = 14
        engine._player.statuses.append(StatusEffect(StatusType.DEF_UP, 2))
        res2 = engine.resolve_enemy_dodge(False)
        self.assertTrue(res2.accepted)
        self.assertEqual(res2.snapshot.player.hp, 30 - 14)
        self.assertIn("damage", res2.sound_events)
        self.assertIsNone(res2.snapshot.dodge_prompt)
        # All enemies done -> round end: DEF_UP 2 -> 1, MP 10 -> 20, phase PLAYER_TURN
        self.assertEqual(res2.snapshot.phase, GamePhase.PLAYER_TURN)
        self.assertEqual(res2.snapshot.player.mp, 20)
        self.assertEqual(
            res2.snapshot.player.statuses,
            [StatusEffect(StatusType.DEF_UP, 1)],
        )

    def test_REQ_006_REQ_009_player_defeat_stops_remaining_enemies_immediately(self) -> None:
        """REQ-006, REQ-009: When player HP reaches 0 during enemy turn, battle immediately ends in LOSE (AC-009-1)."""
        engine = self._make_engine(
            [["goblin_09", "slime_01"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.0, 0.0]),
        )
        engine.start_battle(Difficulty.NORMAL)
        engine._player.hp = 5
        engine._phase = GamePhase.ENEMY_TURN_PREPARE

        engine.prepare_next_enemy_action()
        res = engine.resolve_enemy_dodge(False)
        self.assertTrue(res.accepted)
        self.assertEqual(res.snapshot.player.hp, 0)
        self.assertEqual(res.snapshot.phase, GamePhase.LOSE)
        self.assertIsNone(res.snapshot.dodge_prompt)
        self.assertIn("defeat", res.sound_events)

        # Further enemy calls are rejected after LOSE
        self.assertFalse(engine.prepare_next_enemy_action().accepted)

    def test_REQ_006_mummy_sticky_bandage_applies_spd_down_only_on_hit(self) -> None:
        """REQ-006: Mummy's ベタベタ包帯 deals 40% ATK and inflicts 3-turn SPD_DOWN on hit (0 dmg, no debuff on dodge)."""
        # Hit case (roll 0.85 -> ベタベタ包帯 since こうげき is 0.7)
        engine_hit = self._make_engine(
            [["mummy_03"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.85]),
        )
        engine_hit.start_battle(Difficulty.NORMAL)
        engine_hit._phase = GamePhase.ENEMY_TURN_PREPARE
        prep = engine_hit.prepare_next_enemy_action()
        assert prep.snapshot.dodge_prompt is not None
        self.assertEqual(prep.snapshot.dodge_prompt.skill_name, "ベタベタ包帯")

        # ATK 10 * 0.4 = 4, player DEF 5 -> floor(16 / 9) = 1
        res_hit = engine_hit.resolve_enemy_dodge(False)
        self.assertEqual(res_hit.snapshot.player.hp, 29)
        # Round end decrements 3 -> 2
        self.assertEqual(
            res_hit.snapshot.player.statuses,
            [StatusEffect(StatusType.SPD_DOWN, 2)],
        )

        # Dodge case -> 0 damage, no SPD_DOWN
        engine_dodge = self._make_engine(
            [["mummy_03"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.85]),
        )
        engine_dodge.start_battle(Difficulty.NORMAL)
        engine_dodge._phase = GamePhase.ENEMY_TURN_PREPARE
        engine_dodge.prepare_next_enemy_action()
        res_dodge = engine_dodge.resolve_enemy_dodge(True)
        self.assertEqual(res_dodge.snapshot.player.hp, 30)
        self.assertEqual(res_dodge.snapshot.player.statuses, [])

    def test_REQ_006_zombie_virus_hit_poisons_player_and_miss_50_percent_self_poison(self) -> None:
        """REQ-006: Zombie's ゾンビウイルス inflicts POISON (3T) on hit; on dodge 50% self-poison (3T) + end-of-action poison dmg."""
        # Hit case (roll 0.5 -> ゾンビウイルス since こうげき is 0.4)
        engine_hit = self._make_engine(
            [["zombie_04"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.5]),
        )
        engine_hit.start_battle(Difficulty.NORMAL)
        engine_hit._phase = GamePhase.ENEMY_TURN_PREPARE
        prep = engine_hit.prepare_next_enemy_action()
        assert prep.snapshot.dodge_prompt is not None
        self.assertEqual(prep.snapshot.dodge_prompt.skill_name, "ゾンビウイルス")

        # ATK 7 * 0.8 = 5.6, player DEF 5 -> floor(31.36 / 10.6) = 2
        res_hit = engine_hit.resolve_enemy_dodge(False)
        self.assertEqual(res_hit.snapshot.player.hp, 28)
        self.assertEqual(
            res_hit.snapshot.player.statuses,
            [StatusEffect(StatusType.POISON, 2)],  # 3 - 1 at round end
        )
        self.assertEqual(res_hit.snapshot.enemies[0].statuses, [])

        # Dodge case with self-poison triggering (roll 0.5 for skill, 0.2 < 0.5 for self-poison)
        engine_self = self._make_engine(
            [["zombie_04"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.5, 0.2]),
        )
        engine_self.start_battle(Difficulty.NORMAL)
        engine_self._phase = GamePhase.ENEMY_TURN_PREPARE
        engine_self.prepare_next_enemy_action()
        res_self = engine_self.resolve_enemy_dodge(True)
        self.assertEqual(res_self.snapshot.player.hp, 30)
        self.assertEqual(res_self.snapshot.player.statuses, [])
        # Zombie self-poisons -> end-of-action poison deals floor(40 * 0.15) = 6 -> HP 34, status 3 -> 2 at round end
        self.assertEqual(res_self.snapshot.enemies[0].hp, 40 - 6)
        self.assertEqual(
            res_self.snapshot.enemies[0].statuses,
            [StatusEffect(StatusType.POISON, 2)],
        )

        # Dodge case without self-poison (roll 0.8 >= 0.5)
        engine_no_self = self._make_engine(
            [["zombie_04"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.5, 0.8]),
        )
        engine_no_self.start_battle(Difficulty.NORMAL)
        engine_no_self._phase = GamePhase.ENEMY_TURN_PREPARE
        engine_no_self.prepare_next_enemy_action()
        res_no_self = engine_no_self.resolve_enemy_dodge(True)
        self.assertEqual(res_no_self.snapshot.enemies[0].hp, 40)
        self.assertEqual(res_no_self.snapshot.enemies[0].statuses, [])

    def test_REQ_006_ghost_knight_and_golem_non_attack_buffs_and_charge_2_3x(self) -> None:
        """REQ-006: Non-attack skills (守りがため 2T/3T, 力だめ 2.3x) apply immediately without DodgePrompt."""
        # Ghost Knight 守りがため (roll 0.90 >= 0.85) -> 2T DEF_UP, immediately applied, round end -> 1T
        gk_engine = self._make_engine(
            [["ghost_knight_05"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.90]),
        )
        gk_engine.start_battle(Difficulty.NORMAL)
        gk_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        gk_res = gk_engine.prepare_next_enemy_action()
        self.assertTrue(gk_res.accepted)
        self.assertIsNone(gk_res.snapshot.dodge_prompt)
        self.assertEqual(gk_res.snapshot.phase, GamePhase.PLAYER_TURN)
        self.assertEqual(
            gk_res.snapshot.enemies[0].statuses,
            [StatusEffect(StatusType.DEF_UP, 1)],  # 2 - 1 at round end
        )
        self.assertIn("buff", gk_res.sound_events)

        # Golem: round 1 守りがため (roll 0.60 in [0.50, 0.85)) -> 3T -> 2T after round end;
        # round 2 力だめ (roll 0.90 >= 0.85) -> is_charged=True;
        # round 3 こうげき (roll 0.10 < 0.50) -> 12 * 2.3 = 27.6 vs player DEF 5 -> floor(27.6^2 / 32.6) = 23
        golem_engine = self._make_engine(
            [["golem_07"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.60, 0.90, 0.10]),
        )
        golem_engine.start_battle(Difficulty.NORMAL)

        # Round 1: 守りがため (3T -> 2T after round end)
        golem_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        g1 = golem_engine.prepare_next_enemy_action()
        self.assertEqual(g1.snapshot.phase, GamePhase.PLAYER_TURN)
        self.assertEqual(
            g1.snapshot.enemies[0].statuses,
            [StatusEffect(StatusType.DEF_UP, 2)],
        )

        # Round 2: 力だめ (non-attack, sets is_charged=True)
        golem_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        g2 = golem_engine.prepare_next_enemy_action()
        self.assertEqual(g2.snapshot.phase, GamePhase.PLAYER_TURN)
        self.assertTrue(g2.snapshot.enemies[0].is_charged)

        # Round 3: こうげき (attack consumes is_charged for 2.3x power)
        golem_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        g3_prep = golem_engine.prepare_next_enemy_action()
        self.assertEqual(g3_prep.snapshot.phase, GamePhase.ENEMY_DODGE)
        g3_res = golem_engine.resolve_enemy_dodge(False)
        expected_dmg = math.floor(((12 * 2.3) ** 2) / (12 * 2.3 + 5))  # 23
        self.assertEqual(g3_res.snapshot.player.hp, 30 - expected_dmg)
        self.assertFalse(g3_res.snapshot.enemies[0].is_charged)

    def test_REQ_006_REQ_008_madman_psycho_impulse_hits_random_enemy_even_when_dodged(self) -> None:
        """REQ-006, REQ-008: Madman's サイコの衝動 deals 150% ATK to a random alive enemy even on dodge and skips killed enemy."""
        # Two enemies: madman_06 (index 0) and slime_01 (index 1).
        # choice_indices: [0 (pattern), 0 (dodge pose), 1 (random enemy target -> slime_01)]
        # random_values: [0.90 -> サイコの衝動 (>= 0.80)]
        engine = self._make_engine(
            [["madman_06", "slime_01"], ["ghost_02"], ["slime_01"]],
            rng=_ControllableRandom(
                random_values=[0.90],
                choice_indices=[0, 0, 1],
            ),
        )
        engine.start_battle(Difficulty.NORMAL)
        engine._phase = GamePhase.ENEMY_TURN_PREPARE

        prep = engine.prepare_next_enemy_action()
        assert prep.snapshot.dodge_prompt is not None
        self.assertEqual(prep.snapshot.dodge_prompt.skill_name, "サイコの衝動")

        # Player dodges -> player takes 0, slime_01 takes 18*1.5=27 vs DEF 0 -> 27 dmg -> dead!
        # Because slime_01 is now dead, it must NOT act; round finishes immediately -> PLAYER_TURN.
        res = engine.resolve_enemy_dodge(True)
        self.assertEqual(res.snapshot.player.hp, 30)
        self.assertEqual(res.snapshot.enemies[1].hp, 0)
        self.assertFalse(res.snapshot.enemies[1].alive)
        self.assertEqual(res.snapshot.phase, GamePhase.PLAYER_TURN)

        # Also test 発狂 (130% ATK) on hit: roll 0.65 in [0.50, 0.80)
        mad_engine = self._make_engine(
            [["madman_06"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.65]),
        )
        mad_engine.start_battle(Difficulty.NORMAL)
        mad_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        prep_mad = mad_engine.prepare_next_enemy_action()
        assert prep_mad.snapshot.dodge_prompt is not None
        self.assertEqual(prep_mad.snapshot.dodge_prompt.skill_name, "発狂")
        res_mad = mad_engine.resolve_enemy_dodge(False)
        expected_dmg = math.floor(((18 * 1.3) ** 2) / (18 * 1.3 + 5))  # 19
        self.assertEqual(res_mad.snapshot.player.hp, 30 - expected_dmg)

    def test_REQ_006_yukionna_blizzard_dual_debuff_and_absolute_zero(self) -> None:
        """REQ-006: Yukionna's 大吹雪 rolls ATK_DOWN and DEF_DOWN independently (50% each, 2T); 絶対零度 deals 999% (cap 99)."""
        # 大吹雪 (roll 0.50 in [0.35, 0.90)), both debuffs hit (0.2 < 0.5, 0.3 < 0.5)
        engine = self._make_engine(
            [["yukionna_08"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.50, 0.20, 0.30]),
        )
        engine.start_battle(Difficulty.NORMAL)
        engine._phase = GamePhase.ENEMY_TURN_PREPARE
        prep = engine.prepare_next_enemy_action()
        assert prep.snapshot.dodge_prompt is not None
        self.assertEqual(prep.snapshot.dodge_prompt.skill_name, "大吹雪")

        res = engine.resolve_enemy_dodge(False)
        expected_dmg = math.floor(((15 * 1.3) ** 2) / (15 * 1.3 + 5))  # 15
        self.assertEqual(res.snapshot.player.hp, 30 - expected_dmg)
        # Round end decrements 2 -> 1
        self.assertEqual(
            res.snapshot.player.statuses,
            [
                StatusEffect(StatusType.ATK_DOWN, 1),
                StatusEffect(StatusType.DEF_DOWN, 1),
            ],
        )

        # 絶対零度 (roll 0.95 >= 0.90) -> 999% ATK -> 99 dmg -> instant LOSE
        zero_engine = self._make_engine(
            [["yukionna_08"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.95]),
        )
        zero_engine.start_battle(Difficulty.NORMAL)
        zero_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        prep_zero = zero_engine.prepare_next_enemy_action()
        assert prep_zero.snapshot.dodge_prompt is not None
        self.assertEqual(prep_zero.snapshot.dodge_prompt.skill_name, "絶対零度")
        res_zero = zero_engine.resolve_enemy_dodge(False)
        self.assertEqual(res_zero.snapshot.player.hp, 0)
        self.assertEqual(res_zero.snapshot.phase, GamePhase.LOSE)

    def test_REQ_006_skeleton_issen_random_power_80_to_120_percent(self) -> None:
        """REQ-006: Skeleton's 一閃 uses a random power multiplier between 80% and 120% of ATK."""
        # Low roll: uniform(0.8, 1.2) with random=0.0 -> 0.8 (ATK 15*0.8=12 vs DEF 5 -> floor(144/17)=8)
        low_engine = self._make_engine(
            [["skeleton_10"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.80, 0.0]),
        )
        low_engine.start_battle(Difficulty.NORMAL)
        low_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        prep_low = low_engine.prepare_next_enemy_action()
        assert prep_low.snapshot.dodge_prompt is not None
        self.assertEqual(prep_low.snapshot.dodge_prompt.skill_name, "一閃")
        res_low = low_engine.resolve_enemy_dodge(False)
        self.assertEqual(res_low.snapshot.player.hp, 30 - 8)

        # High roll: uniform(0.8, 1.2) with random=1.0 -> 1.2 (ATK 15*1.2=18 vs DEF 5 -> floor(324/23)=14)
        high_engine = self._make_engine(
            [["skeleton_10"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.80, 1.0]),
        )
        high_engine.start_battle(Difficulty.NORMAL)
        high_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        high_engine.prepare_next_enemy_action()
        res_high = high_engine.resolve_enemy_dodge(False)
        self.assertEqual(res_high.snapshot.player.hp, 30 - 14)

    def test_REQ_006_siren_songs_buffs_heal_and_curse_song(self) -> None:
        """REQ-006: Siren's 力の歌/守りの歌/風の歌/祝福の歌 affect alive enemies immediately; 呪いの歌 uses DodgePrompt."""
        # 力の歌 (roll 0.15), 守りの歌 (0.35), 風の歌 (0.55), 祝福の歌 (0.95)
        cases = (
            (0.15, StatusType.ATK_UP),
            (0.35, StatusType.DEF_UP),
            (0.55, StatusType.SPD_UP),
        )
        for roll, expected_status in cases:
            with self.subTest(status=expected_status.value):
                engine = self._make_engine(
                    [["siren_11", "slime_01"], ["slime_01"], ["slime_01"]],
                    rng=_ControllableRandom(random_values=[roll]),
                )
                engine.start_battle(Difficulty.NORMAL)
                # Kill slime_01 so only siren_11 is alive
                engine._enemies[1].hp = 0
                engine._enemies[1].alive = False
                engine._phase = GamePhase.ENEMY_TURN_PREPARE

                res = engine.prepare_next_enemy_action()
                self.assertIsNone(res.snapshot.dodge_prompt)
                self.assertEqual(res.snapshot.phase, GamePhase.PLAYER_TURN)
                self.assertEqual(
                    res.snapshot.enemies[0].statuses,
                    [StatusEffect(expected_status, 1)],  # 2 - 1 at round end
                )
                self.assertEqual(res.snapshot.enemies[1].statuses, [])

        # 祝福の歌 (roll 0.95): heals alive enemies by +20 (capped at max_hp), does not revive dead enemy
        heal_engine = self._make_engine(
            [["siren_11", "goblin_09", "slime_01"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.95]),
        )
        heal_engine.start_battle(Difficulty.NORMAL)
        heal_engine._enemies[0].hp = 45  # max 50 -> 50
        heal_engine._enemies[1].hp = 20  # max 60 -> 40
        heal_engine._enemies[2].hp = 0   # dead -> stays 0
        heal_engine._enemies[2].alive = False
        heal_engine._phase = GamePhase.ENEMY_TURN_PREPARE

        heal_res = heal_engine.prepare_next_enemy_action()
        self.assertIsNone(heal_res.snapshot.dodge_prompt)
        self.assertEqual(heal_res.snapshot.enemies[0].hp, 50)
        self.assertEqual(heal_res.snapshot.enemies[1].hp, 40)
        self.assertEqual(heal_res.snapshot.enemies[2].hp, 0)
        self.assertFalse(heal_res.snapshot.enemies[2].alive)
        self.assertIn("heal", heal_res.sound_events)
        # goblin_09 still unacted -> ENEMY_TURN_PREPARE
        self.assertEqual(heal_res.snapshot.phase, GamePhase.ENEMY_TURN_PREPARE)

        # 呪いの歌 (roll 0.70): ATK 0% attack -> DodgePrompt, on hit inflicts 1 debuff (3T -> 2T at round end)
        curse_engine = self._make_engine(
            [["siren_11"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.70], choice_indices=[0, 0, 3]),
        )
        curse_engine.start_battle(Difficulty.NORMAL)
        curse_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        prep_curse = curse_engine.prepare_next_enemy_action()
        self.assertEqual(prep_curse.snapshot.phase, GamePhase.ENEMY_DODGE)
        assert prep_curse.snapshot.dodge_prompt is not None
        self.assertEqual(prep_curse.snapshot.dodge_prompt.skill_name, "呪いの歌")
        res_curse = curse_engine.resolve_enemy_dodge(False)
        self.assertEqual(res_curse.snapshot.player.hp, 30)  # 0% ATK damage
        self.assertEqual(len(res_curse.snapshot.player.statuses), 1)
        self.assertEqual(res_curse.snapshot.player.statuses[0].remaining_turns, 2)

    def test_REQ_006_reaper_curse_and_dracula_lifesteal(self) -> None:
        """REQ-006: Reaper's 呪い inflicts 2 distinct debuffs (3T); Dracula's 吸血 heals ceil(damage / 2)."""
        # Reaper 呪い (roll 0.50 in [0.40, 0.65)): sample indices [0, 3] -> ATK_DOWN, POISON
        reaper_engine = self._make_engine(
            [["reaper_12"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(
                random_values=[0.50],
                sample_indices=[[0, 3]],
            ),
        )
        reaper_engine.start_battle(Difficulty.NORMAL)
        reaper_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        prep_r = reaper_engine.prepare_next_enemy_action()
        assert prep_r.snapshot.dodge_prompt is not None
        self.assertEqual(prep_r.snapshot.dodge_prompt.skill_name, "呪い")
        res_r = reaper_engine.resolve_enemy_dodge(False)
        self.assertEqual(res_r.snapshot.player.hp, 30)
        self.assertEqual(
            res_r.snapshot.player.statuses,
            [
                StatusEffect(StatusType.ATK_DOWN, 2),
                StatusEffect(StatusType.POISON, 2),
            ],
        )

        # Dracula 吸血 (roll 0.30 in [0.20, 0.55)): ATK 20 * 0.9 = 18, player DEF 5 -> floor(324/23) = 14 -> heal ceil(14/2) = 7
        # Test odd damage too: give player DEF_UP (7.5) -> floor(324/25.5) = 12; use ATK_DOWN (14*0.9=12.6 vs 5 -> floor(158.76/17.6)=9 -> ceil(9/2)=5)
        drac_engine = self._make_engine(
            [["dracula_13"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.30]),
        )
        drac_engine.start_battle(Difficulty.NORMAL)
        drac_engine._enemies[0].hp = 40
        drac_engine._enemies[0].statuses.append(StatusEffect(StatusType.ATK_DOWN, 2))
        drac_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        prep_d = drac_engine.prepare_next_enemy_action()
        assert prep_d.snapshot.dodge_prompt is not None
        self.assertEqual(prep_d.snapshot.dodge_prompt.skill_name, "吸血")
        res_d = drac_engine.resolve_enemy_dodge(False)
        expected_dmg = math.floor(((20 * 0.7 * 0.9) ** 2) / (20 * 0.7 * 0.9 + 5))  # 9
        self.assertEqual(expected_dmg, 9)
        self.assertEqual(res_d.snapshot.player.hp, 30 - 9)
        self.assertEqual(res_d.snapshot.enemies[0].hp, 40 + math.ceil(9 / 2))  # +5 -> 45

    def test_REQ_006_REQ_008_medusa_snake_eyes_reflects_on_dodge_and_clears_wave(self) -> None:
        """REQ-006, REQ-008: Medusa's 蛇の目 hits herself when dodged, killing her and advancing wave / WIN."""
        engine = self._make_engine(
            [["medusa_14"]],
            rng=_ControllableRandom(random_values=[0.85]),  # >= 0.70 -> 蛇の目
        )
        engine.start_battle(Difficulty.HARD)
        engine._phase = GamePhase.ENEMY_TURN_PREPARE
        prep = engine.prepare_next_enemy_action()
        assert prep.snapshot.dodge_prompt is not None
        self.assertEqual(prep.snapshot.dodge_prompt.skill_name, "蛇の目")

        res = engine.resolve_enemy_dodge(True)
        self.assertTrue(res.accepted)
        self.assertEqual(res.snapshot.player.hp, 30)
        self.assertEqual(res.snapshot.enemies[0].hp, 0)
        self.assertFalse(res.snapshot.enemies[0].alive)
        # Final wave cleared by self-destruction -> WIN
        self.assertEqual(res.snapshot.phase, GamePhase.WIN)
        self.assertIn("victory", res.sound_events)

    def test_REQ_006_dread_angel_full_heal_and_salvation_demon_whisper(self) -> None:
        """REQ-006: Dread Angel's 祝福の旋律 full-heals on hit; Salvation Demon's 呪詛の囁き grants self DEF_UP 5T + player POISON 3T."""
        # Dread Angel 祝福の旋律 (roll 0.40 in [0.35, 0.55))
        angel_engine = self._make_engine(
            [["dread_angel_15"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.40]),
        )
        angel_engine.start_battle(Difficulty.HARD)
        angel_engine._enemies[0].hp = 12
        angel_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        prep_a = angel_engine.prepare_next_enemy_action()
        assert prep_a.snapshot.dodge_prompt is not None
        self.assertEqual(prep_a.snapshot.dodge_prompt.skill_name, "祝福の旋律")
        res_a = angel_engine.resolve_enemy_dodge(False)
        # ATK 35*0.4=14 vs DEF 5 -> floor(196/19)=10
        self.assertEqual(res_a.snapshot.player.hp, 30 - 10)
        self.assertEqual(res_a.snapshot.enemies[0].hp, 80)  # full heal

        # Salvation Demon 呪詛の囁き (roll 0.50 in [0.30, 0.70))
        demon_engine = self._make_engine(
            [["salvation_demon_16"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.50]),
        )
        demon_engine.start_battle(Difficulty.HARD)
        demon_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        prep_s = demon_engine.prepare_next_enemy_action()
        assert prep_s.snapshot.dodge_prompt is not None
        self.assertEqual(prep_s.snapshot.dodge_prompt.skill_name, "呪詛の囁き")
        res_s = demon_engine.resolve_enemy_dodge(False)
        # ATK 30*0.6=18 vs DEF 5 -> floor(324/23)=14
        self.assertEqual(res_s.snapshot.player.hp, 30 - 14)
        # Round end decrements: DEF_UP 5 -> 4, POISON 3 -> 2
        self.assertEqual(
            res_s.snapshot.enemies[0].statuses,
            [StatusEffect(StatusType.DEF_UP, 4)],
        )
        self.assertEqual(
            res_s.snapshot.player.statuses,
            [StatusEffect(StatusType.POISON, 2)],
        )

    def test_REQ_006_demon_king_summon_tiers_and_cap_reroll(self) -> None:
        """REQ-006: Demon King's 魔族召喚 summons by HP tier when alive < 3 and re-rolls when alive >= 3."""
        tier_cases = (
            (100, {"slime_01", "ghost_02", "mummy_03", "zombie_04"}),
            (40, {"slime_01", "ghost_02", "mummy_03", "zombie_04"}),
            (39, {"yukionna_08", "goblin_09", "siren_11", "skeleton_10"}),
            (10, {"yukionna_08", "goblin_09", "siren_11", "skeleton_10"}),
            (9, {"reaper_12", "dracula_13", "medusa_14"}),
        )
        for hp, expected_pool in tier_cases:
            with self.subTest(hp=hp):
                # roll 0.35 in [0.30, 0.40) -> 魔族召喚
                engine = self._make_engine(
                    [["demon_king_17"]],
                    rng=_ControllableRandom(random_values=[0.35], choice_indices=[0, 0]),
                )
                engine.start_battle(Difficulty.HARD)
                engine._enemies[0].hp = hp
                engine._phase = GamePhase.ENEMY_TURN_PREPARE

                res = engine.prepare_next_enemy_action()
                self.assertTrue(res.accepted)
                self.assertIsNone(res.snapshot.dodge_prompt)
                self.assertEqual(len(res.snapshot.enemies), 2)
                self.assertIn(res.snapshot.enemies[1].monster_id, expected_pool)
                # Newly summoned enemy does not act on the same turn
                self.assertEqual(res.snapshot.phase, GamePhase.PLAYER_TURN)

        # When 3 alive enemies already exist, 魔族召喚 must NOT trigger even on roll 0.35
        cap_engine = self._make_engine(
            [["demon_king_17", "slime_01", "ghost_02"]],
            rng=_ControllableRandom(random_values=[0.35]),
        )
        cap_engine.start_battle(Difficulty.HARD)
        cap_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        res_cap = cap_engine.prepare_next_enemy_action()
        self.assertTrue(res_cap.accepted)
        self.assertEqual(len(res_cap.snapshot.enemies), 3)  # No summon occurred
        # With 魔族召喚 excluded, total weight 0.90: 0.35*0.90=0.315 -> 大魔法陣 (attack -> ENEMY_DODGE)
        self.assertEqual(res_cap.snapshot.phase, GamePhase.ENEMY_DODGE)
        assert res_cap.snapshot.dodge_prompt is not None
        self.assertNotEqual(res_cap.snapshot.dodge_prompt.skill_name, "魔族召喚")

    def test_REQ_006_demon_king_void_dispel_and_primordial_darkness(self) -> None:
        """REQ-006: Demon King's 無の境地 dispels only player buffs; 真暗の創始 inflicts 1 guaranteed + 80% each of other 3 debuffs."""
        # 無の境地 (roll 0.65 in [0.60, 0.75))
        void_engine = self._make_engine(
            [["demon_king_17"]],
            rng=_ControllableRandom(random_values=[0.65]),
        )
        void_engine.start_battle(Difficulty.HARD)
        void_engine._player.is_charged = True
        void_engine._player.statuses = [
            StatusEffect(StatusType.ATK_UP, 3),
            StatusEffect(StatusType.DEF_UP, 2),
            StatusEffect(StatusType.SPD_UP, 2),
            StatusEffect(StatusType.SPD_DOWN, 3),
        ]
        void_engine._phase = GamePhase.ENEMY_TURN_PREPARE

        res_v = void_engine.prepare_next_enemy_action()
        self.assertTrue(res_v.accepted)
        self.assertIsNone(res_v.snapshot.dodge_prompt)
        self.assertEqual(res_v.snapshot.phase, GamePhase.PLAYER_TURN)
        # Only buffs removed; debuff kept (3 -> 2 at round end) and is_charged kept
        self.assertEqual(
            res_v.snapshot.player.statuses,
            [StatusEffect(StatusType.SPD_DOWN, 2)],
        )
        self.assertTrue(res_v.snapshot.player.is_charged)

        # 真暗の創始 (roll 0.80 in [0.75, 0.90)): guaranteed choice idx 0 (ATK_DOWN), other 3 rolls [0.1 (<0.8), 0.9 (>=0.8), 0.5 (<0.8)]
        dark_engine = self._make_engine(
            [["demon_king_17"]],
            rng=_ControllableRandom(
                random_values=[0.80, 0.10, 0.90, 0.50],
                choice_indices=[0, 0, 0],
            ),
        )
        dark_engine.start_battle(Difficulty.HARD)
        dark_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        prep_dk = dark_engine.prepare_next_enemy_action()
        assert prep_dk.snapshot.dodge_prompt is not None
        self.assertEqual(prep_dk.snapshot.dodge_prompt.skill_name, "真暗の創始")

        res_dk = dark_engine.resolve_enemy_dodge(False)
        # ATK 40*0.5=20 vs DEF 5 -> floor(400/25)=16
        self.assertEqual(res_dk.snapshot.player.hp, 30 - 16)
        self.assertEqual(
            [s.status_type for s in res_dk.snapshot.player.statuses],
            [StatusType.ATK_DOWN, StatusType.DEF_DOWN, StatusType.POISON],
        )
        self.assertTrue(all(s.remaining_turns == 2 for s in res_dk.snapshot.player.statuses))

    def test_REQ_006_REQ_008_REQ_009_demon_king_hp1_triple_attack_aftermath_and_defeat(self) -> None:
        """REQ-006, REQ-008, REQ-009: Demon King at HP 1 always uses 終末世界、独り。 (3 sequential DodgePrompts + aftermath)."""
        # Survive all 3 hits -> aftermath kills other enemies, logs '魔王を倒せ'
        engine = self._make_engine(
            [["demon_king_17", "slime_01", "goblin_09"]],
            rng=_ControllableRandom(
                random_values=[0.0],
                choice_indices=[0, 1, 2, 3],
            ),
        )
        engine.start_battle(Difficulty.HARD)
        engine._enemies[0].hp = 1
        engine._enemies[0].endure_used = True
        engine._phase = GamePhase.ENEMY_TURN_PREPARE

        prep = engine.prepare_next_enemy_action()
        self.assertTrue(prep.accepted)
        self.assertEqual(prep.snapshot.phase, GamePhase.ENEMY_DODGE)
        p1 = prep.snapshot.dodge_prompt
        assert p1 is not None
        self.assertEqual(p1.skill_name, "終末世界、独り。")
        self.assertEqual(p1.hit_index, 1)
        self.assertEqual(p1.total_hits, 3)
        self.assertEqual(p1.target_pose, ALL_DODGE_POSES[1])

        # Dodge hit 1 -> prompt for hit 2
        r1 = engine.resolve_enemy_dodge(True)
        self.assertTrue(r1.accepted)
        self.assertEqual(r1.snapshot.phase, GamePhase.ENEMY_DODGE)
        self.assertIn("dodge_success", r1.sound_events)
        p2 = r1.snapshot.dodge_prompt
        assert p2 is not None
        self.assertEqual(p2.hit_index, 2)
        self.assertEqual(p2.total_hits, 3)
        self.assertEqual(p2.target_pose, ALL_DODGE_POSES[2])
        # Aftermath must NOT have fired yet
        self.assertTrue(r1.snapshot.enemies[1].alive)
        self.assertTrue(r1.snapshot.enemies[2].alive)

        # Dodge hit 2 -> prompt for hit 3
        r2 = engine.resolve_enemy_dodge(True)
        self.assertTrue(r2.accepted)
        self.assertEqual(r2.snapshot.phase, GamePhase.ENEMY_DODGE)
        p3 = r2.snapshot.dodge_prompt
        assert p3 is not None
        self.assertEqual(p3.hit_index, 3)
        self.assertEqual(p3.total_hits, 3)
        self.assertEqual(p3.target_pose, ALL_DODGE_POSES[3])

        # Dodge hit 3 -> aftermath wipes slime_01 & goblin_09, logs '魔王を倒せ', returns to PLAYER_TURN
        r3 = engine.resolve_enemy_dodge(True)
        self.assertTrue(r3.accepted)
        self.assertIsNone(r3.snapshot.dodge_prompt)
        self.assertEqual(r3.snapshot.player.hp, 30)
        self.assertTrue(r3.snapshot.enemies[0].alive)
        self.assertEqual(r3.snapshot.enemies[0].hp, 1)
        self.assertFalse(r3.snapshot.enemies[1].alive)
        self.assertEqual(r3.snapshot.enemies[1].hp, 0)
        self.assertFalse(r3.snapshot.enemies[2].alive)
        self.assertEqual(r3.snapshot.enemies[2].hp, 0)
        self.assertTrue(any("魔王を倒せ" in line for line in r3.logs))
        self.assertEqual(r3.snapshot.phase, GamePhase.PLAYER_TURN)

        # Fail hit 2 -> immediately LOSE without prompting hit 3
        fail_engine = self._make_engine(
            [["demon_king_17"]],
            rng=_ControllableRandom(random_values=[0.0]),
        )
        fail_engine.start_battle(Difficulty.HARD)
        fail_engine._enemies[0].hp = 1
        fail_engine._enemies[0].endure_used = True
        fail_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        fail_engine.prepare_next_enemy_action()
        fail_engine.resolve_enemy_dodge(True)
        fail_res = fail_engine.resolve_enemy_dodge(False)
        self.assertEqual(fail_res.snapshot.player.hp, 0)
        self.assertEqual(fail_res.snapshot.phase, GamePhase.LOSE)
        self.assertIsNone(fail_res.snapshot.dodge_prompt)
        self.assertIn("defeat", fail_res.sound_events)

    def test_REQ_006_REQ_008_enemy_poison_death_advances_wave_and_round_end_decrements_and_recovers_mp(
        self,
    ) -> None:
        """REQ-006, REQ-008: Enemy poison ticks after its action (triggering next wave/WIN on death); round end decrements turns and adds +10 MP (cap 100)."""
        # Case 1: Round end decrements status turns (1 -> removed, 2 -> 1) and caps MP at 100
        engine = self._make_engine(
            [["slime_01"], ["ghost_02"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.0]),
        )
        engine.start_battle(Difficulty.EASY)
        engine._player.mp = 95
        engine._player.statuses = [
            StatusEffect(StatusType.DEF_UP, 1),
            StatusEffect(StatusType.ATK_UP, 2),
        ]
        engine._enemies[0].statuses = [
            StatusEffect(StatusType.SPD_UP, 1),
            StatusEffect(StatusType.DEF_UP, 3),
        ]
        engine._phase = GamePhase.ENEMY_TURN_PREPARE
        engine.prepare_next_enemy_action()
        res = engine.resolve_enemy_dodge(True)
        self.assertEqual(res.snapshot.phase, GamePhase.PLAYER_TURN)
        self.assertEqual(res.snapshot.player.mp, 100)  # 95 + 10 capped at 100
        self.assertEqual(
            res.snapshot.player.statuses,
            [StatusEffect(StatusType.ATK_UP, 1)],
        )
        self.assertEqual(
            res.snapshot.enemies[0].statuses,
            [StatusEffect(StatusType.DEF_UP, 2)],
        )

        # Case 2: Last enemy in Wave 1 dies from poison after its action -> Wave 2 starts with MP +10 and decremented player status
        poison_engine = self._make_engine(
            [["slime_01"], ["ghost_02"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.0]),
        )
        poison_engine.start_battle(Difficulty.EASY)
        poison_engine._enemies[0].hp = 1
        poison_engine._enemies[0].statuses = [StatusEffect(StatusType.POISON, 2)]
        poison_engine._player.statuses = [StatusEffect(StatusType.DEF_UP, 2)]
        poison_engine._phase = GamePhase.ENEMY_TURN_PREPARE

        poison_engine.prepare_next_enemy_action()
        w_res = poison_engine.resolve_enemy_dodge(True)
        self.assertEqual(w_res.snapshot.wave_index, 2)
        self.assertEqual([e.monster_id for e in w_res.snapshot.enemies], ["ghost_02"])
        self.assertEqual(w_res.snapshot.phase, GamePhase.PLAYER_TURN)
        self.assertEqual(w_res.snapshot.player.mp, 20)  # 10 + 10
        self.assertEqual(
            w_res.snapshot.player.statuses,
            [StatusEffect(StatusType.DEF_UP, 1)],
        )

    def test_REQ_006_REQ_008_additional_edge_cases_and_full_round_integration(self) -> None:
        """REQ-006, REQ-008: Verify Golem charge consumed on dodge, Demon King poison endure & summoned enemy next round, and full round cycle."""
        # 1. Golem charge is consumed even when player dodges the charged attack
        golem_engine = self._make_engine(
            [["golem_07"], ["slime_01"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.90, 0.10]),
        )
        golem_engine.start_battle(Difficulty.NORMAL)
        golem_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        self.assertTrue(golem_engine.prepare_next_enemy_action().snapshot.enemies[0].is_charged)
        golem_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        golem_engine.prepare_next_enemy_action()
        dodged = golem_engine.resolve_enemy_dodge(True)
        self.assertFalse(dodged.snapshot.enemies[0].is_charged)
        self.assertEqual(dodged.snapshot.player.hp, 30)

        # 2. Non-attack skill + enemy poison death clears wave immediately
        gk_poison = self._make_engine(
            [["ghost_knight_05"], ["slime_01"]],
            rng=_ControllableRandom(random_values=[0.90]),
        )
        gk_poison.start_battle(Difficulty.NORMAL)
        gk_poison._enemies[0].hp = 5  # poison dmg = floor(50 * 0.15) = 7 -> dies
        gk_poison._enemies[0].statuses = [StatusEffect(StatusType.POISON, 2)]
        gk_poison._phase = GamePhase.ENEMY_TURN_PREPARE
        res_gk = gk_poison.prepare_next_enemy_action()
        self.assertEqual(res_gk.snapshot.wave_index, 2)
        self.assertEqual(res_gk.snapshot.phase, GamePhase.PLAYER_TURN)

        # 3. Demon King endures lethal poison at HP 1 (when HP > 1), then summons and summoned enemy acts next round
        dk_engine = self._make_engine(
            [["demon_king_17"]],
            rng=_ControllableRandom(
                random_values=[0.35, 0.0, 0.0],
                choice_indices=[0, 0, 0, 0, 0, 0],
            ),
        )
        dk_engine.start_battle(Difficulty.HARD)
        dk_engine._enemies[0].hp = 10  # poison dmg = floor(100 * 0.15) = 15 -> endures at HP 1
        dk_engine._enemies[0].statuses = [StatusEffect(StatusType.POISON, 3)]
        dk_engine._phase = GamePhase.ENEMY_TURN_PREPARE
        r_summon = dk_engine.prepare_next_enemy_action()
        self.assertEqual(len(r_summon.snapshot.enemies), 2)
        self.assertEqual(r_summon.snapshot.enemies[0].hp, 1)
        self.assertTrue(r_summon.snapshot.enemies[0].endure_used)
        self.assertEqual(r_summon.snapshot.phase, GamePhase.PLAYER_TURN)

        # 4. Full round cycle with real stdlib random.Random + JSON serialization of DodgePrompt
        real_engine = self._make_engine(
            [["slime_01", "ghost_02"], ["slime_01"], ["slime_01"]],
            rng=random.Random(12345),
        )
        real_engine.start_battle(Difficulty.EASY)
        # Player uses Guard Form (MP 10 -> 0, DEF_UP 2T) -> ENEMY_TURN_PREPARE
        p_res = real_engine.execute_player_pose(PoseId.GUARD)
        self.assertTrue(p_res.accepted)
        self.assertEqual(p_res.snapshot.phase, GamePhase.ENEMY_TURN_PREPARE)

        # Enemy 0 prepares & resolves
        e0_prep = real_engine.prepare_next_enemy_action()
        self.assertEqual(e0_prep.snapshot.phase, GamePhase.ENEMY_DODGE)
        serialized = json.dumps(e0_prep.snapshot.to_dict(), ensure_ascii=False)
        self.assertIn('"time_limit_seconds": 5.0', serialized)
        e0_res = real_engine.resolve_enemy_dodge(True)
        self.assertEqual(e0_res.snapshot.phase, GamePhase.ENEMY_TURN_PREPARE)

        # Enemy 1 prepares & resolves -> back to PLAYER_TURN with MP +10 and DEF_UP 2 -> 1
        e1_prep = real_engine.prepare_next_enemy_action()
        self.assertEqual(e1_prep.snapshot.phase, GamePhase.ENEMY_DODGE)
        e1_res = real_engine.resolve_enemy_dodge(True)
        self.assertEqual(e1_res.snapshot.phase, GamePhase.PLAYER_TURN)
        self.assertEqual(e1_res.snapshot.player.mp, 10)
        self.assertEqual(
            e1_res.snapshot.player.statuses,
            [StatusEffect(StatusType.DEF_UP, 1)],
        )


if __name__ == "__main__":
    unittest.main()
