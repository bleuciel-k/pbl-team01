"""Tests for sound effect WAV assets under data/se/ (T-011, T-026 / CR-006 / DES-005, DES-010).

Covers REQ-001, REQ-005, REQ-006, REQ-008, REQ-009, NFR-003.
"""

from __future__ import annotations

import tempfile
import unittest
import wave
from pathlib import Path

from app.battle_engine import (
    REQUIRED_SE_FILES as ENGINE_REQUIRED_SE_FILES,
    BattleDataLoader,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SE_DIR = REPO_ROOT / "data" / "se"

EXPECTED_SE_FILES: tuple[str, ...] = (
    "attack.wav",
    "skill.wav",
    "heal.wav",
    "buff.wav",
    "dodge_success.wav",
    "damage.wav",
    "defeat.wav",
    "select.wav",
)

MIN_WAV_HEADER_BYTES = 44
VALID_PCM_SAMPLE_WIDTHS: tuple[int, ...] = (1, 2, 3, 4)


def validate_wav_file(path: Path) -> wave._wave_params:
    """Validate that path points to a readable, non-empty uncompressed PCM WAV file.

    Raises ValueError if the file does not exist or fails WAV integrity checks.
    """
    if not path.is_file():
        raise ValueError(f"WAV file does not exist: {path}")

    file_size = path.stat().st_size
    if file_size <= MIN_WAV_HEADER_BYTES:
        raise ValueError(f"WAV file is too small ({file_size} bytes): {path}")

    with path.open("rb") as fp:
        header = fp.read(12)
    if len(header) < 12 or header[:4] != b"RIFF" or header[8:12] != b"WAVE":
        raise ValueError(f"Invalid RIFF/WAVE header in {path}")

    try:
        with wave.open(str(path), "rb") as wav_fp:
            params = wav_fp.getparams()
            if params.comptype != "NONE":
                raise ValueError(
                    f"Unsupported WAV compression '{params.comptype}' in {path}"
                )
            if params.nchannels < 1 or params.nchannels > 2:
                raise ValueError(
                    f"Invalid channel count {params.nchannels} in {path}"
                )
            if params.sampwidth not in VALID_PCM_SAMPLE_WIDTHS:
                raise ValueError(
                    f"Invalid sample width {params.sampwidth} in {path}"
                )
            if params.framerate <= 0:
                raise ValueError(
                    f"Invalid sample rate {params.framerate} in {path}"
                )
            if params.nframes <= 0:
                raise ValueError(
                    f"WAV file has no audio frames (nframes={params.nframes}): {path}"
                )

            frames = wav_fp.readframes(params.nframes)
            expected_bytes = params.nframes * params.nchannels * params.sampwidth
            if len(frames) != expected_bytes:
                raise ValueError(
                    f"Truncated WAV audio data in {path}: "
                    f"expected {expected_bytes} bytes, got {len(frames)}"
                )
            if not any(frames):
                raise ValueError(f"WAV audio data is completely silent: {path}")
            return params
    except (wave.Error, EOFError, OSError) as exc:
        raise ValueError(f"Failed to parse WAV file {path}: {exc}") from exc


class TestSeAssets(unittest.TestCase):
    """Verify placement and WAV validity of all required SE assets (T-011, T-026 / DES-005, DES-010)."""

    def test_REQ_001_NFR_003_se_directory_and_required_files_exist(self) -> None:
        """REQ-001, NFR-003: data/se/ exists, contains all 8 required SE .wav files, and excludes victory.wav (CR-006)."""
        self.assertTrue(SE_DIR.is_dir(), f"Missing SE directory: {SE_DIR}")
        self.assertFalse(
            (SE_DIR / "victory.wav").exists(),
            f"victory.wav must be moved out of data/se/ (CR-006): {SE_DIR / 'victory.wav'}",
        )

        for filename in EXPECTED_SE_FILES:
            with self.subTest(se_file=filename):
                se_path = SE_DIR / filename
                self.assertTrue(se_path.is_file(), f"Missing required SE file: {se_path}")
                self.assertGreater(
                    se_path.stat().st_size,
                    MIN_WAV_HEADER_BYTES,
                    f"SE file is empty or truncated: {se_path}",
                )

    def test_REQ_001_REQ_005_REQ_006_REQ_008_REQ_009_all_se_files_are_valid_wav(self) -> None:
        """REQ-001, REQ-005, REQ-006, REQ-008, REQ-009: All 8 SE files are valid PCM WAV files playable via HTML5 Audio."""
        for filename in EXPECTED_SE_FILES:
            with self.subTest(se_file=filename):
                se_path = SE_DIR / filename
                params = validate_wav_file(se_path)
                self.assertEqual(params.comptype, "NONE")
                self.assertGreaterEqual(params.nchannels, 1)
                self.assertLessEqual(params.nchannels, 2)
                self.assertIn(params.sampwidth, VALID_PCM_SAMPLE_WIDTHS)
                self.assertGreater(params.framerate, 0)
                self.assertGreater(params.nframes, 0)

    def test_REQ_001_REQ_005_REQ_006_REQ_008_REQ_009_se_files_match_battle_engine_spec(self) -> None:
        """REQ-001, REQ-005, REQ-006, REQ-008, REQ-009: SE filenames (8 files, without victory.wav) match DES-005 BattleDataLoader requirements."""
        self.assertEqual(set(EXPECTED_SE_FILES), set(ENGINE_REQUIRED_SE_FILES))
        self.assertEqual(len(EXPECTED_SE_FILES), 8)
        self.assertEqual(len(ENGINE_REQUIRED_SE_FILES), 8)
        self.assertNotIn("victory.wav", ENGINE_REQUIRED_SE_FILES)
        self.assertTrue(
            hasattr(BattleDataLoader, "REQUIRED_SE_FILES"),
            "BattleDataLoader must expose REQUIRED_SE_FILES (DES-005)",
        )
        self.assertEqual(BattleDataLoader.REQUIRED_SE_FILES, EXPECTED_SE_FILES)

    def test_REQ_001_wav_validator_rejects_missing_and_invalid_files(self) -> None:
        """REQ-001: WAV validation fails for missing, empty, non-WAV, 0-frame, and truncated files."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)

            missing_path = tmp_dir / "missing.wav"
            with self.subTest(case="missing"):
                with self.assertRaises(ValueError):
                    validate_wav_file(missing_path)

            empty_path = tmp_dir / "empty.wav"
            empty_path.write_bytes(b"")
            with self.subTest(case="empty"):
                with self.assertRaises(ValueError):
                    validate_wav_file(empty_path)

            non_wav_path = tmp_dir / "not_a_wav.wav"
            non_wav_path.write_bytes(b"NOT_A_RIFF_WAVE_FILE" * 10)
            with self.subTest(case="non_wav"):
                with self.assertRaises(ValueError):
                    validate_wav_file(non_wav_path)

            zero_frame_path = tmp_dir / "zero_frame.wav"
            with wave.open(str(zero_frame_path), "wb") as wav_fp:
                wav_fp.setnchannels(1)
                wav_fp.setsampwidth(2)
                wav_fp.setframerate(44100)
                wav_fp.writeframes(b"")
            with self.subTest(case="zero_frames"):
                with self.assertRaises(ValueError):
                    validate_wav_file(zero_frame_path)

            truncated_path = tmp_dir / "truncated.wav"
            with wave.open(str(truncated_path), "wb") as wav_fp:
                wav_fp.setnchannels(1)
                wav_fp.setsampwidth(2)
                wav_fp.setframerate(44100)
                wav_fp.writeframes(b"\x01\x02" * 100)
            raw_bytes = truncated_path.read_bytes()
            truncated_path.write_bytes(raw_bytes[:-20])
            with self.subTest(case="truncated"):
                with self.assertRaises(ValueError):
                    validate_wav_file(truncated_path)


if __name__ == "__main__":
    unittest.main()
