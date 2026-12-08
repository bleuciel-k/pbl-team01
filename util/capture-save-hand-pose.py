"""Simple PyQt5 webcam capture tool for Victory Sign T-004 test images."""

from __future__ import annotations

import platform
import sys
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

WORKSPACE_DIR = Path(r"C:\Users\kazuh\orca\workspaces\pbl-team01\T-004-pose-templates")
TEST_IMAGES_DIR = WORKSPACE_DIR / "data" / "test_images"
HAND_SIGN_DIR = WORKSPACE_DIR / "data" / "hand_sign"

POSE_ITEMS: list[tuple[str, str, int]] = [
    ("peace", "vサイン", 10),
    ("punch", "グーパンチ", 10),
    ("gun", "右向き指差し", 10),
    ("heart", "人差し指と親指を交差", 10),
    ("guard", "手（パー）", 10),
    ("phone", "電話して", 10),
    ("smash", "閲覧者に向いた人差し指", 10),
    ("good", "+1", 10),
    ("ok", "okサイン", 10),
    ("point", "上向き指差し_1", 10),
    ("none", "手なし陰性サンプル", 10),
]

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp"}


def open_camera(device_index: int = 0) -> cv2.VideoCapture:
    """Open webcam with OS-appropriate backend and fallback."""
    if platform.system() == "Windows":
        cap = cv2.VideoCapture(device_index, cv2.CAP_DSHOW)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            return cap
        cap.release()
    cap = cv2.VideoCapture(device_index)
    if cap.isOpened():
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    return cap


class CaptureWindow(QMainWindow):
    """Main window for previewing webcam and saving pose test images."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Victory Sign - テスト画像撮影ツール (T-004)")
        self.resize(980, 640)

        self.cap: cv2.VideoCapture | None = None
        self.latest_raw_bgr: np.ndarray | None = None
        self.last_saved_path: Path | None = None

        self.mp_hands = mp.solutions.hands
        self.mp_drawing = mp.solutions.drawing_utils
        try:
            self.hands = self.mp_hands.Hands(
                static_image_mode=False,
                max_num_hands=1,
                min_detection_confidence=0.5,
                min_tracking_confidence=0.5,
            )
        except Exception:
            self.hands = None

        self._build_ui()
        self._init_camera(0)
        self._update_pose_ui()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_tick)
        self.timer.start(33)

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        root = QHBoxLayout(central)

        # Left: live camera preview
        left = QVBoxLayout()
        self.preview_label = QLabel("カメラ起動中...")
        self.preview_label.setAlignment(Qt.AlignCenter)
        self.preview_label.setMinimumSize(640, 480)
        self.preview_label.setStyleSheet(
            "background-color: #111; color: #eee; border: 1px solid #444;"
        )
        left.addWidget(self.preview_label, stretch=1)

        status_row = QHBoxLayout()
        self.hand_status_label = QLabel("手検出: ---")
        self.hand_status_label.setStyleSheet("font-size: 14px; font-weight: bold;")
        self.draw_landmarks_cb = QCheckBox(
            "骨格プレビュー表示（保存画像には描きません）"
        )
        self.draw_landmarks_cb.setChecked(True)
        self.mirror_cb = QCheckBox("左右反転（鏡表示）")
        self.mirror_cb.setChecked(True)
        status_row.addWidget(self.hand_status_label)
        status_row.addStretch()
        status_row.addWidget(self.draw_landmarks_cb)
        status_row.addWidget(self.mirror_cb)
        left.addLayout(status_row)

        root.addLayout(left, stretch=2)

        # Right: pose selection, reference image, controls
        right = QVBoxLayout()

        cam_row = QHBoxLayout()
        cam_row.addWidget(QLabel("カメラ番号:"))
        self.cam_combo = QComboBox()
        self.cam_combo.addItems(["0", "1", "2"])
        self.cam_combo.currentIndexChanged.connect(self._on_camera_changed)
        cam_row.addWidget(self.cam_combo)
        right.addLayout(cam_row)

        right.addWidget(QLabel("撮影するポーズ:"))
        self.pose_combo = QComboBox()
        for pose_id, label_ja, _ in POSE_ITEMS:
            self.pose_combo.addItem(f"{pose_id} ({label_ja})", pose_id)
        self.pose_combo.currentIndexChanged.connect(self._update_pose_ui)
        right.addWidget(self.pose_combo)

        self.count_label = QLabel("保存済み: 0 / 10 枚")
        self.count_label.setStyleSheet(
            "font-size: 16px; font-weight: bold; margin: 6px 0;"
        )
        right.addWidget(self.count_label)

        right.addWidget(QLabel("見本ポーズ:"))
        self.ref_label = QLabel()
        self.ref_label.setAlignment(Qt.AlignCenter)
        self.ref_label.setFixedSize(260, 220)
        self.ref_label.setStyleSheet(
            "background-color: #222; color: #ddd; border: 1px solid #555;"
        )
        right.addWidget(self.ref_label)

        self.capture_btn = QPushButton("撮影して保存 (Space / Click)")
        self.capture_btn.setMinimumHeight(52)
        self.capture_btn.setStyleSheet(
            "font-size: 16px; font-weight: bold; background-color: #2e7d32; color: white;"
        )
        self.capture_btn.clicked.connect(self._capture_and_save)
        right.addWidget(self.capture_btn)

        nav_row = QHBoxLayout()
        self.undo_btn = QPushButton("直前の1枚を削除")
        self.undo_btn.clicked.connect(self._undo_last)
        self.next_btn = QPushButton("次のポーズへ →")
        self.next_btn.clicked.connect(self._next_pose)
        nav_row.addWidget(self.undo_btn)
        nav_row.addWidget(self.next_btn)
        right.addLayout(nav_row)

        self.auto_next_cb = QCheckBox("10枚到達で自動的に次のポーズへ進む")
        self.auto_next_cb.setChecked(True)
        right.addWidget(self.auto_next_cb)

        self.info_label = QLabel("")
        self.info_label.setWordWrap(True)
        self.info_label.setStyleSheet("color: #2e7d32; font-size: 12px;")
        right.addWidget(self.info_label)

        right.addStretch()
        root.addLayout(right, stretch=1)

    def _init_camera(self, device_index: int) -> None:
        if self.cap is not None:
            self.cap.release()
        self.cap = open_camera(device_index)
        if not self.cap.isOpened():
            self.preview_label.setText(f"カメラ {device_index} を開けませんでした")

    def _on_camera_changed(self, idx: int) -> None:
        self._init_camera(idx)

    def _current_pose(self) -> tuple[str, str, int]:
        return POSE_ITEMS[self.pose_combo.currentIndex()]

    def _list_pose_files(self, pose_id: str) -> list[Path]:
        folder = TEST_IMAGES_DIR / pose_id
        if not folder.exists():
            return []
        return sorted(
            p
            for p in folder.iterdir()
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS
        )

    def _update_pose_ui(self) -> None:
        pose_id, label_ja, target = self._current_pose()
        files = self._list_pose_files(pose_id)
        count = len(files)
        self.count_label.setText(f"保存済み: {count} / {target} 枚")
        if count >= target:
            self.count_label.setStyleSheet(
                "font-size: 16px; font-weight: bold; color: #2e7d32; margin: 6px 0;"
            )
        else:
            self.count_label.setStyleSheet(
                "font-size: 16px; font-weight: bold; color: #1565c0; margin: 6px 0;"
            )

        if pose_id == "none":
            self.ref_label.setPixmap(QPixmap())
            self.ref_label.setText(
                "手が映らない状態で\n撮影してください\n（背景のみ等）"
            )
        else:
            ref_path = HAND_SIGN_DIR / f"hand_{pose_id}.jpg"
            if ref_path.exists():
                pix = QPixmap(str(ref_path)).scaled(
                    self.ref_label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
                self.ref_label.setPixmap(pix)
            else:
                self.ref_label.setPixmap(QPixmap())
                self.ref_label.setText(f"{label_ja}\n(見本画像なし)")

    def _on_tick(self) -> None:
        if self.cap is None or not self.cap.isOpened():
            return
        ok, frame = self.cap.read()
        if not ok or frame is None:
            return
        if self.mirror_cb.isChecked():
            frame = cv2.flip(frame, 1)

        self.latest_raw_bgr = frame.copy()
        display = frame.copy()

        if self.hands is not None:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            result = self.hands.process(rgb)
            if result.multi_hand_landmarks:
                self.hand_status_label.setText("手検出: OK")
                self.hand_status_label.setStyleSheet(
                    "font-size: 14px; font-weight: bold; color: #2e7d32;"
                )
                if self.draw_landmarks_cb.isChecked():
                    for lm in result.multi_hand_landmarks:
                        self.mp_drawing.draw_landmarks(
                            display, lm, self.mp_hands.HAND_CONNECTIONS
                        )
            else:
                self.hand_status_label.setText("手検出: 未検出")
                self.hand_status_label.setStyleSheet(
                    "font-size: 14px; font-weight: bold; color: #d84315;"
                )
        else:
            self.hand_status_label.setText("手検出プレビュー: 無効（撮影・保存は可能）")
            self.hand_status_label.setStyleSheet("font-size: 13px; color: #757575;")

        rgb_disp = cv2.cvtColor(display, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb_disp.shape
        qimg = QImage(rgb_disp.data, w, h, ch * w, QImage.Format_RGB888)
        pix = QPixmap.fromImage(qimg).scaled(
            self.preview_label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.preview_label.setPixmap(pix)

    def _capture_and_save(self) -> None:
        if self.latest_raw_bgr is None:
            QMessageBox.warning(self, "エラー", "カメラ映像が取得できていません。")
            return
        pose_id, _, target = self._current_pose()
        out_dir = TEST_IMAGES_DIR / pose_id
        out_dir.mkdir(parents=True, exist_ok=True)

        idx = 1
        while (out_dir / f"{pose_id}_{idx:03d}.jpg").exists():
            idx += 1
        out_path = out_dir / f"{pose_id}_{idx:03d}.jpg"

        # Use cv2.imencode + Path.write_bytes for full Unicode path safety on Windows
        ok, buf = cv2.imencode(".jpg", self.latest_raw_bgr)
        if not ok:
            QMessageBox.warning(self, "エラー", "JPEG エンコードに失敗しました。")
            return
        out_path.write_bytes(buf.tobytes())
        self.last_saved_path = out_path
        self.info_label.setText(f"保存しました: {out_path.relative_to(WORKSPACE_DIR)}")
        self._update_pose_ui()

        if self.auto_next_cb.isChecked():
            if len(self._list_pose_files(pose_id)) >= target:
                if self.pose_combo.currentIndex() < len(POSE_ITEMS) - 1:
                    self._next_pose()

    def _undo_last(self) -> None:
        if self.last_saved_path is not None and self.last_saved_path.exists():
            removed = self.last_saved_path
            removed.unlink()
            self.last_saved_path = None
            self.info_label.setText(f"削除しました: {removed.name}")
            self._update_pose_ui()

    def _next_pose(self) -> None:
        next_idx = (self.pose_combo.currentIndex() + 1) % len(POSE_ITEMS)
        self.pose_combo.setCurrentIndex(next_idx)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Space:
            self._capture_and_save()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.timer.stop()
        if self.cap is not None:
            self.cap.release()
        if self.hands is not None:
            self.hands.close()
        super().closeEvent(event)


def main() -> int:
    app = QApplication(sys.argv)
    win = CaptureWindow()
    win.show()
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
