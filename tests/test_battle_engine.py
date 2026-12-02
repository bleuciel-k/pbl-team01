"""Tests for BattleDataLoader and BattleEngine in app.battle_engine (DES-005 / T-007, DES-006 / T-008).

Covers REQ-001, REQ-002, REQ-004, REQ-005, REQ-008, NFR-003.
"""

from __future__ import annotations

import json
import random
import shutil
import tempfile
import unittest
from pathlib import Path

from app.battle_engine import BattleDataLoader, BattleEngine
from app.models import AssetLoadError, Difficulty, GamePhase, PoseId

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


if __name__ == "__main__":
    unittest.main()
