# 設計書: Victory Sign

- バージョン: v0.6
- 対応する要求仕様書: docs/specs/requirements.md v1.7
- 最終更新日: 2026-12-13

## 1. 全体構成（モジュール構成図）

本アプリケーションは、3人のチームでファイル競合なく並行開発できるよう、Python 側を **4つのモジュール**（共通データ型・画像認識・戦闘ロジック・Webアプリ統合）に分割し、UI は Python 標準ライブラリ製のローカル HTTP サーバから配信する **ブラウザアプリ** として構成する。

```mermaid
flowchart LR
    Cam["カメラデバイス (OpenCV)"] --> HR["app/hand_recognizer.py / カメラ取得・骨格抽出・ポーズ分類・2.5秒継続判定"]
    Templates["data/pose_templates.json (見本ベクトル)"] --> HR

    Monsters["data/enemy/assets/ (monsters.json, patterns.json)"] --> BE["app/battle_engine.py / データ読込・戦闘進行・ダメージ状態計算・勝敗判定"]
    Assets["data/hand_sign, enemy images, data/se, data/bgm"] --> BE

    HR -- "BGRフレーム / PoseResult / HoldState" --> WA["app/web_app.py / ローカルHTTPサーバ・ゲームループ・状態管理・遷移タイマー・BGM制御"]
    BE -- "BattleSnapshot / BattleActionResult / SEイベント" --> WA
    WA -- "スキル実行・待機完了・回避成否・ターゲット選択・戦闘開始" --> BE

    WA -- "MJPEG (/video_feed) / JSON (/api/state) / 静的アセット" --> UI["ブラウザUI (app/static: HTML, CSS, JS) / 6分割画面・専用ログ領域・キーボード・HTML5 Audio (SE/BGM)"]
    UI -- "操作コマンド (POST /api/command)" --> WA

    Models["app/models.py (共通データ型・列挙型・例外)"] -. "型定義を参照" .-> HR
    Models -. "型定義を参照" .-> BE
    Models -. "型定義を参照" .-> WA
```

### データの流れ（箇条書き）
1. **起動時検証**: `app/web_app.py` が `app/battle_engine.py`（`BattleDataLoader`）および `app/hand_recognizer.py`（`HandPoseClassifier`）を呼び出し、必須画像・音声（SE `.wav` 8種および BGM 8曲［`.mp3` 7曲 + `Victory.wav`］）・敵データ・見本ベクトルデータの読み込み可否を検証する。欠損・読込失敗時はエラー画面／メッセージを表示して安全に停止する（REQ-001）。
2. **カメラ認識ループ（バックグラウンドスレッド）**: `app/web_app.py` のワーカースレッド（`threading.Thread`）が `app/hand_recognizer.py` の同期 API を周期呼び出しし、カメラ映像（BGR `np.ndarray`）の取得、MediaPipe Hands による 21 点骨格抽出、見本ベクトルとのコサイン類似度分類、2.5 秒連続保持判定を行う（REQ-004, REQ-005, REQ-006, NFR-004）。
3. **戦闘進行（サーバ主導）**: `app/web_app.py` の `GameSessionController` が画面状態（タイトル／タイトル設定／戦闘／ヘルプ／戦闘設定／勝敗等）、5 秒回避タイマー、戦闘遷移待機タイマー（主人公行動後 2.0 秒、敵攻撃宣言後 1.5 秒、非攻撃技宣言後 1.0 秒）、および BGM ON/OFF・`current_bgm` を管理し、確定したポーズやキーボード操作・タイマー満了を `app/battle_engine.py` に渡して戦闘状態を更新する（REQ-001, REQ-002, REQ-004, REQ-005, REQ-006, REQ-008, REQ-009）。
4. **ブラウザ表示・操作**: `app/web_app.py` の `ThreadingHTTPServer` が映像（MJPEG `/video_feed`）と画面・戦闘状態 JSON（`GET /api/state`）、および画像・SE・BGM 静的アセットを配信し、ブラウザ（`app/static/`）が 6 分割戦闘画面（HP/MP 領域直上に常時表示・スクロール可能な専用ダイアログ領域を配置）・タイトル画面・モーダル（ヘルプ／設定）の描画および HTML5 Audio による SE 再生・BGM ループ再生を行う。ユーザー操作は `POST /api/command` でサーバへ送信する（REQ-001〜REQ-006, REQ-008, REQ-009）。

## 2. モジュールと責務

| モジュール（ファイル） | 責務 | 担当者 | 依存してよいもの |
|------------------------|------|--------|------------------|
| `app/models.py` | 全モジュール間で共有する列挙型・定数・データクラス（ポーズID、難易度、認識結果、戦闘状態、待機フェーズ、画面状態、SEイベント等）・独自例外の定義。設計確定後は原則変更しない共通契約とする。 | 井居 | Python 標準ライブラリ（`dataclasses`, `enum`, `typing`, `pathlib`） |
| `app/hand_recognizer.py` | OpenCV によるカメラ開閉・フレーム取得、MediaPipe Hands による 21 点 3D 関節座標抽出、座標正規化、`data/pose_templates.json` とのコサイン類似度＋しきい値による 10 種ポーズ分類、および 2.5 秒連続保持判定。UI・スレッド非依存の同期 API を提供する。 | 井居 | `app/models.py`, `cv2`, `numpy`, `mediapipe`, Python 標準ライブラリ（`json`, `math`, `pathlib`, `time`） |
| `app/battle_engine.py` | 敵マスタ（`monsters.json`）・出現パターン（`patterns.json`）の読込、必須アセット（SE 8種・BGM 8曲含む）存在検証、難易度別ウェーブ編成、7 種スキルと 17 種敵の行動（非攻撃技の宣言・適用の 2 段階分離含む）・ダメージ・命中・Fast Sign Bonus・状態変化・毒・特殊効果計算、ターン進行、ウェーブ遷移、勝敗判定。UI・カメラ非依存。 | 金子 | `app/models.py`, Python 標準ライブラリ（`copy`, `json`, `math`, `pathlib`, `random`） |
| `app/web_app.py`（および静的フロントエンド `app/static/index.html`, `style.css`, `app.js`） | Python 標準ライブラリ `ThreadingHTTPServer` によるローカル Web サーバ起動・既定ブラウザ起動、バックグラウンド `threading.Thread` でのカメラ・認識ループ、画面状態遷移（タイトル設定含む）、5 秒回避タイマー・遷移待機タイマー（2.0s/1.5s/1.0s）、BGM ON/OFF・`current_bgm` 制御、MJPEG 映像配信、REST API・アセット配信（BGM `.mp3` / `.wav` および Range 配信含む）、ブラウザ側 6 分割 GUI（専用ダイアログ領域配置）描画・キーボード入力・HTML5 Audio による SE 再生および BGM ループ再生。 | 金 | `app/models.py`, `app/hand_recognizer.py`, `app/battle_engine.py`, `cv2`（JPEG エンコードのみ）, Python 標準ライブラリ（`http.server`, `json`, `pathlib`, `threading`, `time`, `urllib.parse`, `webbrowser`） |

> **3人分担の目安**: 「認識担当（`hand_recognizer.py`）」「戦闘担当（`battle_engine.py`）」「Web/UI 担当（`web_app.py` + `app/static/`）」の 3 領域に分割し、`app/models.py` の変更窓口は 3 人のいずれか（推奨: 戦闘担当または合意制）に割り当てる。

## 3. データ構造

### 3.1 画像の表現・座標系・特徴量ベクトル
- **カメラ映像・テスト画像（フレーム）**:
  - 型: `numpy.ndarray`
  - 色空間: **BGR**（OpenCV 標準）
  - 形状: `(height, width, 3)`（`height > 0`, `width > 0`）
  - データ型: `np.uint8`（値域 `0〜255`）
  - 備考: MediaPipe Hands へ渡す直前に `hand_recognizer.py` 内部で `cv2.cvtColor(..., cv2.COLOR_BGR2RGB)` により RGB 変換する。Web 配信時は `web_app.py` で JPEG バイト列（`bytes`）へエンコードし MJPEG 配信する。
- **21 点 3D 関節座標（`HandLandmarks`）**:
  - 型: `numpy.ndarray`, shape `(21, 3)`, `dtype=np.float32`
  - 座標系: MediaPipe Hands の正規化画像座標（`x`: 左 0.0〜右 1.0、`y`: 上 0.0〜下 1.0、`z`: 手首を基準とした相対深度、カメラに近いほど負）
- **正規化特徴量ベクトル**:
  - 型: `numpy.ndarray`, shape `(63,)`, `dtype=np.float32`（L2 ノルム = 1.0 に単位ベクトル化）
  - 正規化手順:
    1. 点 0（手首）を原点とする平行移動（`coords - coords[0]`）。
    2. 手首（点 0）〜中指付け根（点 9）のユークリッド距離（0 除算防止のため `eps = 1e-6`）で除算し、カメラ距離・手の大きさによるスケール差を除去。
    3. 左右の手の差異を吸収するため、左手検出時（または照合時に元ベクトルと `x` 軸反転ベクトルの双方）を比較し、高い類似度を採用する。
    4. 21 点 × 3 座標を 63 次元ベクトルへ平坦化し、L2 正規化する。

### 3.2 10 種ハンドサイン ID・アセット・スキル対応表
| `PoseId`（列挙値） | 日本語名（requirements.md） | 見本・認識アイコン画像 | 自分ターン対応スキル（`SkillId`） | 相手ターン回避 |
|--------------------|----------------------------|------------------------|-----------------------------------|----------------|
| `peace` | `vサイン` | `data/hand_sign/hand_peace.jpg` | `itto_ryodan`（一刀両断 / MP 0） | 対象 |
| `punch` | `グーパンチ` | `data/hand_sign/hand_punch.jpg` | `seiken_zuki`（正拳突き / MP 0） | 対象 |
| `gun` | `右向き指差し` | `data/hand_sign/hand_gun.jpg` | `magic_shot`（マジックショット / MP 15） | 対象 |
| `heart` | `人差し指と親指を交差` | `data/hand_sign/hand_heart.jpg` | `love_and_peace`（ラブアンドピース / MP 30） | 対象 |
| `guard` | `手（パー）` | `data/hand_sign/hand_guard.jpg` | `guard_form`（ガードフォーム / MP 10） | 対象 |
| `phone` | `電話して` | `data/hand_sign/hand_phone.jpg` | `charge_power`（力だめ / MP 0） | 対象 |
| `smash` | `閲覧者に向いた人差し指` | `data/hand_sign/hand_smash.jpg` | `hero_smash`（必殺技 ヒーロースマッシュ / MP 90） | 対象 |
| `good` | `+1` | `data/hand_sign/hand_good.jpg` | なし（回避専用） | 対象 |
| `ok` | `okサイン` | `data/hand_sign/hand_ok.jpg` | なし（回避専用） | 対象 |
| `point` | `上向き指差し_1` | `data/hand_sign/hand_point.jpg` | なし（回避専用） | 対象 |

### 3.3 認識結果・継続判定の形式（`app/models.py`）
```python
@dataclass(frozen=True)
class PoseResult:
    pose_id: PoseId | None          # 登録ポーズ該当なし・手未検出時は None
    similarity: float               # 最大コサイン類似度（0.0〜1.0、未検出時は 0.0）
    hand_detected: bool             # 手の骨格を検出できたか
    landmarks: np.ndarray | None    # shape (21, 3), float32（未検出時は None）

@dataclass(frozen=True)
class HoldState:
    current_pose: PoseId | None     # 現在継続中のポーズ
    elapsed_seconds: float          # 同一ポーズの連続継続秒数（0.0〜）
    required_seconds: float         # 確定に必要な秒数（デフォルト 2.5）
    confirmed_pose: PoseId | None   # 確定した瞬間にセットされるポーズ（未確定時は None）
```

### 3.4 外部データファイル形式
1. **見本ベクトルデータ（`data/pose_templates.json`）**:
   ```json
   {
     "version": "1.0",
     "similarity_threshold": 0.85,
     "top_k": 3,
     "templates": {
       "peace": [[0.0, 0.0, 0.0, "...63 floats..."]],
       "punch": [[0.0, 0.0, 0.0, "...63 floats..."]]
     }
   }
   ```
2. **敵マスタ（`data/enemy/assets/monsters.json`・既存ファイルを利用）**:
   - 各要素は `id`, `name`, `hp`, `maxHp`, `atk`, `def`, `spd`, `skills`（`name`, `rate`, `powerRate`, `description`, 任意の `condition`）, `image`（`data/enemy/assets/` からの相対パス）, 任意の `special` を持つ。
   - 技の特殊効果（状態異常・回復・召喚・自傷・連続攻撃・反射など）は `battle_engine.py` 内のスキル効果ハンドラにマッピングする。
3. **出現パターン（`data/enemy/assets/patterns.json`・新規作成）**:
   - `docs/specs/game/pattern.md` の内容を構造化した JSON。
   ```json
   {
     "easy": [
       {"pattern_id": "easy_1", "waves": [["slime_01", "slime_01"], ["mummy_03"], ["slime_01", "mummy_03", "slime_01"]]}
     ],
     "normal": [ "..." ],
     "hard": [ "..." ]
   }
   ```
4. **効果音アセット（`data/se/*.wav`・8 種）**:
   - `attack.wav`, `skill.wav`, `heal.wav`, `buff.wav`, `dodge_success.wav`, `damage.wav`, `defeat.wav`, `select.wav`（`victory.wav` は CR-006 により BGM へ移行）
5. **BGM アセット（`data/bgm/*.mp3` および `data/bgm/Victory.wav`・8 曲・全曲ループ再生）**:
   - タイトル画面: `BGM_Title.mp3`
   - 通常戦闘（Wave 1, 2）: `BGM_Battle_Easy.mp3`, `BGM_Battle_Normal.mp3`, `BGM_Battle_Hard.mp3`
   - ボス戦（Wave 3）: `BGM_Boss_Easy.mp3`, `BGM_Boss_Normal.mp3`, `BGM_Boss_Hard.mp3`
   - 勝利画面（`RESULT_WIN`）: `Victory.wav`（大文字 `V`）

### 3.5 戦闘状態・スナップショットの形式（`app/models.py`）
- `StatusEffect(status_type: StatusType, remaining_turns: int)`
  - `StatusType`: `ATK_UP`, `DEF_UP`, `SPD_UP`, `ATK_DOWN`, `DEF_DOWN`, `SPD_DOWN`, `POISON`
- `PlayerState`: `hp: int` (初期30/最大30), `max_hp: int`, `mp: int` (初期0/最大100), `max_mp: int`, `atk: int` (15), `def_: int` (5), `spd: int` (25), `statuses: list[StatusEffect]`, `is_charged: bool`（力だめフラグ）
- `EnemyState`: `instance_id: str`, `monster_id: str`, `name: str`, `image_path: str`, `hp: int`, `max_hp: int`, `atk: int`, `def_: int`, `spd: int`, `statuses: list[StatusEffect]`, `is_charged: bool`, `endure_used: bool`（大魔王のHP1耐え消費済みフラグ）, `alive: bool`
- `DodgePrompt`: `enemy_instance_id: str`, `enemy_name: str`, `skill_name: str`, `target_pose: PoseId`, `time_limit_seconds: float` (5.0), `remaining_seconds: float`, `hit_index: int` (通常1、大魔王3連撃時 1〜3), `total_hits: int`
- `BattleSnapshot`: `difficulty: Difficulty`, `wave_index: int` (1始まり), `total_waves: int`, `phase: GamePhase`, `player: PlayerState`, `enemies: list[EnemyState]`, `selected_target_index: int`, `dodge_prompt: DodgePrompt | None`, `logs: list[str]`, `sound_events: list[str]`

## 4. 公開インタフェース

### DES-001: 共通データ型・列挙型・例外定義（`app/models.py`）
- シグネチャ:
  - `class PoseId(str, Enum)`: `PEACE`, `PUNCH`, `GUN`, `HEART`, `GUARD`, `PHONE`, `SMASH`, `GOOD`, `OK`, `POINT`
  - `class Difficulty(str, Enum)`: `EASY = "easy"`, `NORMAL = "normal"`, `HARD = "hard"`
  - `class SkillId(str, Enum)`: `ITTO_RYODAN`, `SEIKEN_ZUKI`, `MAGIC_SHOT`, `LOVE_AND_PEACE`, `GUARD_FORM`, `CHARGE_POWER`, `HERO_SMASH`
  - `class StatusType(str, Enum)`: `ATK_UP`, `DEF_UP`, `SPD_UP`, `ATK_DOWN`, `DEF_DOWN`, `SPD_DOWN`, `POISON`
  - `class GamePhase(str, Enum)`: `PLAYER_TURN`, `PLAYER_ACTION_WAIT`, `ENEMY_TURN_PREPARE`, `ENEMY_ATTACK_ANNOUNCE`, `ENEMY_DODGE`, `ENEMY_ACTION_WAIT`, `WIN`, `LOSE`
  - `class ScreenState(str, Enum)`: `STARTUP_ERROR`, `TITLE`, `TITLE_HELP`, `TITLE_SETTINGS`, `BATTLE`, `BATTLE_HELP`, `BATTLE_SETTINGS`, `BATTLE_CAMERA_ERROR`, `RESULT_WIN`, `RESULT_LOSE`
  - `SKILL_POSE_MAP: dict[PoseId, SkillId]`（7 種スキルポーズとスキルの対応辞書）
  - `ALL_DODGE_POSES: tuple[PoseId, ...]`（10 種すべてのポーズ）
  - データクラス: `PoseResult`, `HoldState`（`required_seconds: float = 2.5`）, `StatusEffect`, `PlayerState`（`spd: int = 25`）, `EnemyState`, `DodgePrompt`, `BattleActionResult`, `BattleSnapshot`
  - 例外階層: `class AppError(Exception)`, `class AssetLoadError(AppError)`, `class CameraError(AppError)`, `class InvalidCommandError(AppError)`
- 入力 / 出力:
  - 各データクラスはコンストラクタ引数として型付きフィールドを受け取り、`BattleSnapshot.to_dict() -> dict[str, Any]` で JSON シリアライズ可能な辞書を返す。
- 事前条件 / 事後条件:
  - 事前条件: `hp >= 0`, `mp >= 0`, `remaining_turns >= 0`。
  - 事後条件: すべてのモジュールが共通の型定義・列挙値を参照し、辞書キー名の食い違いを生じさせない。
- 例外: なし（例外クラス自体の定義を提供）。
- 担当者: 井居
- 対応REQ: REQ-001, REQ-002, REQ-004, REQ-005, REQ-006, REQ-008, REQ-009, NFR-001, NFR-002

### DES-002: `CameraCapture`（`app/hand_recognizer.py`）
- シグネチャ:
  - `CameraCapture(device_index: int = 0, width: int = 640, height: int = 480, mirror: bool = True)`
  - `open() -> None`
  - `read_frame() -> np.ndarray`
  - `is_opened() -> bool`
  - `release() -> None`
- 入力 / 出力:
  - 入力: カメラデバイス番号（デフォルト `0`）、解像度幅・高さ、左右反転フラグ `mirror`（画面表示の直感性のためデフォルト `True`）。
  - 出力: `read_frame()` は BGR 形式・`np.uint8`・shape `(H, W, 3)` の `np.ndarray` を返す。
- 事前条件 / 事後条件:
  - 事前条件: `read_frame()` 呼び出し前に `open()` が成功していること。
  - 事後条件: `release()` 呼び出し後、`is_opened()` は `False` となり OS のカメラリソースが解放される。Windows / macOS 両方で動作するよう OS ごとのバックエンド失敗時は標準バックエンドへフォールバックする。
- 例外:
  - `CameraError`: カメラ未接続・権限拒否によりオープンできない場合、または `read_frame()` でフレーム取得に失敗（切断等）した場合。
- 担当者: 井居
- 対応REQ: REQ-004, NFR-002, NFR-003, NFR-004

### DES-003: `HandPoseClassifier`（`app/hand_recognizer.py`）
- シグネチャ:
  - `HandPoseClassifier(template_path: Path, min_detection_confidence: float = 0.5, similarity_threshold: float | None = None)`
  - `extract_landmarks(image_bgr: np.ndarray) -> np.ndarray | None`
  - `normalize_landmarks(landmarks: np.ndarray, flip_x: bool = False) -> np.ndarray`
  - `classify_frame(image_bgr: np.ndarray) -> PoseResult`
  - `close() -> None`
- 入力 / 出力:
  - 入力:
    - `template_path`: `data/pose_templates.json` のパス。
    - `image_bgr`: OpenCV BGR 形式、`dtype=np.uint8`、shape `(H, W, 3)` の静止画像またはカメラフレーム。
  - 出力:
    - `extract_landmarks`: shape `(21, 3)`, `dtype=np.float32` の関節座標配列。手未検出時は `None`。
    - `normalize_landmarks`: shape `(63,)`, `dtype=np.float32` の単位特徴量ベクトル。
    - `classify_frame`: `PoseResult`（`pose_id`: 10 種のいずれか、しきい値未満または手未検出時は `None`、`similarity`: 最大類似度、`hand_detected`: 真偽値、`landmarks`）。
- 事前条件 / 事後条件:
  - 事前条件: `image_bgr` は 3 チャンネル `uint8` 配列で空でないこと。`template_path` に 10 種すべての見本ベクトルが含まれること。
  - 事後条件: 同一の静止画像を入力した場合に決定論的に同じ `PoseResult` を返す（`data/test_images/` を用いた NFR-005 の自動精度検証が可能）。カメラフレームでも静止画像でも同じ分類ロジックを使用する。
- 例外:
  - `AssetLoadError`: 見本ファイル不在、JSON 構文エラー、10 種ポーズの欠損、または MediaPipe Hands 初期化失敗時。
  - `ValueError`: `image_bgr` が `None` または shape `(H, W, 3)` / `dtype=uint8` に適合しない場合。
- 担当者: 井居
- 対応REQ: REQ-001, REQ-004, REQ-005, REQ-006, NFR-002, NFR-004, NFR-005

### DES-004: `PoseHoldTracker`（`app/hand_recognizer.py`）
- シグネチャ:
  - `PoseHoldTracker(hold_seconds: float = 2.5)`
  - `update(pose_id: PoseId | None, timestamp: float) -> HoldState`
  - `reset() -> None`
  - `get_state() -> HoldState`
- 入力 / 出力:
  - 入力: 現在の認識ポーズ `pose_id`（未検出時は `None`）、単調増加時刻 `timestamp`（秒、テスト時は任意数値を注入可能）。
  - 出力: `HoldState`（現在継続中のポーズ、経過秒数、必要秒数、確定ポーズ）。
- 事前条件 / 事後条件:
  - 事前条件: `hold_seconds > 0.0`、`timestamp` は前回呼び出し以上。
  - 事後条件:
    - 同じ `pose_id`（非 `None`）が `hold_seconds`（2.5 秒）以上連続して渡された時点で `confirmed_pose == pose_id` を返す。
    - `pose_id` が `None` または前回と異なる値になった瞬間、`elapsed_seconds = 0.0`, `confirmed_pose = None` にリセットされる（AC-005-3 の通過ポーズ誤実行防止）。
    - `reset()` 後は全状態が初期状態に戻る。
- 例外:
  - `ValueError`: `hold_seconds <= 0` の場合。
- 担当者: 井居
- 対応REQ: REQ-005, REQ-006

### DES-005: `BattleDataLoader`（`app/battle_engine.py`）
- シグネチャ:
  - `BattleDataLoader(data_dir: Path)`
  - `validate_required_assets() -> list[Path]`
  - `load_monsters() -> dict[str, dict[str, Any]]`
  - `load_patterns() -> dict[Difficulty, list[list[list[str]]]]`
  - 定数: `REQUIRED_SE_FILES: tuple[str, ...]`（`attack.wav`, `skill.wav`, `heal.wav`, `buff.wav`, `dodge_success.wav`, `damage.wav`, `defeat.wav`, `select.wav` の 8 種）、`REQUIRED_BGM_FILES: tuple[str, ...]`（`BGM_Title.mp3`, `BGM_Battle_Easy.mp3`, `BGM_Battle_Normal.mp3`, `BGM_Battle_Hard.mp3`, `BGM_Boss_Easy.mp3`, `BGM_Boss_Normal.mp3`, `BGM_Boss_Hard.mp3`, `Victory.wav` の 8 種）
- 入力 / 出力:
  - 入力: リポジトリの `data/` ルートディレクトリパス（`pathlib.Path` により Windows / macOS 両対応）。
  - 出力:
    - `validate_required_assets()`: 検証済み必須ファイル（`monsters.json`, `patterns.json`, `pose_templates.json`, 敵画像 17 種, ハンドサイン画像 10 種, 必須 SE `.wav` 8 種, 必須 BGM 8 種［`.mp3` 7 種 + `Victory.wav`］［計 46 ファイル］）のパス一覧。
    - `load_monsters()`: `monster_id` をキーとした敵マスタ辞書。
    - `load_patterns()`: `Difficulty` ごとの出現パターン候補リスト（各パターンは 3 ウェーブ分の `monster_id` リスト）。
- 事前条件 / 事後条件:
  - 事前条件: `data_dir` が `Path` オブジェクトであること。
  - 事後条件: 欠損ファイル・破損 JSON・未定義モンスター参照がないことが保証されたデータのみを返す。
- 例外:
  - `AssetLoadError`: 必須画像・音声（SE / BGM）・JSON・見本ファイルのいずれかが存在しない、読み込めない、またはスキーマ不正（存在しない `monster_id` の参照等）の場合。欠損ファイルパスをメッセージに含める（AC-001-3）。
- 担当者: 金子
- 対応REQ: REQ-001, REQ-002, NFR-003

### DES-006: `BattleEngine` — 戦闘初期化・難易度適用・ターゲット制御（`app/battle_engine.py`）
- シグネチャ:
  - `BattleEngine(monsters: dict[str, dict[str, Any]], patterns: dict[Difficulty, list[list[list[str]]]], rng: random.Random | None = None)`
  - `start_battle(difficulty: Difficulty = Difficulty.NORMAL) -> BattleSnapshot`
  - `select_target_relative(delta: int) -> BattleSnapshot`
  - `select_target_index(index: int) -> BattleSnapshot`
  - `get_snapshot() -> BattleSnapshot`
- 入力 / 出力:
  - 入力: 敵マスタ辞書、難易度別パターン辞書、乱数生成器（単体テスト用にシード固定 `random.Random` を注入可能）、難易度（デフォルト `Difficulty.NORMAL`）、ターゲット移動量（`-1` / `+1`）または番号（`0` 始まり）。
  - 出力: 最新の `BattleSnapshot`。
- 事前条件 / 事後条件:
  - 事前条件: `monsters`・`patterns` は `BattleDataLoader` で検証済みであること。
  - 事後条件:
    - `start_battle()` 後、選択された難易度の出現パターンから 1 つをランダム選出し、主人公を `HP=30, MP=10`（初期 MP 0 ＋ 1 ターン目開始時回復 +10、上限 100）、`ATK=15, DEF=5, SPD=25`（`PLAYER_BASE_SPD = 25`）、状態変化なし・力だめなしで初期化、Wave 1 の敵を生成し `phase = GamePhase.PLAYER_TURN` とする（REQ-002, REQ-004, `flow.md`）。
    - `select_target_*` は生存（`alive == True`）している敵のみを選択対象とし、すでに HP 0 になった敵は選択不可とする（AC-008-3）。
- 例外:
  - `ValueError`: 未定義の `Difficulty` が渡された場合。
- 担当者: 金子
- 対応REQ: REQ-002, REQ-004, REQ-005, REQ-008

### DES-007: `BattleEngine` — 主人公ターン行動実行・状態計算（`app/battle_engine.py`）
- シグネチャ:
  - `execute_player_pose(pose_id: PoseId) -> BattleActionResult`
  - `complete_player_action_wait() -> BattleActionResult`
  - `calculate_damage(power: float, target_def: float, is_critical: bool = False) -> int`（計算ヘルパ）
  - `calculate_hit_rate(acc: float, attacker_spd: float, target_spd: float) -> float`（計算ヘルパ）
- 入力 / 出力:
  - 入力: `execute_player_pose` には 2.5 秒連続認識で確定した `pose_id`。
  - 出力: `BattleActionResult`（`accepted: bool`, `reason: str`, `logs: list[str]`, `sound_events: list[str]`, `snapshot: BattleSnapshot`）。
- 事前条件 / 事後条件:
  - 事前条件: 戦闘が開始済みであること。`complete_player_action_wait()` は `phase == GamePhase.PLAYER_ACTION_WAIT` であること。
  - 事後条件:
    - `phase != GamePhase.PLAYER_TURN`（遷移待機中・勝敗確定後・敵ターン中）の場合は `execute_player_pose()` で行動を実行せず `accepted = False` を返す（AC-005-3, AC-009-3）。
    - `pose_id` が 7 種スキル以外（回避専用ポーズ `good`, `ok`, `point`）の場合は行動を実行せず `accepted = False` でターンを維持する（AC-005-5）。
    - MP 不足の場合はターンを消費せず、`accepted = False` と「MPが足りません」等のダイアログメッセージを設定して再入力待ちを維持する（AC-005-4）。
    - 有効なスキル実行時は MP 消費・命中判定（一刀両断 `acc = 1.0`、正拳突き `acc = 0.75`、マジックショット `acc = 1.1`）・クリティカル判定（マジックショット 10% で威力 3 倍）・力だめ適用（攻撃技のみ威力 1.8 倍＆フラグ解除）・ダメージ適用（`min(99, floor(a^2 / (a + DEF)))`、大魔王の HP 1 一度耐え反映）・回復/毒解除/バフ付与・行動後毒ダメージ（最大 HP の 15%）を適用し、行動結果のウィンドウメッセージを出力して `phase = GamePhase.PLAYER_ACTION_WAIT` へ遷移する（AC-005-1, AC-005-2）。
    - 行動結果メッセージ表示から 2.0 秒経過後に呼び出される `complete_player_action_wait()` で、主人公 HP <= 0 なら `GamePhase.LOSE`（AC-009-1、`sound_events` に `"defeat"` を出力）、敵が全滅していれば次ウェーブ生成（主人公の HP・MP・状態変化・力だめを引き継ぎ、敵ターンを経ない遷移でもターン開始時 MP +10 回復［上限 100］して `PLAYER_TURN`）または最終ウェーブなら `GamePhase.WIN`（AC-008-1、勝利音は BGM `Victory.wav` へ一本化するため共通処理 `_handle_wave_cleared()` で `sound_events` に `"victory"` を含めない）、生存敵が残っていれば `GamePhase.ENEMY_TURN_PREPARE` へ遷移する。
- 例外: なし（不正入力・MP 不足・フェーズ不一致は例外ではなく `BattleActionResult(accepted=False, ...)` として扱う）。
- 担当者: 金子
- 対応REQ: REQ-005, REQ-008, REQ-009

### DES-008: `BattleEngine` — 敵ターン進行・回避判定・ラウンド終了（`app/battle_engine.py`）
- シグネチャ:
  - `prepare_next_enemy_action() -> BattleActionResult`
  - `begin_enemy_dodge() -> BattleActionResult`
  - `resolve_enemy_dodge(is_dodged: bool, fast_dodge: bool = False) -> BattleActionResult`
  - `resolve_enemy_non_attack_action() -> BattleActionResult`
- 入力 / 出力:
  - 入力: `resolve_enemy_dodge` には回避成否 `is_dodged: bool`（2.5 秒連続一致または時間切れ瞬間一致で `True`、それ以外は `False`）および Fast Sign Bonus 判定用フラグ `fast_dodge: bool = False`（制限時間 > 0 での連続一致による回避成功時 `True`、0 秒時点一致または失敗時 `False`）。
  - 出力: `BattleActionResult`（ログ、SE イベント、更新後の `BattleSnapshot`。`begin_enemy_dodge()` 後は `snapshot.dodge_prompt` に見本ポーズと制限時間 5.0 秒が格納される）。
- 事前条件 / 事後条件:
  - 事前条件: `prepare_next_enemy_action()` は `phase == GamePhase.ENEMY_TURN_PREPARE`、`begin_enemy_dodge()` は `phase == GamePhase.ENEMY_ATTACK_ANNOUNCE`、`resolve_enemy_dodge()` は `phase == GamePhase.ENEMY_DODGE`、`resolve_enemy_non_attack_action()` は `phase == GamePhase.ENEMY_ACTION_WAIT` であること。
  - 事後条件:
    - 生存敵の先頭から未行動の 1 体を選び、技を抽選する（HP 0 の敵はスキップ: AC-008-3。大魔王 HP 1 時は「終末世界、独り。」を 100% 選択、魔族召喚の上限超過時は再抽選）。
    - **非攻撃技**（守りがため、力だめ、力の歌、守りの歌、風の歌、祝福の歌、魔族召喚、無の境地）は 2 段階に分離して処理する：
      1. 第 1 段階（`prepare_next_enemy_action()`）: 行動宣言のウィンドウメッセージのみ出力し、効果・SE は未適用のまま `phase = GamePhase.ENEMY_ACTION_WAIT` に遷移する。
      2. 第 2 段階（1.0 秒後に呼ばれる `resolve_enemy_non_attack_action()`）: 効果音（SE）と効果（バフ・回復・召喚・バフ解除等）および行動後毒ダメージ・ラウンド終了処理を適用し、次敵（`ENEMY_TURN_PREPARE`）または主人公ターン（`PLAYER_TURN` / 次 Wave / `WIN` / `LOSE`）へ遷移する（AC-006-4）。
    - **攻撃技**も宣言と回避開始を分離して処理する：
      1. `prepare_next_enemy_action()` で攻撃宣言のウィンドウメッセージを出力し、`dodge_prompt = None` のまま `phase = GamePhase.ENEMY_ATTACK_ANNOUNCE` に遷移する。
      2. 1.5 秒後に呼ばれる `begin_enemy_dodge()` で 10 種ポーズからランダムに 1 つ選んで `DodgePrompt`（制限時間 5.0 秒）を生成し、`phase = GamePhase.ENEMY_DODGE` にする（AC-006-1）。
      3. 大魔王「終末世界、独り。」（3 連撃）は最初の 1 撃目前のみ `ENEMY_ATTACK_ANNOUNCE`（1.5 秒待機）を経由し、1・2 撃目の `resolve_enemy_dodge()` 後は 1.5 秒待機を挟まず直ちに次撃の `DodgePrompt`（`hit_index = 2, 3`）で `phase = GamePhase.ENEMY_DODGE` へ連続遷移し、3 撃目解決後に他敵への余波を処理する。
    - `resolve_enemy_dodge(True, fast_dodge)` はダメージ 0・追加効果なし（ゾンビウイルスの外れ時自毒・メデューサ蛇の目の外れ時自爆・狂人サイコの衝動の余波など仕様固有の非命中時処理は `status.md` 通り適用）とし、回避成功ログ・SE を返す（AC-006-2）。さらに `fast_dodge == True` のときは "Fast Sign Bonus" として主人公の HP を +1（上限 30）・MP を +2（上限 100）回復し、ボーナス回復ログを出力する（`fast_dodge == False` 時は対象外）。
    - `resolve_enemy_dodge(False)` は主人公へのダメージ計算（DEF・状態変化反映）と追加効果（毒・デバフ・吸血回復・全回復等）を適用し、ログ・SE を返す（AC-006-3）。
    - 各敵の行動完了時に敵自身の毒ダメージと主人公 HP <= 0 敗北判定（AC-009-1）を行い、全敵の行動完了後にラウンド終了処理（全生存キャラの状態変化残りターン -1、0 で解除）→ 敵全滅判定（ウェーブ遷移 / 勝利: AC-008-1、敵ターン中の自滅・反射等による最終ウェーブ勝利でも共通処理 `_handle_wave_cleared()` により `sound_events` に `"victory"` を含めない）→ 主人公ターン開始処理（MP +10 上限 100、`PLAYER_TURN`）へ進める。
- 例外: なし（フェーズ不一致時は `accepted = False` を返す）。
- 担当者: 金子
- 対応REQ: REQ-006, REQ-008, REQ-009

### DES-009: `GameSessionController`（`app/web_app.py`）
- シグネチャ:
  - `GameSessionController(data_dir: Path, camera: CameraCapture | None = None, classifier: HandPoseClassifier | None = None, tracker: PoseHoldTracker | None = None, engine: BattleEngine | None = None)`
  - `startup() -> bool`
  - `start_background_loop() -> None`
  - `stop() -> None`
  - `process_frame(frame_bgr: np.ndarray, now: float) -> dict[str, Any]`
  - `handle_command(command: str, payload: dict[str, Any] | None = None) -> dict[str, Any]`
  - `get_state() -> dict[str, Any]`
  - `get_latest_jpeg() -> bytes | None`
- 入力 / 出力:
  - 入力: `data_dir`、各依存コンポーネント（テスト時はモック注入可能、デフォルト `PoseHoldTracker(hold_seconds=2.5)`）、`process_frame` に BGR フレーム（`np.ndarray`, `uint8`, shape `(H, W, 3)`）と時刻 `now`、`handle_command` にコマンド文字列（`set_difficulty`, `start_game`, `open_help`, `close_help`, `open_settings`, `close_settings`, `toggle_mute`, `toggle_bgm`, `select_target`, `retry_camera`, `return_title`）とパラメータ辞書。
  - 出力: `get_state()` / `handle_command()` はブラウザ描画用の状態辞書（`screen`, `difficulty`, `muted`, `bgm_enabled`, `current_bgm`, `error_message`, `recognized_pose`, `hold_progress`, `battle`, `se_queue`, `fps` 等）。`get_latest_jpeg()` は最新カメラフレームの JPEG バイト列。
- 事前条件 / 事後条件:
  - 事前条件: `startup()` でアセット（SE 8 種・BGM 8 曲含む）・見本データ検証を行う。失敗時は `screen = ScreenState.STARTUP_ERROR` とし `False` を返す（AC-001-3）。
  - 事後条件:
    - バックグラウンド `threading.Thread` がカメラ読込・分類・JPEG 生成を非同期実行し、HTTP レスポンスやタイマー更新をブロックしない（NFR-004）。
    - `TITLE` から `open_settings` で `ScreenState.TITLE_SETTINGS` へ遷移し、`close_settings` で `TITLE` へ戻る。`toggle_bgm` は `TITLE_SETTINGS` / `BATTLE_SETTINGS` で `bgm_enabled`（デフォルト `True`）を切り替える。
    - `current_bgm`（`_resolve_current_bgm()`）は画面状態・難易度・Wave・勝敗・`bgm_enabled` に応じて決定する：`bgm_enabled == False` または `RESULT_LOSE` / `STARTUP_ERROR` 時は `None`、`RESULT_WIN`（および `GamePhase.WIN`）時は `"Victory.wav"`、`TITLE` / `TITLE_HELP` / `TITLE_SETTINGS` 時は `"BGM_Title.mp3"`、戦闘系画面（`BATTLE`, `BATTLE_HELP`, `BATTLE_SETTINGS`, `BATTLE_CAMERA_ERROR`）の Wave 1・2 は `"BGM_Battle_{Easy|Normal|Hard}.mp3"`、Wave 3 は `"BGM_Boss_{Easy|Normal|Hard}.mp3"`。
    - `BATTLE_HELP` / `BATTLE_SETTINGS` / `BATTLE_CAMERA_ERROR` / `RESULT_WIN` / `RESULT_LOSE` / `TITLE` / `TITLE_HELP` / `TITLE_SETTINGS` の各状態、および戦闘中の遷移待機フェーズ（`PLAYER_ACTION_WAIT`, `ENEMY_ATTACK_ANNOUNCE`, `ENEMY_ACTION_WAIT`）ではポーズ認識結果による戦闘行動を一切実行しない（AC-003-3, AC-004-3, AC-005-3, AC-006-1, AC-006-4, AC-009-3）。
    - 戦闘遷移待機タイマー制御：`PLAYER_ACTION_WAIT` は 2.0 秒経過で `engine.complete_player_action_wait()`、`ENEMY_ATTACK_ANNOUNCE` は 1.5 秒経過で `engine.begin_enemy_dodge()`、`ENEMY_ACTION_WAIT` は 1.0 秒経過で `engine.resolve_enemy_non_attack_action()` を呼び出す。
    - `BATTLE_HELP` / `BATTLE_SETTINGS` / `BATTLE_CAMERA_ERROR` 中は 5.0 秒回避タイマーおよび各遷移待機タイマー（2.0s / 1.5s / 1.0s）の減算を一時停止し、復帰時に `PoseHoldTracker.reset()` を行う。
    - `ENEMY_DODGE` 中は残り時間を減算し、「残り時間 > 0 で見本ポーズの 2.5 秒連続一致」で `resolve_enemy_dodge(True, fast_dodge=True)`、「残り時間 <= 0 の瞬間に `recognized_pose == target_pose`」で `resolve_enemy_dodge(True, fast_dodge=False)`、時間切れかつ不一致（または未検出）で `resolve_enemy_dodge(False, fast_dodge=False)` を呼ぶ（AC-006-2, AC-006-3）。
    - 割り当て外の無効コマンド・現在画面で無効なコマンドは状態を変更せず無視する（AC-002-4, AC-003-3）。
- 例外:
  - 内部で `AssetLoadError` / `CameraError` を捕捉し、安全なエラー状態（`STARTUP_ERROR` / `BATTLE_CAMERA_ERROR`）とエラーメッセージへ変換する。
- 担当者: 金
- 対応REQ: REQ-001, REQ-002, REQ-003, REQ-004, REQ-005, REQ-006, REQ-008, REQ-009, NFR-003, NFR-004

### DES-010: `BattleWebServer`・HTTP API・ブラウザ UI（`app/web_app.py`, `app/static/`）
- シグネチャ:
  - `create_server(controller: GameSessionController, host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer`
  - `run_app(host: str = "127.0.0.1", port: int = 8000, open_browser: bool = True) -> int`
  - HTTP エンドポイント仕様:
    - `GET /` → `app/static/index.html`（タイトル画面・6 分割戦闘画面・ヘルプ／設定モーダルを含む SPA）
    - `GET /static/<path>` → `app/static/` 配下の CSS / JS
    - `GET /assets/<path>` → `data/` 配下の画像（`hand_sign/*.jpg`, `enemy/assets/image/*.png`）、SE（`se/*.wav`）、および BGM（`bgm/*.mp3`［`Content-Type: audio/mpeg`］、`bgm/Victory.wav`［`Content-Type: audio/wav`］）※ディレクトリトラバーサル防止あり。音声メディア（`audio/mpeg` および `audio/wav`）は `_serve_file()` にて Range リクエスト（`_send_media`・`Accept-Ranges: bytes`・`206 Partial Content`）に対応する
    - `GET /video_feed` → `Content-Type: multipart/x-mixed-replace; boundary=frame` による MJPEG リアルタイムカメラ映像
    - `GET /api/state` → `controller.get_state()` の JSON レスポンス（ブラウザ側 100ms 周期で取得し UI 更新・SE キュー再生・BGM 切替／停止）
    - `POST /api/command` → JSON ボディ `{"command": str, "payload": dict}` を `controller.handle_command()` へ転送し、更新後状態を JSON 返却
- 入力 / 出力:
  - 入力: HTTP リクエスト（ブラウザからの画面取得・状態ポーリング・キーボード／ボタン操作）。
  - 出力: HTTP レスポンス（HTML/CSS/JS・画像・音声・MJPEG ストリーム・JSON）。`run_app()` は正常終了時 `0`、起動時致命エラー時 `1` を返す。
- 事前条件 / 事後条件:
  - 事前条件: ローカルポートが利用可能（使用中の場合は空きポート自動選択またはエラー通知）。
  - 事後条件:
    - `UI.png` に定義された 6 領域（手の見本アイコン、認識結果アイコン、ゲーム画面［敵キャラ・敵 HP・タイマー・ヘルプ・設定］、カメラ映像、ダイアログ、自分の HP/MP/状態）をブラウザ上に描画する（AC-004-1, AC-004-2）。
    - ダイアログ領域（`region-dialog`）は既存の折りたたみトグル（`btn-toggle-dialog`）を廃止し、`region-player-status`（自分の HP/MP/状態）の直上に独立した常時表示・スクロール可能な専用領域として配置し、文字サイズ・視認性を確保する（CR-005）。
    - タイトル画面に「設定」ボタンを配置し、タイトル・戦闘共通の設定モーダルに BGM の有無（ON/OFF）切替項目および SE ミュート項目を表示する。
    - ヘルプモーダルおよびゲージ表記の認識秒数を **2.5 秒**（例: `2.5秒キープ`, `0.0s / 2.5s`, `2.5秒連続`）とし、Fast Sign Bonus（制限時間 0 になる前の回避成功で HP+1 / MP+2 回復）の説明を記載する。
    - `ENEMY_ATTACK_ANNOUNCE`（1.5 秒待機中）は手の見本アイコンと回避タイマーを非表示とし、`ENEMY_DODGE` へ遷移したタイミングで表示・カウントダウンを開始する。`ENEMY_ACTION_WAIT` では 1.0 秒経過後の応答に応じて非攻撃技の SE・効果を表示する。
    - キーボード操作（タイトル: 上下/左右で難易度選択・Enter で開始・H でヘルプ・Esc で設定開閉、戦闘: 左右/数字キーでターゲット切替・H でヘルプ・Esc で閉じる/設定、勝敗後: Enter でタイトルへ戻る）を `POST /api/command` に変換する。
    - `se_queue` のイベントに応じてブラウザの HTML5 Audio で SE を再生する（ミュート設定を反映）。
    - `current_bgm` に応じてブラウザの HTML5 Audio（`loop = true`、`syncBgm()`）で `GET /assets/bgm/<file>`（`.mp3` および `Victory.wav`）をループ再生・切替し、`current_bgm == null`（BGM OFF・敗北確定・エラー時）は即座に停止する。ブラウザの自動再生制限で再生が拒否された場合は、最初のユーザー操作（クリック／キー押下）時に自動再試行する。
    - 終了時（Ctrl+C 等）にバックグラウンドスレッドとカメラリソースを確実に解放する。
- 例外:
  - `OSError`: ポートバインド失敗時（エラーメッセージ出力の上で安全終了）。
- 担当者: 金
- 対応REQ: REQ-001, REQ-002, REQ-003, REQ-004, REQ-005, REQ-006, REQ-008, REQ-009, NFR-001, NFR-002, NFR-003, NFR-004

## 5. 画面の状態遷移

| 現在の状態 | イベント | 次の状態 | 備考 |
|------------|----------|----------|------|
| （起動前） | 起動・必須アセット検証成功 | `TITLE` | 難易度デフォルト `Normal`、BGM ON 時は `BGM_Title.mp3` をループ再生（AC-001-1, AC-002-3） |
| （起動前） | 起動・必須アセット（SE 8種・BGM 8曲含む）／見本データ欠損または読込失敗 | `STARTUP_ERROR` | エラーメッセージ表示後に安全終了／停止（BGM 停止）（AC-001-3） |
| `TITLE` | 難易度変更操作（Easy / Normal / Hard） | `TITLE` | 選択中難易度を更新・表示（AC-002-1） |
| `TITLE` | 割り当て外キー入力 | `TITLE` | 難易度・状態を変更せず無視（AC-002-4） |
| `TITLE` | ヘルプ表示操作（ボタン / `H` キー） | `TITLE_HELP` | 7種スキル・10種回避ポーズ一覧と操作説明（2.5秒キープ・Fast Sign Bonus）をモーダル表示（AC-003-1） |
| `TITLE_HELP` | 閉じる操作（ボタン / `Esc` キー） | `TITLE` | 元のタイトル画面へ戻る（AC-003-2） |
| `TITLE_HELP` | カメラポーズ認識・戻る以外のキー入力 | `TITLE_HELP` | 何も実行せず表示を維持（AC-003-3） |
| `TITLE` | 設定表示操作（設定ボタン / `Esc` キー） | `TITLE_SETTINGS` | 設定モーダル表示（BGM ON/OFF・SE ミュート切替） |
| `TITLE_SETTINGS` | BGM ON/OFF・SE ミュート切替 | `TITLE_SETTINGS` | BGM・SE 状態を更新（BGM OFF で停止、ON で `BGM_Title.mp3` ループ再生再開）（AC-004-4） |
| `TITLE_SETTINGS` | 閉じる操作（ボタン / `Esc` キー） | `TITLE` | 元のタイトル画面へ戻る |
| `TITLE` | ゲーム開始操作（ボタン / `Enter` キー） | `BATTLE`（または `BATTLE_CAMERA_ERROR`） | カメラ接続成功時は難易度に応じた戦闘を初期化し、難易度別通常戦闘 BGM（`BGM_Battle_{Easy,Normal,Hard}.mp3`）をループ再生（AC-002-2, AC-004-1, AC-004-4）。カメラ接続失敗時はエラー表示（AC-004-3） |
| `BATTLE`（自分ターン） | 単体ターゲット切替（左右キー / 番号キー） | `BATTLE`（自分ターン） | 生存敵のみ切替対象（AC-005-2, AC-008-3） |
| `BATTLE`（自分ターン） | 有効スキルポーズ 2.5 秒連続認識（MP 十分） | `BATTLE`（`PLAYER_ACTION_WAIT`：2.0 秒待機） | スキル実行・毒ダメージ反映・ウィンドウメッセージ表示。2.0 秒待機中はポーズ入力無効（AC-005-1, AC-005-2, AC-005-3） |
| `BATTLE`（`PLAYER_ACTION_WAIT`） | 行動結果メッセージ表示から 2.0 秒経過 | `BATTLE`（敵ターン / 次 Wave）または `RESULT_WIN` / `RESULT_LOSE` | 全滅時は次 Wave 生成（MP +10 回復、Wave 3 ならボス BGM へ切替）または勝利（戦闘 BGM 停止、BGM ON 時は `Victory.wav` ループ再生、OFF 時は停止）、HP 0 なら敗北（BGM 停止・`defeat.wav` SE 再生）、残敵ありなら敵ターンへ（AC-005-2, AC-008-1, AC-009-1） |
| `BATTLE`（自分ターン） | MP 不足ポーズ 2.5 秒認識 / 回避専用ポーズ / 2.5 秒未満 / 手未検出 | `BATTLE`（自分ターン） | ターン消費せず待機継続（MP 不足時はダイアログ通知）（AC-005-3, AC-005-4, AC-005-5） |
| `BATTLE`（敵ターン・攻撃宣言 `ENEMY_ATTACK_ANNOUNCE`） | 攻撃宣言メッセージ表示から 1.5 秒経過 | `BATTLE`（敵ターン・回避中 `ENEMY_DODGE`） | 1.5 秒待機中は見本ポーズ・タイマー非表示＆ポーズ入力無効。経過後に見本と 5.0 秒タイマー表示（大魔王 3 連撃は 1 撃目前のみ 1.5 秒待機）（AC-006-1） |
| `BATTLE`（敵ターン・非攻撃宣言 `ENEMY_ACTION_WAIT`） | 非攻撃技宣言メッセージ表示から 1.0 秒経過 | `BATTLE`（次敵 / 自分ターン / 次 Wave）または `RESULT_WIN` / `RESULT_LOSE` | 1.0 秒待機後に SE・効果・毒ダメージを適用して遷移（待機中はポーズ入力無効）（AC-006-4） |
| `BATTLE`（敵ターン・回避中 `ENEMY_DODGE`） | 残り時間 > 0 で見本ポーズ 2.5 秒連続一致 | `BATTLE`（次敵 / 自分ターン / 次 Wave）または `RESULT_WIN` | 回避成功（ダメージ 0・SE 再生）＋ Fast Sign Bonus（HP+1［上限30］・MP+2［上限100］）（AC-006-2） |
| `BATTLE`（敵ターン・回避中 `ENEMY_DODGE`） | 残り 0 秒時一致 | `BATTLE`（次敵 / 自分ターン / 次 Wave）または `RESULT_WIN` | 回避成功（ダメージ 0・SE 再生、Fast Sign Bonus 対象外）（AC-006-2） |
| `BATTLE`（敵ターン・回避中 `ENEMY_DODGE`） | 残り 0 秒時不一致（未検出含む） | `BATTLE`（次敵 / 自分ターン）または `RESULT_LOSE` | 回避失敗（被ダメ・状態変化適用・敗北時は BGM 停止）（AC-006-3, AC-009-1） |
| `BATTLE` | ヘルプ表示操作（ヘルプボタン / `H` キー） | `BATTLE_HELP` | モーダル表示、ポーズ入力無効化・5 秒タイマーおよび遷移待機タイマー（2.0s/1.5s/1.0s）一時停止（AC-003-1, AC-003-3） |
| `BATTLE_HELP` | 閉じる操作（ボタン / `Esc` キー） | `BATTLE` | ポーズ継続計測をリセットし戦闘・タイマー再開（AC-003-2） |
| `BATTLE_HELP` | カメラポーズ認識・戻る以外のキー入力 | `BATTLE_HELP` | 戦闘行動を実行せず表示を維持（AC-003-3） |
| `BATTLE` | 設定表示操作（設定ボタン / `Esc` キー） | `BATTLE_SETTINGS` | モーダル表示、ポーズ入力無効化・5 秒タイマーおよび遷移待機タイマー一時停止 |
| `BATTLE_SETTINGS` | BGM ON/OFF・SE ミュート切替 | `BATTLE_SETTINGS` | BGM ON/OFF・SE ミュート状態を切替（AC-004-4） |
| `BATTLE_SETTINGS` | 閉じる操作 | `BATTLE` | ポーズ継続計測をリセットし戦闘・タイマー再開 |
| `BATTLE_SETTINGS` | タイトルへ戻る操作 | `TITLE` | 戦闘を中断しカメラ停止してタイトルへ戻る（BGM ON 時は `BGM_Title.mp3` ループ再生再開） |
| `BATTLE` | カメラ切断・フレーム取得失敗 | `BATTLE_CAMERA_ERROR` | エラーメッセージ表示、進行および各タイマー一時停止・再接続/終了案内（AC-004-3） |
| `BATTLE_CAMERA_ERROR` | カメラ再接続成功 | `BATTLE` | ポーズ継続計測をリセットして戦闘・タイマー再開 |
| `BATTLE_CAMERA_ERROR` | タイトルへ戻る操作 | `TITLE` | タイトル画面へ復帰（BGM ON 時は `BGM_Title.mp3` ループ再生再開） |
| `RESULT_WIN` | カメラポーズ認識・所定以外のキー入力 | `RESULT_WIN` | 勝利確定後は BGM ON なら `Victory.wav` ループ再生（OFF なら停止）を維持し、戦闘行動を一切実行しない（AC-008-1, AC-009-3） |
| `RESULT_LOSE` | カメラポーズ認識・所定以外のキー入力 | `RESULT_LOSE` | 敗北確定後は BGM 停止状態を維持し、戦闘行動を一切実行しない（AC-009-1, AC-009-3） |
| `RESULT_WIN` / `RESULT_LOSE` | 所定キー操作（`Enter` / タイトルへ戻るボタン） | `TITLE` | カメラ停止・状態初期化してタイトル画面へ戻る（BGM ON 時は `BGM_Title.mp3` のループ再生へ切替／再開）（AC-008-2, AC-009-2） |

## 6. エラー処理の方針

1. **起動時の必須アセット・データ欠損（AC-001-3）**:
   - `BattleDataLoader.validate_required_assets()` および `HandPoseClassifier` 初期化で、画像（敵 17 種・ハンドサイン 10 種）・音声（SE `.wav` 8 種および BGM 8 種［`.mp3` 7 種 + `Victory.wav`］）・敵データ（`monsters.json`, `patterns.json`）・見本ベクトル（`pose_templates.json`）の存在と読込可否を起動時に検証する。
   - 欠損や破損を検出した場合は `AssetLoadError` を捕捉し、コンソールおよびブラウザ上のエラー画面（`STARTUP_ERROR`）に具体的な欠損ファイル名と対処案内を表示して安全終了（またはゲーム開始不可で停止）する。
2. **カメラ未接続・取得失敗（AC-004-3）**:
   - `CameraCapture.open()` / `read_frame()` の失敗は `CameraError` として捕捉し、アプリをクラッシュさせず `BATTLE_CAMERA_ERROR` 状態へ遷移する。
   - 戦闘進行と 5 秒タイマーおよび遷移待機タイマー（2.0s / 1.5s / 1.0s）を一時停止し、画面・ダイアログに「カメラが接続されていません／映像の取得に失敗しました」と表示して「再接続を試す」「タイトルへ戻る」を案内する。
3. **認識不能・途中ポーズ・無効ポーズ・MP 不足（AC-005-3, AC-005-4, AC-005-5）**:
   - これらは例外ではなく通常の入力状態として扱う。手未検出・類似度しきい値未満は `PoseResult(pose_id=None)` とし、`PoseHoldTracker` を即リセットして誤発火を防ぐ。
   - 自分ターンでの回避専用ポーズや MP 不足、および遷移待機フェーズ中のポーズ入力は `BattleEngine` が `accepted=False` を返し、ターンを消費しない（MP 不足のみダイアログ通知）。
4. **無効なキーボード操作・誤操作防止（AC-002-4, AC-003-3, AC-009-3）**:
   - 現在の `ScreenState` で許可されていないコマンドは `GameSessionController.handle_command()` で安全に無視し、状態を変更しない。
5. **OS 差異・ネットワーク／リソース解放（NFR-003）**:
   - すべてのファイルパス（`data/bgm/*.mp3`・`data/bgm/Victory.wav`［大文字 `V`］含む）は `pathlib.Path` で構築し、大文字・小文字を区別する macOS ファイルシステムを含め OS 依存を排除する。
   - ブラウザ通信は `127.0.0.1`（ローカルループバック）のみバインドし、終了時は `try ... finally` でカメラおよびスレッドを必ず解放する。

## 7. テスト方針

### 7.1 自動単体テスト（`python -m unittest discover -s tests -v`）
すべての自動テストはカメラ実機やブラウザを起動せずに実行できる構成とし、テスト関数名・docstring に対応する `REQ` / `NFR` の ID を明記する。

| 対象モジュール | テスト範囲・内容 | 対応 REQ / NFR |
|----------------|------------------|----------------|
| `app/models.py` | ・`PlayerState.spd == 25`、`HoldState.required_seconds == 2.5`、`GamePhase`（`PLAYER_ACTION_WAIT`, `ENEMY_ATTACK_ANNOUNCE`, `ENEMY_ACTION_WAIT` 追加）、`ScreenState.TITLE_SETTINGS` 追加の列挙型・データクラス・`to_dict()` シリアライズ検証。 | REQ-001, REQ-005, REQ-006, REQ-008, REQ-009 |
| `app/hand_recognizer.py` | ・`data/test_images/<pose_id>/` の静止画像（各ポーズ 10 枚 × 10 種 = 100 枚）を `classify_frame()` へ入力し、**全 10 ポーズそれぞれ 9/10 枚以上（90% 以上）**正解すること。<br>・手が写っていない画像・異常画像に対する `pose_id=None` / 例外処理。<br>・`PoseHoldTracker` に擬似タイムスタンプを注入し、2.5 秒連続で確定、2.4 秒で別ポーズや `None` になるとリセットされること。 | REQ-005, REQ-006, NFR-005 |
| `app/battle_engine.py` | ・`BattleDataLoader` による正常読込（SE 8 種・BGM 8 曲含む計 46 ファイル）および必須ファイル（SE・BGM `Victory.wav` 含む）欠損時の `AssetLoadError`。<br>・`data/se/` 配下 8 つの `.wav` ファイル（`victory.wav` 除外）および `data/bgm/` 配下 8 ファイル（`.mp3` 7 曲の MP3 ヘッダ検証・`Victory.wav` の WAV 検証）の存在・形式・`BattleDataLoader` 定義一致。<br>・`random.Random(seed)` 固定による難易度別パターン選出（デフォルト Normal、主人公 `SPD == 25` 含む）。<br>・7 種スキルのダメージ・命中境界値（一刀両断 `ACC=1.0`、正拳突き `ACC=0.75`）・クリティカル・MP 消費/不足・毒解除・ガードフォーム・力だめ・無効ポーズ拒否・行動後 `PLAYER_ACTION_WAIT` 経由の遷移。<br>・敵攻撃の 2 段階遷移（`ENEMY_ATTACK_ANNOUNCE` → `begin_enemy_dodge()` → `ENEMY_DODGE`）、大魔王 3 連撃の 1 撃目のみ宣言待機・2/3 撃目連続開始、回避成功（Fast Sign Bonus 発動・非発動・上限キャップ含む）/ 失敗。<br>・非攻撃技（守りがため・力だめ・歌・召喚・無の境地等）の 2 段階適用（宣言 → `resolve_enemy_non_attack_action()`）。<br>・HP 0 の敵の行動スキップとターゲット除外、ウェーブ間の状態引き継ぎ＆敵ターンなし遷移での MP +10 回復、最終ウェーブ勝利（`sound_events` に `"victory"` 不含）、敗北判定（`"defeat"` 含む）、勝敗後の行動拒否。 | REQ-001, REQ-002, REQ-005, REQ-006, REQ-008, REQ-009 |
| `app/web_app.py` | ・モックカメラ／モック分類器を注入した `GameSessionController` の状態遷移テスト（タイトル→難易度→ヘルプ/タイトル設定開閉→戦闘→一時停止→カメラエラー→勝利/敗北→Enter でタイトル復帰）。<br>・`TITLE_SETTINGS` / `BATTLE_SETTINGS` での BGM ON/OFF 切替、画面・難易度・Wave（1〜2 vs 3）別 `current_bgm` 決定、`RESULT_WIN` で `bgm_enabled == True` 時に `current_bgm == "Victory.wav"`・`bgm_enabled == False` 時に `None`、`RESULT_LOSE` は `None`。<br>・2.5 秒保持確定・2.4 秒リセット、連続一致回避での `fast_dodge=True` 適用と 0 秒一致での `fast_dodge=False` 非適用。<br>・2.0 秒 / 1.5 秒 / 1.0 秒の各遷移待機ディレイ、待機中のポーズ入力無視・モーダル／カメラエラー時の一時停止、大魔王 3 連撃の 1 撃目のみ 1.5 秒待機。<br>・`ThreadingHTTPServer` に対する `GET /api/state`・`POST /api/command`・`GET /assets/bgm/*.mp3`（`Content-Type: audio/mpeg`）・`GET /assets/bgm/Victory.wav`（`Content-Type: audio/wav`、Range リクエスト `206` / `Accept-Ranges: bytes` 含む）配信、および UI マークアップ・JS 検証（専用ダイアログ領域配置・折りたたみトグル `btn-toggle-dialog` 廃止・2.5 秒表記・Fast Sign Bonus 記載・タイトル設定ボタン・BGM 再生制御）。 | REQ-001〜REQ-006, REQ-008, REQ-009 |
| 静的検査（NFR） | ・`app/` 配下の `import` 文を AST 解析し、許可ライブラリ（`cv2`, `numpy`, `PyQt5`, `mediapipe`）および Python 標準ライブラリ・自プロジェクトモジュール以外が含まれないことを検証。 | NFR-001, NFR-002 |

### 7.2 テスト画像の置き場所と正解の決め方（NFR-005）
- **配置場所**: `data/test_images/<pose_id>/` 配下（例: `data/test_images/peace/01.jpg` 〜 `10.jpg`、計 10 ポーズ × 10 枚 = 100 枚、および手なし陰性サンプル `data/test_images/none/`）。
- **正解の決め方**: ディレクトリ名（`<pose_id>`）を正解ラベル（`PoseId` の値）とし、チームメンバーが実際の Web カメラ環境（複数人・左右手・異なる照明や背景を含む）で撮影した画像を目視確認のうえ各フォルダに格納する。

### 7.3 手動テストで確認すること（Windows / macOS 両環境: NFR-003, NFR-004）
- Windows および macOS の両環境でアプリを起動し、ブラウザ上にタイトル画面（設定ボタン含む）・ヘルプ・6 分割戦闘画面（HP/MP 直上の専用ダイアログ領域が常時表示・スクロール可能で文字が見やすく崩れないこと）が表示されること。
- 実カメラ接続時に映像がリアルタイム（目安 10fps 以上、認識遅延 0.5 秒以内）で更新され、UI や 5 秒タイマーがフリーズしないこと（NFR-004）。
- 戦闘中にカメラを抜く／権限オフにした際、エラー表示＋進行・タイマー一時停止となること（AC-004-3）。
- 自分ターン・相手ターンともに **2.5 秒連続保持** で認識確定し、制限時間 0 になる前の回避成功時に Fast Sign Bonus（HP+1 / MP+2）が発動すること。
- 主人公行動後の 2.0 秒待機、回避必要な敵攻撃の 1.5 秒待機（待機中は見本・タイマー非表示）、回避不要な敵行動の 1.0 秒待機、およびヘルプ／設定／カメラエラー時の一時停止が意図通り動作すること。
- 各スキル実行・回避成功・被ダメージ・敗北時に HTML5 Audio で SE が再生され、タイトル画面・通常戦闘（Wave 1, 2）・ボス戦（Wave 3）の難易度別 BGM がループ再生・切替されること。勝利確定時は戦闘 BGM から `Victory.wav` のループ再生へ切り替わり（BGM OFF 時は停止）、敗北確定時は BGM が停止（`defeat.wav` SE 再生）し、`Enter` でのタイトル復帰時に `BGM_Title.mp3` へ切り替わること。また、タイトル・戦闘の設定モーダルから BGM ON/OFF および SE ミュートを切り替えられること。
- Easy / Normal / Hard の各難易度でタイトル→戦闘（複数ウェーブ）→勝利／敗北→Enter でタイトル復帰まで通しプレイできること、および `data/bgm/Victory.wav` を含む必須アセット欠損時に起動エラー画面が表示されること。

## 8. 要求との対応表

| REQ / NFR | DES | 備考 |
|-----------|-----|------|
| REQ-001 | DES-001, DES-003, DES-005, DES-009, DES-010 | タイトル画面表示、4選択肢（開始/難易度/ヘルプ/設定）提示、タイトル BGM ループ再生、起動時アセット（SE 8種・BGM 8曲含む）・見本データ欠損エラー処理 |
| REQ-002 | DES-001, DES-005, DES-006, DES-009, DES-010 | 難易度3段階（デフォルトNormal）選択・表示、難易度別敵パターン選出および難易度別戦闘/ボス BGM 対応、無効キー無視 |
| REQ-003 | DES-009, DES-010 | タイトル／戦闘画面でのヘルプモーダル表示（2.5秒キープ・Fast Sign Bonus 説明含む）、閉じる復帰、表示中の誤実行防止・タイマー一時停止 |
| REQ-004 | DES-001, DES-002, DES-003, DES-006, DES-009, DES-010 | 6分割戦闘画面表示（HP/MP 直上に常時表示・スクロール可能な専用ダイアログ領域配置）、MJPEGリアルタイムカメラ映像＋認識結果アイコン更新、タイトル/戦闘設定での BGM ON/OFF 切替（勝利画面 `Victory.wav` 含む）、通常戦闘 BGM ループ再生、カメラエラー一時停止 |
| REQ-005 | DES-001, DES-003, DES-004, DES-006, DES-007, DES-009, DES-010 | 7種スキル 2.5 秒連続認識、主人公 SPD=25・一刀両断 ACC=1.0・正拳突き ACC=0.75、ターゲット切替、行動結果表示後 2.0 秒待機遷移、SE・ログ・状態更新、MP不足・未検出・回避専用ポーズ・待機中の異常系処理 |
| REQ-006 | DES-001, DES-003, DES-004, DES-008, DES-009, DES-010 | 敵攻撃宣言後 1.5 秒待機（大魔王 3 連撃は 1 撃目前のみ）→ 10 種見本ポーズ表示＆5 秒カウントダウン、2.5 秒連続一致（Fast Sign Bonus: HP+1/MP+2）／0 秒一致での回避成功判定、失敗時ダメージ・状態変化、非攻撃技の宣言後 1.0 秒待機→SE・効果適用 |
| REQ-007 | （対象外） | 要求仕様書 v1.0（Q-009）にてスコープ外（Won't・実装見送り）のため設計対象外 |
| REQ-008 | DES-001, DES-006, DES-007, DES-008, DES-009, DES-010 | 複数ウェーブ連戦進行（2.0 秒待機遷移・敵ターンなし遷移でも MP+10 回復・Wave 3 ボス BGM 切替）、状態引き継ぎ、HP0敵の行動・ターゲット除外、全滅時勝利判定（戦闘 BGM 停止・BGM ON 時は `Victory.wav` ループ再生、勝利 SE なし）と Enter でのタイトル復帰（`BGM_Title.mp3` 切替） |
| REQ-009 | DES-001, DES-007, DES-008, DES-009, DES-010 | 自分HP0による敗北判定（2.0 秒待機整合・BGM 停止・`defeat.wav` SE 再生）・敗北表示、Enterでのタイトル復帰（タイトル BGM 再開）、待機中・勝敗確定後のポーズ入力無効化 |
| NFR-001 | DES-001, DES-010 | Python 3.10 以上の型注釈・標準機能で設計 |
| NFR-002 | DES-001, DES-002, DES-003, DES-010 | OpenCV, NumPy, MediaPipe と Python 標準ライブラリのみで完結（Webサーバも標準ライブラリ `http.server` を使用） |
| NFR-003 | DES-002, DES-005, DES-009, DES-010 | `pathlib.Path`（`data/bgm/*.mp3`, `data/bgm/Victory.wav`［大文字 `V`］含む）、OS非依存カメラフォールバック、ローカルブラウザ起動・HTML5 Audio 再生による Windows / macOS 両対応 |
| NFR-004 | DES-002, DES-003, DES-009, DES-010 | バックグラウンド `threading.Thread` による非同期カメラ・推論ループと MJPEG / 非同期 JSON 状態配信で GUI フリーズを防止 |
| NFR-005 | DES-003 | 静止画とカメラで同一の `HandPoseClassifier.classify_frame()` を用い、`data/test_images/`（各10枚）で 90% 以上を自動検証 |

## 9. 設計判断の記録

| 論点 | 採用案 | 却下案 | 理由 |
|------|--------|--------|------|
| モジュール分割（3人分担） | 4 モジュール構成（`models.py`, `hand_recognizer.py`, `battle_engine.py`, `web_app.py` + `app/static/`） | 3 モジュール構成／5 モジュール構成 | 認識・戦闘・UI の 3 担当領域を明確に分離しつつ、共通データ型を `models.py` に独立させることで循環参照やインタフェース不整合を防げるため。 |
| アプリ形態とライブラリ制約（NFR-002） | Python 標準ライブラリ（`http.server.ThreadingHTTPServer`）＋素の HTML/CSS/JS によるブラウザアプリ化 | Flask / FastAPI の追加導入、または JS 単体実装 | 外部ライブラリを追加せずに NFR-002 を遵守したままブラウザアプリを実現でき、Python 側の認識・戦闘ロジックと `unittest` 体制を維持できるため（※`requirements.md` Q-012 の PyQt5 記載との整合は CR でチーム確認予定）。 |
| ポーズ分類アルゴリズムと見本形式 | JSON 形式見本ベクトル（`data/pose_templates.json`）＋正規化 21 点 3D 座標のコサイン類似度＆しきい値判定 | `.npz` バイナリ＋k-NN、またはルールベース主体 | Q-003 に沿い NumPy のみで軽量・高精度に実装でき、JSON により見本データの確認・Git 管理・チューニングが容易なため。 |
| リアルタイム実行とスレッド境界 | `web_app.py` 側のバックグラウンド `threading.Thread` でカメラ・分類を非同期実行し、`hand_recognizer.py` は同期 API に保つ | `hand_recognizer.py` 内にスレッドを隠蔽、または同期リクエストごとに推論 | 認識モジュールをスレッド・UI 非依存に保つことで単体テストを単純化しつつ、GUI フリーズ防止と 10fps 以上（NFR-004）を両立できるため。 |
| 状態・タイマーの主導権 | Python サーバ主導（Single Source of Truth）。ブラウザは描画・SE/BGM・操作送信に徹する | 5 秒回避タイマーや遷移待機タイマーをブラウザ（JS）側で管理 | ブラウザ描画負荷やタブ状態によるタイマーずれを防ぎ、2.5 秒継続判定・5 秒回避判定・2.0s/1.5s/1.0s 遷移待機・戦闘遷移を Python 側単体で自動テスト可能にするため。 |
| 敵データ・出現パターン管理 | 既存 `monsters.json` 読込＋`patterns.json` 新設、複雑な技効果は `battle_engine.py` 側で実装 | `monsters.json` の全面スキーマ拡張、または全データハードコード | 既存の敵マスタ資産を活かしつつ、大魔王の 3 連撃や魔族召喚など複雑な固有技を過度に複雑な DSL にせず堅牢に実装できるため。 |
| 戦闘中ヘルプ・設定と素材欠損処理 | ヘルプ／設定はモーダル表示＋ポーズ入力無効＆各種タイマー一時停止、SE・BGM は HTML5 Audio、必須素材（SE 8種・BGM 8曲含む）欠損時は起動時エラー安全停止 | タイマーを止めないサイドパネル表示、SE/BGM 欠損時の無音フォールバック | AC-003-3（誤操作防止）と AC-001-3（起動時素材欠損のエラー通知・安全終了）を厳密に満たし、かつ仕様にない設定機能の肥大化を防ぐため。 |
| CR-002 遷移待機・2 段階非攻撃技の状態設計 | `GamePhase` に `PLAYER_ACTION_WAIT` / `ENEMY_ATTACK_ANNOUNCE` / `ENEMY_ACTION_WAIT` を追加し、`BattleEngine` 側で宣言と適用を分離、`GameSessionController` で 2.0s / 1.5s / 1.0s タイマーと一時停止を管理 | ブラウザ側 `setTimeout` で表示のみ遅延させる方式 | 待機中のポーズ誤入力防止・モーダル開閉時の一時停止・1.5 秒間の見本／タイマー非表示・1.0 秒後の非攻撃技 SE／効果反映をサーバ主導で決定論的に単体テストできるため。 |
| CR-006 勝利音 `Victory.wav` の BGM 化と配信方式 | `data/se/victory.wav` を廃止し `data/bgm/Victory.wav` として BGM 枠へ統合、`BattleEngine` の `sound_events` から `"victory"` を除外、`GameSessionController` が `RESULT_WIN` 時に `"Victory.wav"` を返し、`BattleWebServer` で `audio/wav` も Range 配信対応とする | 勝利 SE と勝利 BGM を併用、または `.mp3` 変換を強制 | 勝利時の音声を他 BGM と同じループ・BGM ON/OFF 制御へ一本化して重複再生・設定不整合を防ぎ、既存 WAV 音源のまま Range リクエスト対応でブラウザ互換性を確保するため。 |

## 10. 変更履歴

| バージョン | 日付 | 変更内容 |
|------------|------|----------|
| v0.1 | | 初版（テンプレート） |
| v0.2 | 2026-12-01 | requirements.md v1.0 に基づき、4 モジュール構成（ローカル Web サーバ＋ブラウザ UI）、データ構造、公開インタフェース（DES-001〜DES-010）、画面状態遷移、エラー処理方針、テスト方針、要求対応表、設計判断の記録を作成 |
| v0.3 | 2026-12-01 | アプリケーション名「Victory Sign」を反映（requirements.md v1.1 に対応） |
| v0.4 | 2026-12-10 | requirements.md v1.5 との整合確認（ポーズ継続時間 3.0 秒・回避制限時間 5.0 秒・コマンド一覧にクリック攻撃/回避を含めない設計を維持） |
| v0.5 | 2026-12-11 | requirements.md v1.6 および CR-001〜CR-005 を反映（DES-001 の `PlayerState.spd=25` / `HoldState.required_seconds=2.5` / `GamePhase` 待機フェーズ追加 / `ScreenState.TITLE_SETTINGS` 追加、DES-004 の 2.5 秒保持、DES-005 の BGM 7 曲 `.mp3` 必須検証、DES-006〜008 のバランス調整・Fast Sign Bonus・2 段階遷移、DES-009〜010 の遷移タイマー制御・BGM 制御と配信・専用ダイアログ領域配置） |
| v0.6 | 2026-12-13 | requirements.md v1.7 および CR-006 を反映（`Victory.wav` を SE から BGM へ移行：DES-005 の `REQUIRED_SE_FILES` 8 種 / `REQUIRED_BGM_FILES` 8 種、DES-007/008 の最終ウェーブ勝利時 `sound_events` から `"victory"` 除外、DES-009 の `RESULT_WIN` 時 `current_bgm == "Victory.wav"` 返却、DES-010 の `GET /assets/bgm/Victory.wav` `audio/wav` Range 配信対応、状態遷移・エラー処理・テスト方針・要求対応表・設計判断を更新） |
