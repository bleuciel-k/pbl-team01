"""Tests for BGM assets (MP3 and Victory.wav) under data/bgm/ (T-022, T-026 / CR-004, CR-006 / DES-005).

Covers REQ-001, REQ-002, REQ-008, NFR-003.
"""

from __future__ import annotations

import struct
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
    "Victory.wav",
)

MIN_WAV_HEADER_BYTES = 44
WAV_FORMAT_PCM = 1
WAV_FORMAT_IEEE_FLOAT = 3
VALID_WAV_BITS_BY_FORMAT: dict[int, tuple[int, ...]] = {
    WAV_FORMAT_PCM: (8, 16, 24, 32),
    WAV_FORMAT_IEEE_FLOAT: (32, 64),
}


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


def validate_wav_file(path: Path) -> dict[str, int]:
    """Validate that path points to a readable, non-empty RIFF/WAVE file (PCM or IEEE Float).

    Supports both uncompressed integer PCM (format tag 1) and IEEE Float (format tag 3),
    both of which are playable via HTML5 Audio.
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

        fmt_info: dict[str, int] | None = None
        data_offset: int | None = None
        data_size: int | None = None

        while True:
            chunk_hdr = fp.read(8)
            if not chunk_hdr:
                break
            if len(chunk_hdr) < 8:
                raise ValueError(f"Truncated WAV chunk header in {path}")
            chunk_id, chunk_size = struct.unpack("<4sI", chunk_hdr)
            chunk_data_start = fp.tell()
            if chunk_data_start + chunk_size > file_size:
                raise ValueError(
                    f"Truncated WAV chunk {chunk_id!r} in {path}: "
                    f"declared {chunk_size} bytes beyond EOF"
                )

            if chunk_id == b"fmt ":
                if chunk_size < 16:
                    raise ValueError(f"Invalid fmt chunk size {chunk_size} in {path}")
                fmt_raw = fp.read(16)
                (
                    audio_format,
                    nchannels,
                    framerate,
                    byte_rate,
                    block_align,
                    bits_per_sample,
                ) = struct.unpack("<HHIIHH", fmt_raw)
                fmt_info = {
                    "audio_format": audio_format,
                    "nchannels": nchannels,
                    "framerate": framerate,
                    "byte_rate": byte_rate,
                    "block_align": block_align,
                    "bits_per_sample": bits_per_sample,
                }
            elif chunk_id == b"data":
                data_offset = chunk_data_start
                data_size = chunk_size

            next_offset = chunk_data_start + chunk_size + (chunk_size % 2)
            if next_offset > file_size:
                next_offset = file_size
            fp.seek(next_offset)

        if fmt_info is None:
            raise ValueError(f"Missing fmt chunk in WAV file: {path}")
        if data_offset is None or data_size is None:
            raise ValueError(f"Missing data chunk in WAV file: {path}")

        audio_format = fmt_info["audio_format"]
        if audio_format not in VALID_WAV_BITS_BY_FORMAT:
            raise ValueError(
                f"Unsupported WAV audio format {audio_format} in {path}"
            )
        nchannels = fmt_info["nchannels"]
        if nchannels < 1 or nchannels > 2:
            raise ValueError(f"Invalid channel count {nchannels} in {path}")
        framerate = fmt_info["framerate"]
        if framerate <= 0:
            raise ValueError(f"Invalid sample rate {framerate} in {path}")
        bits_per_sample = fmt_info["bits_per_sample"]
        if bits_per_sample not in VALID_WAV_BITS_BY_FORMAT[audio_format]:
            raise ValueError(
                f"Invalid bits_per_sample {bits_per_sample} for format {audio_format} in {path}"
            )
        expected_block_align = nchannels * (bits_per_sample // 8)
        if fmt_info["block_align"] != expected_block_align:
            raise ValueError(
                f"Invalid block_align {fmt_info['block_align']} "
                f"(expected {expected_block_align}) in {path}"
            )
        if fmt_info["byte_rate"] != framerate * expected_block_align:
            raise ValueError(
                f"Invalid byte_rate {fmt_info['byte_rate']} in {path}"
            )
        if data_size <= 0:
            raise ValueError(f"WAV file has no audio data (data_size={data_size}): {path}")
        if data_size % expected_block_align != 0:
            raise ValueError(
                f"WAV data size {data_size} is not aligned to block_align "
                f"{expected_block_align} in {path}"
            )

        fp.seek(data_offset)
        remaining = data_size
        has_nonzero = False
        while remaining > 0:
            chunk = fp.read(min(remaining, 65536))
            if not chunk:
                raise ValueError(f"Truncated WAV audio data in {path}")
            if any(chunk):
                has_nonzero = True
                break
            remaining -= len(chunk)
        if not has_nonzero:
            raise ValueError(f"WAV audio data is completely silent: {path}")

    return {
        "size": file_size,
        "audio_format": audio_format,
        "nchannels": nchannels,
        "framerate": framerate,
        "bits_per_sample": bits_per_sample,
        "data_size": data_size,
        "nframes": data_size // expected_block_align,
    }


class TestBgmAssets(unittest.TestCase):
    """Verify placement, MP3/WAV validity, and BattleDataLoader consistency of BGM assets (T-022, T-026 / DES-005)."""

    def test_REQ_001_REQ_002_REQ_008_NFR_003_bgm_directory_and_required_files_exist(self) -> None:
        """REQ-001, REQ-002, REQ-008, NFR-003: data/bgm/ exists and contains all 8 required non-empty BGM files with exact case (incl. Victory.wav)."""
        self.assertTrue(BGM_DIR.is_dir(), f"Missing BGM directory: {BGM_DIR}")
        actual_filenames = {p.name for p in BGM_DIR.iterdir() if p.is_file()}

        for filename in EXPECTED_BGM_FILES:
            with self.subTest(bgm_file=filename):
                self.assertIn(
                    filename,
                    actual_filenames,
                    f"Missing required BGM file (exact case check for NFR-003): {filename}",
                )
                bgm_path = BGM_DIR / filename
                self.assertTrue(bgm_path.is_file(), f"Missing required BGM file: {bgm_path}")
                self.assertGreater(
                    bgm_path.stat().st_size,
                    0,
                    f"BGM file is empty: {bgm_path}",
                )

    def test_REQ_001_REQ_002_REQ_008_NFR_003_all_bgm_files_are_valid_format(self) -> None:
        """REQ-001, REQ-002, REQ-008, NFR-003: All 7 .mp3 BGM files have valid MP3 headers and Victory.wav is a valid WAV file."""
        for filename in EXPECTED_BGM_FILES:
            with self.subTest(bgm_file=filename):
                bgm_path = BGM_DIR / filename
                if filename.endswith(".mp3"):
                    info = validate_mp3_file(bgm_path)
                    self.assertGreater(info["size"], 0)
                    self.assertGreater(info["size"], int(info["audio_offset"]) + 4)
                elif filename.endswith(".wav"):
                    wav_info = validate_wav_file(bgm_path)
                    self.assertIn(
                        wav_info["audio_format"],
                        (WAV_FORMAT_PCM, WAV_FORMAT_IEEE_FLOAT),
                    )
                    self.assertGreaterEqual(wav_info["nchannels"], 1)
                    self.assertLessEqual(wav_info["nchannels"], 2)
                    self.assertGreater(wav_info["framerate"], 0)
                    self.assertGreater(wav_info["nframes"], 0)
                else:
                    self.fail(f"Unexpected BGM file extension: {filename}")

    def test_REQ_001_REQ_002_REQ_008_bgm_files_match_battle_data_loader_spec(self) -> None:
        """REQ-001, REQ-002, REQ-008: BGM filenames (8 files incl. Victory.wav) match DES-005 BattleDataLoader REQUIRED_BGM_FILES."""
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
        self.assertEqual(len(engine_required), 8)
        self.assertIn("Victory.wav", engine_required)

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

    def test_REQ_001_REQ_008_wav_validator_rejects_missing_empty_and_invalid_files(self) -> None:
        """REQ-001, REQ-008: WAV validation rejects missing, empty, non-WAV, unsupported format, zero-frame, silent, and truncated files."""
        def _build_wav(
            audio_format: int,
            nchannels: int,
            framerate: int,
            bits_per_sample: int,
            payload: bytes,
            declared_data_size: int | None = None,
        ) -> bytes:
            block_align = nchannels * (bits_per_sample // 8)
            byte_rate = framerate * block_align
            fmt_chunk = struct.pack(
                "<4sIHHIIHH",
                b"fmt ",
                16,
                audio_format,
                nchannels,
                framerate,
                byte_rate,
                block_align,
                bits_per_sample,
            )
            data_size = len(payload) if declared_data_size is None else declared_data_size
            data_chunk = struct.pack("<4sI", b"data", data_size) + payload
            riff_size = 4 + len(fmt_chunk) + len(data_chunk)
            return struct.pack("<4sI4s", b"RIFF", riff_size, b"WAVE") + fmt_chunk + data_chunk

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)

            with self.subTest(case="missing"):
                with self.assertRaises(ValueError):
                    validate_wav_file(tmp_dir / "missing.wav")

            empty_path = tmp_dir / "empty.wav"
            empty_path.write_bytes(b"")
            with self.subTest(case="empty"):
                with self.assertRaises(ValueError):
                    validate_wav_file(empty_path)

            non_wav_path = tmp_dir / "not_a_wav.wav"
            non_wav_path.write_bytes(b"NOT_A_RIFF_WAVE_FILE" * 8)
            with self.subTest(case="non_wav"):
                with self.assertRaises(ValueError):
                    validate_wav_file(non_wav_path)

            unsupported_fmt_path = tmp_dir / "unsupported_fmt.wav"
            unsupported_fmt_path.write_bytes(_build_wav(6, 1, 44100, 16, b"\x01\x02" * 16))
            with self.subTest(case="unsupported_format"):
                with self.assertRaises(ValueError):
                    validate_wav_file(unsupported_fmt_path)

            zero_frames_path = tmp_dir / "zero_frames.wav"
            zero_frames_path.write_bytes(_build_wav(1, 1, 44100, 16, b""))
            with self.subTest(case="zero_frames"):
                with self.assertRaises(ValueError):
                    validate_wav_file(zero_frames_path)

            silent_path = tmp_dir / "silent.wav"
            silent_path.write_bytes(_build_wav(1, 1, 44100, 16, b"\x00\x00" * 16))
            with self.subTest(case="silent"):
                with self.assertRaises(ValueError):
                    validate_wav_file(silent_path)

            truncated_path = tmp_dir / "truncated.wav"
            truncated_path.write_bytes(
                _build_wav(1, 1, 44100, 16, b"\x01\x02" * 8, declared_data_size=64)
            )
            with self.subTest(case="truncated"):
                with self.assertRaises(ValueError):
                    validate_wav_file(truncated_path)


if __name__ == "__main__":
    unittest.main()
