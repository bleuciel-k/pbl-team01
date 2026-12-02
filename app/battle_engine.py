"""Battle data loading and asset validation module (DES-005)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.models import AssetLoadError, Difficulty, PoseId

REQUIRED_SE_FILES: tuple[str, ...] = (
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

EXPECTED_WAVES_PER_PATTERN = 3

_REQUIRED_MONSTER_FIELDS: tuple[str, ...] = (
    "id",
    "name",
    "hp",
    "maxHp",
    "atk",
    "def",
    "spd",
    "skills",
    "image",
)


def _is_int(value: Any) -> bool:
    """Return True if value is an int and not a bool."""
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    """Return True if value is an int or float and not a bool."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class BattleDataLoader:
    """Loads enemy/pattern data and validates required game assets (DES-005)."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir: Path = Path(data_dir)

    @property
    def _enemy_assets_dir(self) -> Path:
        return self.data_dir / "enemy" / "assets"

    @property
    def _monsters_path(self) -> Path:
        return self._enemy_assets_dir / "monsters.json"

    @property
    def _patterns_path(self) -> Path:
        return self._enemy_assets_dir / "patterns.json"

    @property
    def _pose_templates_path(self) -> Path:
        return self.data_dir / "pose_templates.json"

    def _load_json(self, path: Path) -> Any:
        if not path.is_file():
            raise AssetLoadError(f"Required asset file not found: {path}")
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AssetLoadError(f"Failed to load JSON asset {path}: {exc}") from exc

    def _check_readable_file(self, path: Path) -> None:
        if not path.is_file():
            raise AssetLoadError(f"Required asset file not found: {path}")
        try:
            with path.open("rb") as fp:
                fp.read(1)
        except OSError as exc:
            raise AssetLoadError(f"Failed to read required asset {path}: {exc}") from exc

    def load_monsters(self) -> dict[str, dict[str, Any]]:
        """Load and validate enemy master definitions keyed by monster_id."""
        path = self._monsters_path
        raw = self._load_json(path)
        if not isinstance(raw, list) or not raw:
            raise AssetLoadError(
                f"Invalid monsters schema in {path}: expected a non-empty list."
            )

        monsters: dict[str, dict[str, Any]] = {}
        for index, entry in enumerate(raw):
            if not isinstance(entry, dict):
                raise AssetLoadError(
                    f"Invalid monster entry at index {index} in {path}: expected object."
                )

            missing_keys = [k for k in _REQUIRED_MONSTER_FIELDS if k not in entry]
            if missing_keys:
                raise AssetLoadError(
                    f"Monster entry at index {index} in {path} is missing keys: {missing_keys}."
                )

            monster_id = entry["id"]
            if not isinstance(monster_id, str) or not monster_id:
                raise AssetLoadError(
                    f"Invalid monster id at index {index} in {path}."
                )
            if monster_id in monsters:
                raise AssetLoadError(
                    f"Duplicate monster id '{monster_id}' in {path}."
                )

            if not isinstance(entry["name"], str) or not entry["name"]:
                raise AssetLoadError(
                    f"Invalid monster name for '{monster_id}' in {path}."
                )
            if not isinstance(entry["image"], str) or not entry["image"]:
                raise AssetLoadError(
                    f"Invalid image path for '{monster_id}' in {path}."
                )

            if not _is_int(entry["hp"]) or entry["hp"] <= 0:
                raise AssetLoadError(
                    f"Invalid hp for '{monster_id}' in {path}."
                )
            if not _is_int(entry["maxHp"]) or entry["maxHp"] <= 0:
                raise AssetLoadError(
                    f"Invalid maxHp for '{monster_id}' in {path}."
                )
            for stat_key in ("atk", "def", "spd"):
                if not _is_int(entry[stat_key]) or entry[stat_key] < 0:
                    raise AssetLoadError(
                        f"Invalid {stat_key} for '{monster_id}' in {path}."
                    )

            skills = entry["skills"]
            if not isinstance(skills, list) or not skills:
                raise AssetLoadError(
                    f"Invalid skills list for '{monster_id}' in {path}."
                )
            for skill_index, skill in enumerate(skills):
                if (
                    not isinstance(skill, dict)
                    or not isinstance(skill.get("name"), str)
                    or not skill["name"]
                    or not _is_number(skill.get("rate"))
                    or not _is_number(skill.get("powerRate"))
                ):
                    raise AssetLoadError(
                        f"Invalid skill at index {skill_index} for '{monster_id}' in {path}."
                    )

            monsters[monster_id] = dict(entry)

        return monsters

    def load_patterns(self) -> dict[Difficulty, list[list[list[str]]]]:
        """Load and validate wave spawn patterns grouped by Difficulty."""
        monsters = self.load_monsters()
        path = self._patterns_path
        raw = self._load_json(path)
        if not isinstance(raw, dict):
            raise AssetLoadError(
                f"Invalid patterns schema in {path}: expected top-level object."
            )

        patterns: dict[Difficulty, list[list[list[str]]]] = {}
        for difficulty in Difficulty:
            entries = raw.get(difficulty.value)
            if not isinstance(entries, list) or not entries:
                raise AssetLoadError(
                    f"Missing or empty pattern list for difficulty '{difficulty.value}' in {path}."
                )

            difficulty_patterns: list[list[list[str]]] = []
            for p_index, entry in enumerate(entries):
                if not isinstance(entry, dict):
                    raise AssetLoadError(
                        f"Invalid pattern entry at {difficulty.value}[{p_index}] in {path}."
                    )
                pattern_id = entry.get("pattern_id")
                if not isinstance(pattern_id, str) or not pattern_id:
                    raise AssetLoadError(
                        f"Invalid pattern_id at {difficulty.value}[{p_index}] in {path}."
                    )

                waves = entry.get("waves")
                if (
                    not isinstance(waves, list)
                    or len(waves) != EXPECTED_WAVES_PER_PATTERN
                ):
                    raise AssetLoadError(
                        f"Pattern '{pattern_id}' in {path} must define exactly "
                        f"{EXPECTED_WAVES_PER_PATTERN} waves."
                    )

                validated_waves: list[list[str]] = []
                for w_index, wave in enumerate(waves):
                    if not isinstance(wave, list) or not wave:
                        raise AssetLoadError(
                            f"Wave {w_index + 1} in pattern '{pattern_id}' ({path}) must be non-empty."
                        )
                    validated_wave: list[str] = []
                    for monster_id in wave:
                        if not isinstance(monster_id, str) or monster_id not in monsters:
                            raise AssetLoadError(
                                f"Undefined monster_id '{monster_id}' in pattern "
                                f"'{pattern_id}' wave {w_index + 1} ({path})."
                            )
                        validated_wave.append(monster_id)
                    validated_waves.append(validated_wave)

                difficulty_patterns.append(validated_waves)

            patterns[difficulty] = difficulty_patterns

        return patterns

    def validate_required_assets(self) -> list[Path]:
        """Validate all required JSON, template, image, and SE assets and return their paths."""
        validated: list[Path] = []
        seen: set[Path] = set()

        def _record(path: Path) -> None:
            if path not in seen:
                seen.add(path)
                validated.append(path)

        monsters = self.load_monsters()
        _record(self._monsters_path)

        self.load_patterns()
        _record(self._patterns_path)

        pose_templates_payload = self._load_json(self._pose_templates_path)
        if not isinstance(pose_templates_payload, dict):
            raise AssetLoadError(
                f"Invalid pose templates schema in {self._pose_templates_path}: expected object."
            )
        _record(self._pose_templates_path)

        asset_paths: list[Path] = []
        for monster in monsters.values():
            asset_paths.append(self._enemy_assets_dir / monster["image"])
        for pose in PoseId:
            asset_paths.append(self.data_dir / "hand_sign" / f"hand_{pose.value}.jpg")
        for se_name in REQUIRED_SE_FILES:
            asset_paths.append(self.data_dir / "se" / se_name)

        missing_paths: list[Path] = []
        for asset_path in asset_paths:
            try:
                self._check_readable_file(asset_path)
            except AssetLoadError:
                missing_paths.append(asset_path)
            else:
                _record(asset_path)

        if missing_paths:
            joined = ", ".join(str(p) for p in missing_paths)
            raise AssetLoadError(f"Missing or unreadable required assets: {joined}")

        return validated
