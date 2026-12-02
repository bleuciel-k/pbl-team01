"""Tests for BattleDataLoader and BattleEngine in app.battle_engine (DES-005 / T-007, DES-006 / T-008, DES-007 / T-009).

Covers REQ-001, REQ-002, REQ-004, REQ-005, REQ-008, REQ-009, NFR-003.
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
    AssetLoadError,
    BattleActionResult,
    Difficulty,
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
        """REQ-005, REQ-008: Itto Ryodan (PEACE) attacks selected target with 100% ATK, ACC 0.9, MP 0."""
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

        # Miss case (random roll >= hit_rate 0.9 * 20 / 22 = 0.818...)
        miss_engine = self._make_engine(
            [["mummy_03"], ["slime_01"], ["slime_01"]],
            rng=_SequenceRandom([0.95]),
        )
        miss_engine.start_battle(Difficulty.NORMAL)
        miss_result = miss_engine.execute_player_pose(PoseId.PEACE)
        self.assertTrue(miss_result.accepted)
        self.assertEqual(miss_result.snapshot.enemies[0].hp, 27)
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
        """REQ-005: Seiken Zuki (PUNCH) deals 140% ATK with ACC 0.5 and 0 MP."""
        # Hit (hit_rate = 0.5 * 20 / 22 = 0.4545..., roll 0.4 < 0.4545)
        engine = self._make_engine(
            [["mummy_03"], ["slime_01"], ["slime_01"]],
            rng=_SequenceRandom([0.4]),
        )
        engine.start_battle(Difficulty.NORMAL)
        result = engine.execute_player_pose(PoseId.PUNCH)

        self.assertTrue(result.accepted)
        self.assertEqual(result.snapshot.player.mp, 10)
        self.assertEqual(result.snapshot.enemies[0].hp, 27 - 19)  # floor(21^2 / 23) = 19
        self.assertEqual(result.snapshot.phase, GamePhase.ENEMY_TURN_PREPARE)
        self.assertIn("attack", result.sound_events)

        # Miss (roll 0.5 >= 0.4545)
        miss_engine = self._make_engine(
            [["mummy_03"], ["slime_01"], ["slime_01"]],
            rng=_SequenceRandom([0.5]),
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


if __name__ == "__main__":
    unittest.main()
