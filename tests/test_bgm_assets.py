"""Tests for BGM MP3 assets under data/bgm/ (T-022 / CR-004 / DES-005).

Covers REQ-001, REQ-002, NFR-003.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import app.battle_engine as battle_engine
from app.battle_engine import BattleDataLoader

REPO_ROOT = Path(__file__).resolve().parent.parent
BGM_DIR = REPO_ROOT / "data" / "bgm"

EXPECTED_BGM_FILES: tuple[str, ...] = (
    "BGM_Title.mp3",
    "BGM_Battle_Easy.mp3",
    "BGM_Battle_Normal.mp3",
    "BGM_Battle_Hard.mp3",
    "BGM_Boss_Easy.mp3",
    "BGM_Boss_Normal.mp3",
    "BGM_Boss_Hard.mp3",
)


def _is_valid_mp3_frame_header(header: bytes) -> bool:
    """Return True if the 4-byte sequence is a valid MPEG Layer III (MP3) frame header."""
    if len(header) < 4:
        return False
    b0, b1, b2, _b3 = header[0], header[1], header[2], header[3]
    # 11-bit frame sync (all 1s)
    if b0 != 0xFF or (b1 & 0xE0) != 0xE0:
        return False
    # MPEG Audio version ID: 01 is reserved
    version_bits = (b1 >> 3) & 0x03
    if version_bits == 0x01:
        return False
    # Layer description: 01 is Layer III (MP3)
    layer_bits = (b1 >> 1) & 0x03
    if layer_bits != 0x01:
        return False
    # Bitrate index: 1111 is invalid
    bitrate_idx = (b2 >> 4) & 0x0F
    if bitrate_idx == 0x0F:
        return False
    # Sampling rate frequency index: 11 is reserved
    sample_rate_idx = (b2 >> 2) & 0x03
    if sample_rate_idx == 0x03:
        return False
    return True


def validate_mp3_file(path: Path) -> dict[str, int | bool]:
    """Validate that path points to a readable, non-empty MP3 file with valid headers.

    Supports both raw MPEG Layer III streams (frame sync 0xFF 0xE0+) and
    ID3v2-tagged MP3 files followed by a valid MPEG Layer III frame header.
    Raises ValueError if the file is missing, empty, or fails MP3 header checks.
    """
    if not path.is_file():
        raise ValueError(f"MP3 file does not exist: {path}")

    data = path.read_bytes()
    file_size = len(data)
    if file_size < 4:
        raise ValueError(f"MP3 file is empty or too small ({file_size} bytes): {path}")

    has_id3v2 = data[:3] == b"ID3"
    audio_offset = 0
    if has_id3v2:
        if file_size < 10:
            raise ValueError(f"Truncated ID3v2 header in {path}")
        major_version = data[3]
        minor_version = data[4]
        flags = data[5]
        size_bytes = data[6:10]
        if major_version not in (2, 3, 4) or minor_version == 0xFF:
            raise ValueError(
                f"Unsupported ID3v2 version {major_version}.{minor_version} in {path}"
            )
        if any((b & 0x80) != 0 for b in size_bytes):
            raise ValueError(f"Invalid syncsafe ID3v2 size in {path}")
        tag_size = (
            ((size_bytes[0] & 0x7F) << 21)
            | ((size_bytes[1] & 0x7F) << 14)
            | ((size_bytes[2] & 0x7F) << 7)
            | (size_bytes[3] & 0x7F)
        )
        footer_size = 10 if (flags & 0x10) else 0
        audio_offset = 10 + tag_size + footer_size
        if audio_offset + 4 >= file_size:
            raise ValueError(
                f"ID3v2 tag has no following MP3 audio frames in {path}"
            )
        # Skip optional zero-padding between ID3v2 tag and first MPEG frame
        while audio_offset < file_size - 4 and data[audio_offset] == 0x00:
            audio_offset += 1

    if audio_offset + 4 >= file_size:
        raise ValueError(f"MP3 file has no audio payload after header: {path}")

    if not _is_valid_mp3_frame_header(data[audio_offset : audio_offset + 4]):
        raise ValueError(
            f"Invalid MPEG Layer III frame header at offset {audio_offset} in {path}"
        )

    return {
        "size": file_size,
        "has_id3v2": has_id3v2,
        "audio_offset": audio_offset,
    }


class TestBgmAssets(unittest.TestCase):
    """Verify placement, MP3 validity, and BattleDataLoader consistency of BGM assets (T-022 / DES-005)."""

    def test_REQ_001_REQ_002_NFR_003_bgm_directory_and_required_files_exist(self) -> None:
        """REQ-001, REQ-002, NFR-003: data/bgm/ exists and contains all 7 required non-empty BGM .mp3 files."""
        self.assertTrue(BGM_DIR.is_dir(), f"Missing BGM directory: {BGM_DIR}")

        for filename in EXPECTED_BGM_FILES:
            with self.subTest(bgm_file=filename):
                bgm_path = BGM_DIR / filename
                self.assertTrue(bgm_path.is_file(), f"Missing required BGM file: {bgm_path}")
                self.assertGreater(
                    bgm_path.stat().st_size,
                    0,
                    f"BGM file is empty: {bgm_path}",
                )

    def test_REQ_001_REQ_002_NFR_003_all_bgm_files_are_valid_mp3(self) -> None:
        """REQ-001, REQ-002, NFR-003: All 7 BGM files have valid MP3 headers and non-empty audio payload."""
        for filename in EXPECTED_BGM_FILES:
            with self.subTest(bgm_file=filename):
                bgm_path = BGM_DIR / filename
                info = validate_mp3_file(bgm_path)
                self.assertGreater(info["size"], 0)
                self.assertGreater(info["size"], int(info["audio_offset"]) + 4)

    def test_REQ_001_REQ_002_bgm_files_match_battle_data_loader_spec(self) -> None:
        """REQ-001, REQ-002: T-022 BGM filenames match DES-005 BattleDataLoader REQUIRED_BGM_FILES."""
        self.assertTrue(
            hasattr(battle_engine, "REQUIRED_BGM_FILES"),
            "app.battle_engine must define REQUIRED_BGM_FILES (DES-005)",
        )
        self.assertTrue(
            hasattr(BattleDataLoader, "REQUIRED_BGM_FILES"),
            "BattleDataLoader must expose REQUIRED_BGM_FILES (DES-005)",
        )
        engine_required = battle_engine.REQUIRED_BGM_FILES
        loader_required = BattleDataLoader.REQUIRED_BGM_FILES

        self.assertIsInstance(engine_required, tuple)
        self.assertIsInstance(loader_required, tuple)
        self.assertEqual(engine_required, EXPECTED_BGM_FILES)
        self.assertEqual(loader_required, EXPECTED_BGM_FILES)
        self.assertEqual(len(engine_required), 7)

    def test_REQ_001_mp3_validator_rejects_missing_empty_and_invalid_files(self) -> None:
        """REQ-001: MP3 validation fails for missing, empty, non-MP3, ID3-only, and invalid-header files."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)

            missing_path = tmp_dir / "missing.mp3"
            with self.subTest(case="missing"):
                with self.assertRaises(ValueError):
                    validate_mp3_file(missing_path)

            empty_path = tmp_dir / "empty.mp3"
            empty_path.write_bytes(b"")
            with self.subTest(case="empty"):
                with self.assertRaises(ValueError):
                    validate_mp3_file(empty_path)

            non_mp3_path = tmp_dir / "not_an_mp3.mp3"
            non_mp3_path.write_bytes(b"NOT_AN_MP3_FILE_CONTENT" * 4)
            with self.subTest(case="non_mp3"):
                with self.assertRaises(ValueError):
                    validate_mp3_file(non_mp3_path)

            id3_only_path = tmp_dir / "id3_only.mp3"
            # ID3v2.3 header with tag size = 0 and no audio payload
            id3_only_path.write_bytes(b"ID3\x03\x00\x00\x00\x00\x00\x00")
            with self.subTest(case="id3_only"):
                with self.assertRaises(ValueError):
                    validate_mp3_file(id3_only_path)

            invalid_layer_path = tmp_dir / "invalid_layer.mp3"
            # 0xFF 0xFF has layer bits = 11 (Layer I, not Layer III)
            invalid_layer_path.write_bytes(b"\xff\xff\xb0\x00" + b"\x00" * 32)
            with self.subTest(case="invalid_layer"):
                with self.assertRaises(ValueError):
                    validate_mp3_file(invalid_layer_path)


if __name__ == "__main__":
    unittest.main()
