# 設計書: 〈アプリ名〉

- バージョン: v0.2
- 対応する要求仕様書: docs/specs/requirements.md v0.5（注: プロンプトでは v1.0 参照とされていたが、現行リポジトリ上の最新版は v0.5。またブラウザアプリ化に伴う `AGENTS.md` / `requirements.md` の差分は「9. 設計判断の記録」に記載）

## 1. 全体構成（モジュール構成図）

本アプリは **Python バックエンド（標準ライブラリ HTTP サーバー＋画像認識＋戦闘ロジック）＋ブラウザフロントエンド（HTML / CSS / JavaScript）** のローカル Web アプリケーションとして構成する。
3人で並行開発しやすいよう、`app/` 配下を **5つのモジュール** に分割し、「画像認識（`vision`）」「戦闘ロジック（`battle`）」「Webサーバー・ブラウザGUI（`web_server` + `static/`）」の3領域を1人1領域で分担できる構造とする（`models` は共通契約として最初に合意し、`main` は結線のみを担う）。

```mermaid
flowchart LR
    CAM["カメラデバイス"] --> VW["app/vision.py<br/>PoseClassifier / PoseHoldTracker / VisionWorker<br/>(担当者: )"]
    TPL["data/pose_templates.json<br/>MediaPipe Hands モデル"] --> VW

    BD["data/battle_data.json"] --> BE["app/battle.py<br/>BattleEngine / load_battle_data<br/>(担当者: )"]

    MDL["app/models.py<br/>共通データ構造・Enum<br/>(担当者: )"] -.-> VW
    MDL -.-> BE
    MDL -.-> WS

    VW -- "最新JPEGフレーム / PoseResult" --> WS["app/web_server.py<br/>GameController / AppHTTPServer<br/>(担当者: )"]
    WS -- "PoseResult / HoldStatus / キー操作" --> BE
    BE -- "BattleSnapshot / SEイベント" --> WS

    WS -- "MJPEG (/api/video_feed)<br/>JSON (/api/state)" --> FE["app/static/<br/>index.html / style.css / app.js<br/>(担当者: )"]
    FE -- "画面遷移・難易度・ターゲット操作<br/>(POST /api/*)" --> WS
    ASSETS["data/assets/<br/>画像・WAV効果音"] --> FE

    MAIN["app/main.py<br/>起動時検証・初期化・起動<br/>(担当者: )"] --> VW
    MAIN --> BE
    MAIN --> WS
```

### データの流れ（概要）
1. **起動時**: `app/main.py` が必須ファイル（見本ベクトル JSON、戦闘マスタ JSON、素材ファイル、MediaPipe モデル）の存在と読み込み可否を検証し、問題なければ各モジュールを初期化して `http://127.0.0.1:<port>/` を起動する。
2. **映像・ポーズ認識ループ（バックグラウンドスレッド）**: `app/vision.py` の `VisionWorker` がカメラから BGR フレームを取得し、MediaPipe Hands で21点の3D関節座標を抽出し、`data/pose_templates.json` と比較して `PoseResult` を生成する。同時に表示用 JPEG バイト列を最新バッファに保持する。
3. **ブラウザ表示・入力ループ**: ブラウザ（`app/static/app.js`）は `<img src="/api/video_feed">` で MJPEG 映像を受信しつつ、約 100ms 間隔（10Hz）で `GET /api/state` を取得して6分割戦闘画面・タイマー・ダイアログ・SE 再生を更新する。キーボード・ボタン操作は `POST /api/*` でバックエンドへ送信する。
4. **戦闘進行**: `GameController` が `VisionWorker` の最新ポーズと `PoseHoldTracker` の3秒継続状態を `BattleEngine` へ渡し、ターン進行・スキル実行・回避判定・勝敗判定を行う。

---

## 2. モジュールと責務

| モジュール（ファイル） | 責務 | 担当者 | 依存してよいもの |
|------------------------|------|--------|------------------|
| `app/models.py` | モジュール間で受け渡す Enum（ポーズ種別・難易度・画面状態・ターンフェーズ・スキルID・状態変化）および dataclass（`PoseResult`, `HoldStatus`, `BattleSnapshot` 等）の定義と辞書変換 | | Python 標準ライブラリのみ |
| `app/vision.py` | OpenCV によるカメラ映像取得、MediaPipe Hands による21点3D関節座標抽出、見本ベクトル（`data/pose_templates.json`）との角度・類似度による単一フレーム分類、3秒継続ホールド判定、バックグラウンド推論スレッド管理 | | `app/models.py`, OpenCV (`cv2`), NumPy (`numpy`), MediaPipe (`mediapipe`), Python 標準ライブラリ |
| `app/battle.py` | `data/battle_data.json` の読み込み・検証、難易度別の敵出現パターン選出、複数ウェーブ管理、7種スキルの効果計算、相手ターン10種ポーズの回避判定、HP/MP/バフ/状態異常管理、勝利・敗北判定 | | `app/models.py`, Python 標準ライブラリ |
| `app/web_server.py` ＋ `app/static/` (`index.html`, `style.css`, `app.js`) | Python 標準ライブラリ `http.server.ThreadingHTTPServer` によるローカル Web サーバー、MJPEG 映像配信・JSON REST API・状態調停（`GameController`）、ブラウザ上のタイトル画面・ヘルプ画面・6分割戦闘画面（`UI.png` 準拠）描画、キーボード入力受付、HTML5 Audio による SE 再生 | | `app/models.py`, `app/vision.py`, `app/battle.py`, Python 標準ライブラリ（フロントエンドは標準 HTML5 / CSS3 / Vanilla JS のみ） |
| `app/main.py` | 起動時の必須リソース検証（AC-001-3）、各モジュールのインスタンス生成と結線、ローカル HTTP サーバー起動、デフォルトブラウザ起動、終了時の安全なスレッド・カメラ解放 | | `app/models.py`, `app/vision.py`, `app/battle.py`, `app/web_server.py`, Python 標準ライブラリ |

### ディレクトリ・データファイル配置（想定）
- `data/pose_templates.json`: 10種ポーズの見本特徴ベクトル（手首基準正規化座標・関節角度等）
- `data/battle_data.json`: 7種スキルパラメータ、敵定義、難易度別（Easy/Normal/Hard）ウェーブ出現パターン、防御制限時間、状態異常パラメータ
- `data/assets/images/`: 10種ポーズアイコン画像、敵キャラクター画像、状態異常・バフアイコン画像
- `data/assets/se/`: 効果音ファイル（WAV 形式：攻撃、回復、バフ、回避成功、被弾、勝利、敗北、決定音 等）
- `data/test_images/<pose_label>/`: 認識精度テスト用静止画（各ポーズ10枚）

---

## 3. データ構造

### 3.1 画像・座標・特徴ベクトルの表現
- **入力カメラ画像 / テスト画像**: `numpy.ndarray`, 形状 `(H, W, 3)`, 色空間 `BGR`, データ型 `uint8`（OpenCV 標準形式）。MediaPipe 入力時に `vision.py` 内部で `RGB` に変換する。
- **配信用カメラ映像**: JPEG 圧縮済み `bytes`（`cv2.imencode(".jpg", frame_bgr)` の出力）。`/api/video_feed` から `multipart/x-mixed-replace; boundary=frame` 形式で送信する。
- **関節座標（MediaPipe Hands）**: `numpy.ndarray`, 形状 `(21, 3)`, データ型 `float32`。手首（landmark 0）を原点に平行移動し、手首〜中指付け根（landmark 9）の距離でスケール正規化した相対座標および主要関節角度を特徴ベクトルとする。
- **見本ベクトルファイル（`data/pose_templates.json`）**:
  ```json
  {
    "version": 1,
    "threshold": 0.85,
    "templates": [
      {"label": "v_sign", "vector": [0.0, 0.12, ...]}
    ]
  }
  ```

### 3.2 ポーズラベル（`PoseLabel` Enum）
`requirements.md` Q-001 で定義された10種ポーズを固定の識別子にマッピングする。

| `PoseLabel` 値 | 日本語名（要求仕様書） | 自分のターンでのスキル | 相手ターン回避 |
|----------------|------------------------|------------------------|----------------|
| `v_sign` | vサイン | 一刀両断（単体・攻撃中・命中高・MP0） | 対象 |
| `goo_punch` | グーパンチ | 正拳突き（単体・攻撃高・命中低・MP0） | 対象 |
| `point_right` | 右向き指差し | マジックショット（全体・攻撃中・命中高・MP少） | 対象 |
| `finger_cross` | 人差し指と親指を交差 | ラブアンドピース（自分HP回復・MP中） | 対象 |
| `open_hand` | 手（パー） | ガードフォーム（2ターン被ダメ半減・MP少） | 対象 |
| `call_me` | 電話して | 力だめ（MP回復＋次ターン攻撃力1.7倍・MP0） | 対象 |
| `point_viewer` | 閲覧者に向いた人差し指 | 必殺技 ヒーロースマッシュ（単体強魔法・必中・MP大） | 対象 |
| `plus_one` | +1 | （無効：待機維持） | 対象 |
| `ok_sign` | okサイン | （無効：待機維持） | 対象 |
| `point_up` | 上向き指差し_1 | （無効：待機維持） | 対象 |

### 3.3 主要データクラス（`app/models.py`）
- **`Difficulty(Enum)`**: `EASY = "easy"`, `NORMAL = "normal"`, `HARD = "hard"`
- **`ScreenState(Enum)`**: `TITLE`, `HELP`, `BATTLE`
- **`TurnPhase(Enum)`**: `PLAYER_TURN`, `ENEMY_TURN`, `VICTORY`, `DEFEAT`
- **`StatusEffect(Enum)`**: `GUARD_FORM`（2ターン被ダメ半減）, `CHARGE`（次ターン攻撃力1.7倍）, `POISON`（ターン終了時ダメージ）, `PARALYSIS`（行動不能/確率制約）
- **`PoseResult(dataclass)`**:
  - `label: Optional[PoseLabel]`（手未検出または閾値未満なら `None`）
  - `confidence: float`（0.0〜1.0 の類似度スコア）
  - `hand_detected: bool`
  - `timestamp: float`（`time.monotonic()` による秒）
- **`HoldStatus(dataclass)`**:
  - `pose: Optional[PoseLabel]`（現在継続中のポーズ）
  - `elapsed_sec: float`（現在の継続秒数）
  - `required_sec: float`（既定 `3.0`）
  - `confirmed: bool`（`elapsed_sec >= required_sec` で確定した瞬間のみ `True`）
- **`EnemyState(dataclass)`**:
  - `instance_id: int`, `enemy_id: str`, `name: str`, `hp: int`, `max_hp: int`, `attack: int`, `image_key: str`, `is_alive: bool`
- **`PlayerState(dataclass)`**:
  - `hp: int`, `max_hp: int`, `mp: int`, `max_mp: int`, `status_turns: dict[StatusEffect, int]`
- **`BattleSnapshot(dataclass)`**:
  - `difficulty: Difficulty`, `wave_index: int`, `total_waves: int`, `phase: TurnPhase`
  - `player: PlayerState`, `enemies: list[EnemyState]`, `selected_target_index: int`
  - `target_pose: Optional[PoseLabel]`（相手ターン時の見本ポーズ、自分ターンは `None`）
  - `timer_remaining_sec: float`, `timer_total_sec: float`
  - `logs: list[str]`（最新ダイアログ履歴）
  - `se_events: list[str]`（クライアントで再生すべき SE キー一覧）

---

## 4. 公開インタフェース

### DES-001: 共通データ型・シリアライズ群（`app/models.py`）
- シグネチャ:
  - `class PoseLabel(str, Enum)` / `class Difficulty(str, Enum)` / `class ScreenState(str, Enum)` / `class TurnPhase(str, Enum)` / `class SkillId(str, Enum)` / `class StatusEffect(str, Enum)`
  - `@dataclass class PoseResult` / `@dataclass class HoldStatus` / `@dataclass class EnemyState` / `@dataclass class PlayerState` / `@dataclass class BattleSnapshot`
  - `def to_json_dict(obj: object) -> dict[str, Any]`
- 入力 / 出力:
  - 各 dataclass インスタンスを受け取り、JSON シリアライズ可能な `dict` を返す。
- 事前条件 / 事後条件:
  - 事前条件: Enum 値は定義済みメンバであること。
  - 事後条件: `to_json_dict` の戻り値は `json.dumps()` で例外なくシリアライズ可能である。
- 例外:
  - `TypeError`: 未対応の型が `to_json_dict` に渡された場合。
- 担当者:
- 対応REQ: REQ-001, REQ-002, REQ-003, REQ-004, REQ-005, REQ-006, REQ-008, REQ-009

---

### DES-002: `PoseClassifier`（`app/vision.py`）
- シグネチャ:
  - `class PoseClassifier:`
  - `def __init__(self, template_path: Path, min_detection_confidence: float = 0.7) -> None`
  - `def extract_feature_vector(self, frame_bgr: np.ndarray) -> Optional[np.ndarray]`
  - `def classify_pose(self, frame_bgr: np.ndarray, timestamp: Optional[float] = None) -> PoseResult`
  - `def close(self) -> None`
- 入力 / 出力:
  - `template_path`: 見本ベクトル JSON（`data/pose_templates.json`）のパス。
  - `frame_bgr`: OpenCV 形式の画像（`np.ndarray`, shape `(H, W, 3)`, BGR, `uint8`）。
  - `classify_pose` の戻り値: `PoseResult`（手が未検出または類似度が閾値未満の場合は `label=None`）。
- 事前条件 / 事後条件:
  - 事前条件: `template_path` に有効な JSON 見本データが存在し、`frame_bgr` が空でない3チャネル `uint8` 配列であること。
  - 事後条件: 状態を持たない（ステートレス）ため、同一静止画に対して再現性のある `PoseResult` を返す。
- 例外:
  - `FileNotFoundError`: `template_path` が存在しない場合。
  - `ValueError`: 見本 JSON の形式不正、または `frame_bgr` の次元・dtype 不正の場合。
- 担当者:
- 対応REQ: REQ-005, REQ-006, NFR-004, NFR-005

---

### DES-003: `PoseHoldTracker`（`app/vision.py`）
- シグネチャ:
  - `class PoseHoldTracker:`
  - `def __init__(self, hold_seconds: float = 3.0) -> None`
  - `def update(self, pose: Optional[PoseLabel], now: float) -> HoldStatus`
  - `def reset(self) -> None`
- 入力 / 出力:
  - `pose`: 現在の認識ポーズ（未認識時は `None`）。
  - `now`: 単調増加時刻（秒、`time.monotonic()` 等。テスト時は任意の仮時刻を注入可能）。
  - 戻り値: `HoldStatus`（同じポーズが `hold_seconds` 以上継続した時点で `confirmed=True` となり、重複発火防止のため内部タイマーをリセットまたはロックする）。
- 事前条件 / 事後条件:
  - 事前条件: `hold_seconds > 0`、`now` は前回呼び出し以上であること。
  - 事後条件: `pose` が `None` または前回と異なるポーズに変わった場合、`elapsed_sec` は `0.0` にリセットされ `confirmed=False` を返す（AC-005-3）。
- 例外:
  - `ValueError`: `hold_seconds <= 0` の場合。
- 担当者:
- 対応REQ: REQ-005, REQ-006

---

### DES-004: `VisionWorker`（`app/vision.py`）
- シグネチャ:
  - `class VisionWorker:`
  - `def __init__(self, classifier: PoseClassifier, camera_index: int = 0, target_fps: float = 15.0) -> None`
  - `def start(self) -> None`
  - `def stop(self) -> None`
  - `def reconnect(self) -> bool`
  - `def get_latest_frame_jpeg(self) -> Optional[bytes]`
  - `def get_latest_pose(self) -> PoseResult`
  - `def get_camera_status(self) -> tuple[bool, Optional[str]]`
- 入力 / 出力:
  - `get_latest_frame_jpeg()`: 最新カメラフレームの JPEG バイト列（未取得時は `None`）。
  - `get_latest_pose()`: 最新フレームの `PoseResult`。
  - `get_camera_status()`: `(is_ok, error_message)`。カメラ未接続・切断時は `(False, "カメラ映像を取得できません...")`。
- 事前条件 / 事後条件:
  - 事前条件: `classifier` が初期化済みであること。
  - 事後条件: `start()` 後、別スレッドで非同期に映像取得・分類を継続し、スレッドセーフ（`threading.Lock` 保護）に最新結果を提供する。`stop()` 呼び出しでスレッドと `VideoCapture` が確実に解放される。
- 例外:
  - 実行時のカメラ切断では例外を外部に漏らさず、`get_camera_status()` で異常状態を通知する（AC-004-3）。
- 担当者:
- 対応REQ: REQ-004, REQ-005, REQ-006, NFR-003, NFR-004

---

### DES-005: `load_battle_data`（`app/battle.py`）
- シグネチャ:
  - `def load_battle_data(path: Path) -> BattleMasterData`
- 入力 / 出力:
  - `path`: 戦闘マスタ JSON（`data/battle_data.json`）のパス。
  - 戻り値: `BattleMasterData`（7種スキル定義、敵マスタ、難易度別の各ウェーブ出現パターン候補、防御制限時間（既定 5.0 秒）、状態異常パラメータを保持する dataclass）。
- 事前条件 / 事後条件:
  - 事前条件: `path` に仕様に準拠した JSON ファイルが存在すること。
  - 事後条件: 必須キー（全7スキル、Easy/Normal/Hard 各難易度のウェーブ定義、制限時間 > 0）がすべて検証された `BattleMasterData` を返す。
- 例外:
  - `FileNotFoundError`: ファイルが存在しない場合。
  - `ValueError`: JSON 構文エラーまたは必須スキーマ欠損の場合。
- 担当者:
- 対応REQ: REQ-001, REQ-002, REQ-005, REQ-006, REQ-008

---

### DES-006: `BattleEngine` — 難易度・戦闘開始・ターゲット管理（`app/battle.py`）
- シグネチャ:
  - `class BattleEngine:`
  - `def __init__(self, master: BattleMasterData, rng: Optional[random.Random] = None) -> None`
  - `def set_difficulty(self, difficulty: Difficulty) -> None`
  - `def start_battle(self) -> BattleSnapshot`
  - `def select_target(self, direction: Optional[int] = None, index: Optional[int] = None) -> BattleSnapshot`
  - `def get_snapshot(self) -> BattleSnapshot`
- 入力 / 出力:
  - `difficulty`: `Easy` / `Normal`（既定）/ `Hard`。
  - `select_target`: `direction`（`-1`: 左 / `+1`: 右）または `index`（0始まり番号キー）で生存中の敵のみをターゲット選択する。
  - 戻り値: 最新の `BattleSnapshot`。
- 事前条件 / 事後条件:
  - 事前条件: `master` が検証済みであること。`rng` を注入することで単体テストの乱数再現性を確保できる。
  - 事後条件: `start_battle()` は現在設定されている難易度（未変更時は `NORMAL`）の敵出現パターン候補からランダムに第1ウェーブを初期化し、`PLAYER_TURN` に遷移する（AC-002-2, AC-002-3）。HP が 0 以下の敵はターゲット選択対象外とする（AC-008-3）。
- 例外:
  - `ValueError`: 無効な `Difficulty` 値が渡された場合。
- 担当者:
- 対応REQ: REQ-002, REQ-004, REQ-005, REQ-008

---

### DES-007: `BattleEngine` — 自分のターン行動実行（`app/battle.py`）
- シグネチャ:
  - `def process_player_pose(self, hold_status: HoldStatus) -> BattleSnapshot`
- 入力 / 出力:
  - `hold_status`: `PoseHoldTracker.update()` の結果。
  - 戻り値: 行動反映後の `BattleSnapshot`（ダイアログ更新・SE イベント含む）。
- 事前条件 / 事後条件:
  - 事前条件: `phase == TurnPhase.PLAYER_TURN` のときに評価される。
  - 事後条件:
    - `phase` が `PLAYER_TURN` 以外（`VICTORY` / `DEFEAT` / `ENEMY_TURN`）の場合は何も実行せず現在のスナップショットを返す（AC-009-3）。
    - `hold_status.confirmed` が `False`、または `hold_status.pose` が `None`・回避専用ポーズ（`+1`, `ok_sign`, `point_up`）の場合は行動を実行せず待機を維持する（AC-005-3, AC-005-5）。
    - 消費 MP が不足している場合はダイアログに MP 不足メッセージを追記し、`PLAYER_TURN` を維持する（AC-005-4）。
    - スキル実行成功時は対象敵（単体攻撃時は `selected_target_index`、全体攻撃時は生存中の全敵）またはプレイヤーに効果を適用し、ログ・SE を記録する。全敵 HP <= 0 なら次ウェーブ開始または最終ウェーブなら `VICTORY` へ遷移し、敵が残っていれば `ENEMY_TURN` へ遷移する（AC-005-1, AC-005-2, AC-008-1, AC-008-3）。
- 例外:
  - なし（不正入力や MP 不足は正常なゲーム状態として処理する）。
- 担当者:
- 対応REQ: REQ-005, REQ-008, REQ-009

---

### DES-008: `BattleEngine` — 相手ターン回避判定・状態異常・勝敗判定（`app/battle.py`）
- シグネチャ:
  - `def start_enemy_attack(self, now: float) -> BattleSnapshot`
  - `def update_enemy_turn(self, current_pose: Optional[PoseLabel], hold_status: HoldStatus, now: float) -> BattleSnapshot`
- 入力 / 出力:
  - `current_pose`: 現フレームの認識ポーズ。
  - `hold_status`: 現時点の3秒継続状態。
  - `now`: 現在時刻（秒）。
  - 戻り値: 更新後の `BattleSnapshot`。
- 事前条件 / 事後条件:
  - 事前条件: `phase == TurnPhase.ENEMY_TURN` であること。
  - 事後条件:
    - `start_enemy_attack` は生存中の敵（HP > 0 のみ、AC-008-3）ごとに10種ポーズからランダムに `target_pose` を選び、難易度に関わらず一定の制限時間カウントダウンを開始する（AC-006-1）。
    - 制限時間内に `hold_status.confirmed and hold_status.pose == target_pose`、または時間切れ（`timer_remaining_sec <= 0`）の瞬間に `current_pose == target_pose` であれば回避成功（ダメージ0、回避ログ・SE、AC-006-2）。
    - 上記以外で時間切れとなった場合は回避失敗とし、敵の攻撃ダメージ（`GUARD_FORM` 中は半減）および状態異常（毒・麻痺等）を適用し、ログ・SE を記録する（AC-006-3）。
    - 毒等のターン終了時ダメージ処理を含め、プレイヤー HP <= 0 となった場合は HP を 0 に丸めて `TurnPhase.DEFEAT` に遷移する（AC-009-1）。生存していれば次の生存敵の攻撃、または全敵攻撃完了後に `PLAYER_TURN` へ戻る。
- 例外:
  - なし。
- 担当者:
- 対応REQ: REQ-006, REQ-008, REQ-009

---

### DES-009: `GameController` & `AppHTTPServer`（`app/web_server.py`）
- シグネチャ:
  - `class GameController:`
    - `def __init__(self, vision: VisionWorker, tracker: PoseHoldTracker, battle: BattleEngine) -> None`
    - `def tick(self, now: float) -> dict[str, Any]`
    - `def handle_command(self, action: str, payload: dict[str, Any]) -> dict[str, Any]`
  - `class AppHTTPServer(ThreadingHTTPServer):`
    - `def __init__(self, host: str, port: int, controller: GameController, static_dir: Path, assets_dir: Path) -> None`
- 公開 HTTP エンドポイント（すべて `127.0.0.1` にバインド）:
  - `GET /` および `GET /static/*`, `GET /assets/*`: フロントエンド HTML/CSS/JS および画像・WAV 効果音配信
  - `GET /api/video_feed`: MJPEG 映像ストリーム（`Content-Type: multipart/x-mixed-replace; boundary=frame`）
  - `GET /api/state`: 画面状態・戦闘スナップショット・認識結果・3秒ホールド進捗・カメラ状態・SE イベントを JSON で返却
  - `POST /api/difficulty`: `{"difficulty": "easy"|"normal"|"hard"}` で難易度変更（`TITLE` 画面のみ有効）
  - `POST /api/screen`: `{"screen": "title"|"help"|"battle"}` で画面遷移・ヘルプ開閉（直前画面を記憶し復帰）
  - `POST /api/battle/start`: 戦闘開始
  - `POST /api/battle/target`: `{"direction": -1|1}` または `{"index": int}` で単体ターゲット切替
  - `POST /api/battle/return_title`: 勝利・敗北後のタイトル復帰
  - `POST /api/camera/retry`: カメラ切断時の再接続試行
- 事前条件 / 事後条件:
  - 事後条件: `ScreenState` が `HELP`・`TITLE`、または `TurnPhase` が `VICTORY`・`DEFEAT`、またはカメラ異常で一時停止中のときは、`VisionWorker` の認識結果を `BattleEngine` へ送らず誤実行を防止する（AC-003-3, AC-004-3, AC-009-3）。
- 例外:
  - 不正な JSON や未知のアクションには HTTP `400 Bad Request`（JSON エラー応答）を返し、サーバーをクラッシュさせない。
- 担当者:
- 対応REQ: REQ-001, REQ-002, REQ-003, REQ-004, REQ-005, REQ-006, REQ-008, REQ-009, NFR-002, NFR-003, NFR-004

---

### DES-010: ブラウザフロントエンド GUI（`app/static/index.html`, `style.css`, `app.js`）
- シグネチャ（主要な JS 公開関数・責務）:
  - `initApp() -> void`: ポーリングループ（100ms 間隔の `fetch('/api/state')`）、キーボードイベントリスナー、HTML5 Audio SE プリロードを初期化
  - `renderState(state: AppStateJSON) -> void`: `ScreenState` に応じてタイトル画面・ヘルプモーダル・6分割戦闘画面（`UI.png` 準拠）を描画・更新
  - `handleKeyDown(event: KeyboardEvent) -> void`: 画面・フェーズに応じたキー入力処理（難易度選択、ターゲット切替の左右/番号キー、ヘルプ開閉、勝敗後の Enter 復帰。割り当て外キーは無視：AC-002-4, AC-003-3）
  - `playSeEvents(seEvents: string[]) -> void`: HTML5 `Audio` で WAV 効果音を再生
- 入力 / 出力:
  - 入力: `/api/state` JSON, `/api/video_feed` MJPEG ストリーム、ユーザーからのキーボード・クリック操作。
  - 出力: ブラウザ画面表示（6分割レイアウト）、SE 音声出力、`POST /api/*` リクエスト。
- 事前条件 / 事後条件:
  - 事前条件: モダンブラウザ（Chrome / Edge / Safari / Firefox）上で `http://127.0.0.1:<port>/` が開かれていること。
  - 事後条件: 戦闘画面では `UI.png` の6領域（手の見本のアイコン、認識結果のアイコン、ゲーム画面［敵・敵HP・タイマー・ヘルプ・設定］、カメラ映像、ダイアログ、自分のHP/MP/状態）をすべて表示し、カメラ異常時はエラーメッセージと再接続/終了案内を表示する（AC-004-1〜3）。
- 例外:
  - 通信断・API エラー時は画面上にエラーバナーを表示し、再試行を案内する。
- 担当者:
- 対応REQ: REQ-001, REQ-002, REQ-003, REQ-004, REQ-005, REQ-006, REQ-008, REQ-009, NFR-003, NFR-004

---

### DES-011: 起動時リソース検証・エントリポイント（`app/main.py`）
- シグネチャ:
  - `def validate_startup_resources(base_dir: Path) -> list[str]`
  - `def main(open_browser: bool = True, port: int = 8000) -> int`
- 入力 / 出力:
  - `validate_startup_resources`: `data/pose_templates.json`, `data/battle_data.json`, `data/assets/images/`, `data/assets/se/` の必須ファイル存在・読み込み可否をチェックし、不足・破損エラーメッセージのリストを返す（空リストなら正常）。
  - `main`: 終了コード（正常終了 `0`、起動時検証エラー等 `1`）。
- 事前条件 / 事後条件:
  - 事前条件: Python 3.10 以上で実行されること。
  - 事後条件: 必須リソースが欠損・破損している場合はエラーメッセージを明確に通知して安全に終了する（AC-001-3）。正常時は `AppHTTPServer` と `VisionWorker` を起動し、`KeyboardInterrupt` 等で確実に後始末する。
- 例外:
  - 捕捉されない例外でプロセスが異常終了しないよう、`main()` 最上位でエラーを捕捉しログ出力＋非0終了コードを返す。
- 担当者:
- 対応REQ: REQ-001, REQ-004, NFR-001, NFR-002, NFR-003

---

## 5. 画面の状態遷移

| 現在の状態 | イベント | 次の状態 | 備考 |
|------------|----------|----------|------|
| （起動前） | アプリ起動・リソース検証成功 | `TITLE` | ブラウザを開きタイトル画面表示（AC-001-1, AC-001-2） |
| （起動前） | アプリ起動・必須ファイル欠損/読込失敗 | （安全終了） | エラーメッセージを表示して終了（AC-001-3） |
| `TITLE` | 難易度変更操作（Easy / Normal / Hard） | `TITLE` | 選択難易度を更新・表示（AC-002-1）。無効キーは無視（AC-002-4） |
| `TITLE` | 「操作方法の確認（ヘルプ）」選択 | `HELP`（戻り先: `TITLE`） | 10種ポーズ一覧・キー操作説明を表示（AC-003-1） |
| `TITLE` | 「ゲーム開始」選択 | `BATTLE (PLAYER_TURN)` | 選択難易度（既定 Normal）で敵編成初期化・カメラ表示開始（AC-002-2, AC-002-3, AC-004-1） |
| `HELP` | 「閉じる／戻る」操作 | 遷移元の画面（`TITLE` または `BATTLE`） | 元の画面へ復帰（AC-003-2）。表示中のポーズ・無関係キーは無視（AC-003-3） |
| `BATTLE (任意フェーズ)` | ヘルプボタン押下 | `HELP`（戻り先: `BATTLE`） | 戦闘進行・タイマーを一時停止してヘルプ表示（AC-003-1, AC-003-3） |
| `BATTLE (任意フェーズ)` | カメラ未接続・切断検知 | `BATTLE (PAUSED_CAMERA_ERROR)` | エラー表示し進行一時停止。再接続成功で復帰、終了選択で `TITLE` へ（AC-004-3） |
| `BATTLE (PLAYER_TURN)` | 左右キー / 番号キー入力 | `BATTLE (PLAYER_TURN)` | 生存中の敵ターゲットを切替（AC-005-2, AC-008-3） |
| `BATTLE (PLAYER_TURN)` | 有効スキルポーズ3秒継続（MP充足） | `BATTLE (ENEMY_TURN)` / 次ウェーブ `PLAYER_TURN` / `BATTLE (VICTORY)` | スキル実行。全敵撃破かつ最終ウェーブなら `VICTORY`、次ウェーブがあれば敵出現、敵残存なら `ENEMY_TURN`（AC-005-1, AC-008-1） |
| `BATTLE (PLAYER_TURN)` | MP不足 / 3秒未満 / 無効ポーズ | `BATTLE (PLAYER_TURN)` | MP不足時はログ表示、その他は待機維持（AC-005-3〜5） |
| `BATTLE (ENEMY_TURN)` | 全生存敵の攻撃終了（プレイヤー HP > 0） | `BATTLE (PLAYER_TURN)` | 各攻撃は3秒連続一致または時間切れ時一致で回避成功、それ以外は被弾＋状態異常（AC-006-1〜3） |
| `BATTLE (ENEMY_TURN)` | プレイヤー HP <= 0（攻撃または毒等） | `BATTLE (DEFEAT)` | HPを0に更新し敗北メッセージ表示（AC-009-1） |
| `BATTLE (VICTORY / DEFEAT)` | ポーズ入力 | `BATTLE (VICTORY / DEFEAT)` | 戦闘行動を一切実行しない（AC-009-3） |
| `BATTLE (VICTORY / DEFEAT)` | 所定キー操作（Enter 等） | `TITLE` | タイトル画面へ復帰（AC-008-2, AC-009-2） |

---

## 6. エラー処理の方針

1. **起動時リソース検証エラー（AC-001-3）**
   - `app/main.py` の `validate_startup_resources()` で `data/pose_templates.json`、`data/battle_data.json`、必須画像・WAV 効果音、MediaPipe 初期化を事前チェックする。
   - 不足・破損が1つでもあれば、具体的なファイルパスと原因を標準エラー出力に表示し、終了コード `1` で安全に終了する（ブラウザサーバーを起動しない）。
2. **カメラ未接続・実行中切断（AC-004-3）**
   - `VisionWorker` はフレーム取得失敗が一定回数連続した場合に `is_camera_ok = False` とし、例外でスレッドを落とさず待機状態に移行する。
   - `GameController` は `is_camera_ok == False` の間、戦闘タイマーとポーズ受付を一時停止する。
   - ブラウザ GUI はエラーメッセージと「再接続（`POST /api/camera/retry`）」「タイトルへ戻る」ボタンを表示する。
3. **無効な入力・操作の無視（AC-002-4, AC-003-3, AC-005-3〜5, AC-009-3）**
   - 割り当て外キー、ヘルプ表示中・戦闘終了後のポーズ入力、3秒未満の通過ポーズ、自分ターン中の回避専用ポーズはすべてエラーとせず安全に無視する。
   - MP 不足時のみダイアログへ理由を表示し、ターンを消費せず再入力を待つ。
4. **OS 差異（Windows / macOS）への配慮（NFR-003）**
   - ファイルパスはすべて `pathlib.Path` を使用し、OS 固有のパス区切り文字をハードコードしない。
   - カメラ初期化（`cv2.VideoCapture`）は Windows / macOS の両環境で動作する標準バックエンド（必要に応じてフォールバック）を使用する。
   - ポート競合（`OSError: Address already in use`）時は別ポートへのフォールバックまたは明確なエラー案内を行う。

---

## 7. テスト方針

テスト実行コマンドは `AGENTS.md` に従い `python -m unittest discover -s tests -v` を使用する。テスト関数名および docstring には対応する `REQ` / `NFR` の ID を明記する。

### 7.1 単体テストの範囲（自動テスト・CI / ローカル実行可能）
1. **`tests/test_models.py`**（DES-001）
   - 各 Enum・dataclass の生成および `to_json_dict()` の JSON 変換テスト。
2. **`tests/test_vision.py`**（DES-002, DES-003 / REQ-005, REQ-006, NFR-005）
   - **認識精度テスト（NFR-005 / AC-NFR-005-1）**: `data/test_images/<pose_label>/` 配下の各ポーズ10枚の静止画を `PoseClassifier.classify_pose()` に通し、**各ポーズ10枚中9枚以上（90%以上）** で正しい `PoseLabel` が返ることを検証する。
     - **テスト画像の置き場所と正解の決め方**: `data/test_images/<pose_label>/01.jpg`〜`10.jpg` のようにフォルダ名（`PoseLabel.value`）を正解ラベルとする。チームメンバが実際のカメラ環境で撮影した画像を配置する。
   - **3秒継続判定テスト（REQ-005, REQ-006）**: `PoseHoldTracker.update(pose, now)` に仮想タイムスタンプを注入し、「2.9秒で別ポーズに変化→未確定（AC-005-3）」「3.0秒連続→確定（AC-005-1）」「手未検出（None）→リセット」を高速・決定論的に検証する。
   - **異常系**: 存在しないテンプレートパス、不正な画像配列で例外が送出されることを確認する。
3. **`tests/test_battle.py`**（DES-005〜DES-008 / REQ-002, REQ-005, REQ-006, REQ-008, REQ-009）
   - 難易度デフォルト（Normal）および Easy/Normal/Hard 別の敵編成選出（AC-002-1〜3）。
   - 7種スキルすべてのダメージ・回復・ガードフォーム（2ターン被ダメ半減）・力だめ（MP回復＋次ターン1.7倍）・MP不足時のターン非消費（AC-005-1〜5）。
   - 相手ターンの回避成功（3秒連続一致／時間切れ瞬間一致）と回避失敗（被弾・状態異常適用）（AC-006-1〜3）。
   - 複数ウェーブ進行・勝利判定・HP0敵の攻撃/ターゲット除外・敗北判定・終了後ポーズ無視（AC-008-1〜3, AC-009-1〜3）。
4. **`tests/test_web_server.py`・`tests/test_main.py`**（DES-009, DES-011 / REQ-001, REQ-003, REQ-004）
   - モック化した `VisionWorker` を用いて `GameController` および HTTP API（`/api/state`, `/api/difficulty`, `/api/screen`, `/api/battle/*`）の状態遷移・誤操作ガード（HELP 中・カメラ異常中・勝敗後）を検証する。
   - `validate_startup_resources()` で必須ファイル欠損時にエラーが返ることを検証する（AC-001-3）。

### 7.2 手動テストで確認すること（Windows / macOS 両環境）
- タイトル画面→難易度変更→ヘルプ開閉→戦闘開始→複数ウェーブ勝利／敗北→Enter でタイトル復帰の一連フロー（REQ-001〜009, NFR-003）。
- 実機カメラ接続時の MJPEG 映像表示、6分割レイアウト（`UI.png` との一致）、10fps 以上・遅延 0.5 秒以内の応答性および GUI がフリーズしないこと（NFR-004）。
- 戦闘中にカメラを外した（または別アプリで占有した）際のエラー表示・一時停止・再接続動作（AC-004-3）。
- ブラウザ上での各 SE（攻撃・回避・被弾・勝敗等）の正常再生。

---

## 8. 要求との対応表

| REQ / NFR | DES | 備考 |
|-----------|-----|------|
| REQ-001 | DES-001, DES-005, DES-009, DES-010, DES-011 | タイトル画面表示、選択肢提示、起動時必須リソース検証（AC-001-1〜3） |
| REQ-002 | DES-001, DES-005, DES-006, DES-009, DES-010 | Easy/Normal/Hard 難易度設定、デフォルト Normal、無効キー無視（AC-002-1〜4） |
| REQ-003 | DES-001, DES-009, DES-010 | タイトル・戦闘画面からのヘルプ表示、閉じる復帰、表示中の誤操作防止（AC-003-1〜3） |
| REQ-004 | DES-001, DES-004, DES-006, DES-009, DES-010, DES-011 | 6分割戦闘画面（`UI.png`）、MJPEG リアルタイムカメラ映像、カメラ異常時の一時停止・案内（AC-004-1〜3） |
| REQ-005 | DES-001, DES-002, DES-003, DES-004, DES-005, DES-006, DES-007, DES-009, DES-010 | 自分のターン7種スキル、3秒連続保持、ターゲット切替、MP不足・無効ポーズ処理（AC-005-1〜5） |
| REQ-006 | DES-001, DES-002, DES-003, DES-004, DES-005, DES-008, DES-009, DES-010 | 相手ターン10種ポーズ回避、3秒連続または時間切れ時一致、被弾・ガード半減・状態異常（AC-006-1〜3） |
| REQ-007 | （スコープ外） | `requirements.md` Q-009 により実装見送り（Won't）のため設計対象外 |
| REQ-008 | DES-001, DES-005, DES-006, DES-007, DES-008, DES-009, DES-010 | 複数ウェーブ連戦、HP0敵の除外、勝利メッセージ表示とキー操作によるタイトル復帰（AC-008-1〜3） |
| REQ-009 | DES-001, DES-007, DES-008, DES-009, DES-010 | プレイヤー HP0 による敗北判定、キー操作によるタイトル復帰、終了後のポーズ誤操作防止（AC-009-1〜3） |
| NFR-001 | DES-011 | Python 3.10 以上の実行環境（全モジュール共通） |
| NFR-002 | DES-009, DES-011 | 外部 Python ライブラリは OpenCV, NumPy, MediaPipe のみ（Web サーバーは標準ライブラリ `http.server` 使用。PyQt5→ブラウザ UI 変更は仕様更新要） |
| NFR-003 | DES-004, DES-009, DES-010, DES-011 | Windows / macOS 両対応（`pathlib.Path`、ブラウザ＋標準ライブラリ HTTP サーバー、HTML5 Audio） |
| NFR-004 | DES-002, DES-004, DES-009, DES-010 | `VisionWorker` の別スレッド実行＋MJPEG 配信＋100ms 状態更新により GUI 非フリーズ・10fps 以上・遅延 0.5 秒以内を確保 |
| NFR-005 | DES-002 | `PoseClassifier.classify_pose()` のステートレス設計により `data/test_images/` 各10枚で90%以上の精度を自動検証可能 |

---

## 9. 設計判断の記録

| 論点 | 採用案 | 却下案 | 理由 |
|------|--------|--------|------|
| モジュール分割（3人分担） | 5モジュール構成（`models`, `vision`, `battle`, `web_server`+`static/`, `main`） | 3モジュール構成（型・起動を混在） | 「画像認識」「戦闘ロジック」「GUI・サーバー」を1人1領域で独立開発・単体テストでき、境界の型契約を `models.py` に集約できるため |
| GUI 実装基盤（**仕様変更要**） | ブラウザアプリ（Python 標準ライブラリ `ThreadingHTTPServer` ＋ HTML / CSS / JS ＋ HTML5 Audio） | PyQt5 デスクトップアプリ（現行 `requirements.md` Q-012 / `AGENTS.md` 記載） | ユーザー要望によりブラウザアプリ構成を採用。標準ライブラリのみを使うことで新規外部 Python ライブラリの追加を回避できる。なお、`AGENTS.md`・`requirements.md`（Q-012, NFR-002）との差分は `change_requests.md` で正式に仕様更新する必要がある |
| Web サーバー・通信方式 | Python 標準ライブラリ `ThreadingHTTPServer` ＋ MJPEG（映像）＋ JSON REST API ポーリング（状態） | FastAPI / Flask + WebSocket | 許可ライブラリ外（FastAPI/Flask等）の追加を避けつつ、ローカル環境で 10fps 以上・遅延 0.5 秒以内（NFR-004）を十分に満たせるため |
| ポーズ分類と3秒継続判定の分離 | 単一フレーム分類（`PoseClassifier`）と時系列判定（`PoseHoldTracker`）を分離し、見本ベクトルは JSON（`data/pose_templates.json`）で保存 | 1クラスに統合 / `.npy` 保存 | NFR-005 の静止画精度テストと、時刻注入による3秒継続判定の高速単体テストを両立でき、JSON により見本データのレビュー・差分確認も容易なため |
| 戦闘マスタデータの管理 | 外部 JSON（`data/battle_data.json`）に外出しして起動時に検証・読み込み | コード内定数としてハードコード | スキル倍率・敵編成・防御制限時間・状態異常パラメータをコード変更なしでバランス調整でき、起動時検証（AC-001-3）とも整合するため |

---

## 10. 変更履歴

| バージョン | 日付 | 変更内容 |
|------------|------|----------|
| v0.1 | | 初版（テンプレート） |
| v0.2 | 2026-12-01 | 5モジュール構成（ブラウザアプリ版）、データ構造、公開インタフェース（DES-001〜011）、画面状態遷移、エラー処理、テスト方針、要求対応表、設計判断の記録を作成 |
