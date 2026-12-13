# タスクリスト: Victory Sign

- バージョン: v0.6
- 対応: requirements.md v1.7 / design.md v0.6

## 記入ルール
- 1タスクは30分以内で終わり、テストで完了を確認できる大きさにする
- テストを書くタスクを先に、実装するタスクを後に置く（各実装タスク内でも先に失敗するテストを書いてから実装する）
- 1タスク = 1ブランチ（`<タスクID>-<短い説明>`）= 1PR
- 完了（PR がマージされた）したら `[ ]` を `[x]` にする
- 担当者欄は 3-1/3-2 のモジュール分担確定後にチームメンバ名（キムソンホ / 金子 智春 / 井居 和大）を記入する

## 担当者別タスク

### 共通基盤（`app/models.py`）
- [x] T-001 共通データ型・列挙型・例外定義のテスト作成と実装
  - 担当者: 共通基盤（井居）
  - ブランチ: `T-001-models`
  - 対応: REQ-001, REQ-002, REQ-004, REQ-005, REQ-006, REQ-008, REQ-009, NFR-001, NFR-002 / DES-001
  - 完了条件: `tests/test_models.py` に列挙型（`PoseId`, `Difficulty`, `SkillId`, `StatusType`, `GamePhase`, `ScreenState`）、`SKILL_POSE_MAP` / `ALL_DODGE_POSES`、データクラス生成、`BattleSnapshot.to_dict()` の JSON シリアライズ、独自例外 4 種のテストを先に書いて失敗を確認し、`app/__init__.py` および `app/models.py` を実装して `python -m unittest tests/test_models.py -v` が全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `app/__init__.py`, `app/models.py`, `tests/test_models.py`

### 認識モジュール担当（`app/hand_recognizer.py`）
- [x] T-002 `CameraCapture` のテスト作成と実装
  - 担当者: 認識担当（井居）
  - ブランチ: `T-002-camera-capture`
  - 対応: REQ-004, NFR-002, NFR-003, NFR-004 / DES-002
  - 完了条件: `cv2.VideoCapture` モックを用い、正常取得（BGR `np.uint8`, shape `(H, W, 3)`）・`mirror` 左右反転・OS バックエンドフォールバック・未接続/切断時 `CameraError`・`release()` 後の `is_opened() == False` を検証するテストを `tests/test_hand_recognizer.py` に先に書いて失敗を確認し、`CameraCapture` を実装してテストが全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `app/hand_recognizer.py`, `tests/test_hand_recognizer.py`

- [x] T-003 `HandPoseClassifier` 骨格抽出・正規化ロジックのテスト作成と実装
  - 担当者: 認識担当（井居）
  - ブランチ: `T-003-pose-normalize`
  - 対応: REQ-004, REQ-005, REQ-006, NFR-002, NFR-004 / DES-003
  - 完了条件: 21 点 3D 座標の平行移動・スケール正規化（`eps=1e-6` ゼロ除算防止）・`flip_x` 反転・63 次元 L2 単位ベクトル化・不正入力 `ValueError` を検証するテストを `tests/test_hand_recognizer.py` に先に書いて失敗を確認し、`extract_landmarks()` と `normalize_landmarks()` を実装してテストが全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `app/hand_recognizer.py`, `tests/test_hand_recognizer.py`

- [x] T-004 テスト画像セット（`data/test_images/`）と見本ベクトル（`data/pose_templates.json`）の作成
  - 担当者: 認識担当（井居）
  - ブランチ: `T-004-pose-templates`
  - 対応: REQ-001, REQ-005, REQ-006, NFR-005 / DES-003
  - 完了条件: `data/test_images/<pose_id>/` に 10 種ポーズ各 10 枚（計 100 枚）と手なし陰性サンプル（`none/`）を配置し、`data/pose_templates.json`（`version`, `similarity_threshold`, 10 種すべての `templates`）を作成して、ファイル存在・スキーマ検証テストが合格すること。
  - 確認方法: 自動テスト
  - ファイル: `data/pose_templates.json`, `data/test_images/`, `tests/test_hand_recognizer.py`

- [x] T-005 `HandPoseClassifier.classify_frame()` のテスト作成・実装と認識精度 90% 以上検証
  - 担当者: 認識担当（井居）
  - ブランチ: `T-005-pose-classify`
  - 対応: REQ-001, REQ-005, REQ-006, NFR-005 / DES-003
  - 完了条件: 見本ファイル欠損/破損時 `AssetLoadError`、手未検出/しきい値未満時 `pose_id=None`、`data/test_images/` 全 10 ポーズそれぞれ 10 枚中 9 枚以上（90% 以上）正解することを検証するテストを先に書いて失敗を確認し、`classify_frame()` と `close()` を実装してテストが全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `app/hand_recognizer.py`, `tests/test_hand_recognizer.py`

- [x] T-006 `PoseHoldTracker`（2.5 秒連続保持・リセット判定）のテスト作成と実装
  - 担当者: 認識担当（井居）
  - ブランチ: `T-006-pose-hold-tracker`
  - 対応: REQ-005, REQ-006 / DES-004
  - 完了条件: 擬似タイムスタンプ注入により「2.5 秒連続で `confirmed_pose` 確定」「2.4 秒で別ポーズまたは `None` になると即リセット」「`hold_seconds <= 0` で `ValueError`」「`reset()` で初期化」を検証するテストを先に書いて失敗を確認し、`PoseHoldTracker` を実装してテストが全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `app/hand_recognizer.py`, `tests/test_hand_recognizer.py`

### 戦闘ロジック担当（`app/battle_engine.py`）
- [x] T-007 `patterns.json` 作成と `BattleDataLoader` のテスト作成・実装
  - 担当者: 戦闘担当（金子）
  - ブランチ: `T-007-battle-data-loader`
  - 対応: REQ-001, REQ-002, NFR-003 / DES-005
  - 完了条件: `docs/specs/game/pattern.md` に準拠した `data/enemy/assets/patterns.json` を作成し、正常読込および必須アセット（敵画像 17 種・ハンドサイン 10 種・SE `.wav` 9 種・BGM `.mp3` 7 種・`monsters.json`・`patterns.json`・`pose_templates.json`）欠損・未定義 `monster_id` 時の `AssetLoadError`（欠損パス含む）を検証するテストを `tests/test_battle_engine.py` に先に書いて失敗を確認し、`BattleDataLoader` を実装してテストが全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `data/enemy/assets/patterns.json`, `app/battle_engine.py`, `tests/test_battle_engine.py`

- [x] T-008 `BattleEngine` 戦闘初期化・難易度適用・ターゲット制御のテスト作成と実装
  - 担当者: 戦闘担当（金子）
  - ブランチ: `T-008-battle-init-target`
  - 対応: REQ-002, REQ-004, REQ-005, REQ-008 / DES-006
  - 完了条件: シード固定 `random.Random` による難易度別（デフォルト `NORMAL`）Wave 1 初期化（`HP=30, MP=10, SPD=25`）・未定義難易度での `ValueError`・生存敵のみの左右/番号ターゲット切替（HP 0 の敵除外）を検証するテストを `tests/test_battle_engine.py` に先に書いて失敗を確認し、`start_battle()`, `select_target_relative()`, `select_target_index()`, `get_snapshot()` を実装してテストが全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `app/battle_engine.py`, `tests/test_battle_engine.py`

- [x] T-009 `BattleEngine` 主人公ターン行動実行・状態計算（7 種スキル）のテスト作成と実装
  - 担当者: 戦闘担当（金子）
  - ブランチ: `T-009-player-skills`
  - 対応: REQ-005, REQ-008, REQ-009 / DES-007
  - 完了条件: 7 種スキルのダメージ式（`min(99, floor(a^2 / (a + DEF)))`）・命中（一刀両断 `ACC=1.0`, 正拳突き `ACC=0.75`）・クリティカル（マジックショット 10%）・MP 消費/不足（ターン非消費）・毒解除・ガードフォーム・力だめ（1.8 倍）・回避専用ポーズ拒否・行動後毒ダメージ・`PLAYER_ACTION_WAIT` 待機経由のウェーブ遷移（敵ターンなしでも MP+10）/勝利/敗北・フェーズ外拒否を検証するテストを先に書いて失敗を確認し、`execute_player_pose()`, `complete_player_action_wait()`, `calculate_damage()`, `calculate_hit_rate()` を実装してテストが全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `app/battle_engine.py`, `tests/test_battle_engine.py`

- [x] T-010 `BattleEngine` 敵ターン進行・回避判定・特殊技・ラウンド終了のテスト作成と実装
  - 担当者: 戦闘担当（金子）
  - ブランチ: `T-010-enemy-turn-dodge`
  - 対応: REQ-006, REQ-008, REQ-009 / DES-008
  - 完了条件: 生存敵順行動（HP 0 スキップ）・非攻撃技の 2 段階適用（宣言 → `resolve_enemy_non_attack_action()`）・攻撃技の宣言→ `begin_enemy_dodge()` による `DodgePrompt`（5.0 秒）生成・回避成功（Fast Sign Bonus: HP+1/MP+2 含む）/失敗処理・17 種敵の固有効果（毒・デバフ・吸血・召喚・反射・大魔王 HP 1 耐え＆3 連撃［1 撃目のみ宣言待機］等）・ラウンド終了時状態ターン減少と MP+10 回復を検証するテストを先に書いて失敗を確認し、`prepare_next_enemy_action()`, `begin_enemy_dodge()`, `resolve_enemy_dodge()`, `resolve_enemy_non_attack_action()` を実装してテストが全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `app/battle_engine.py`, `tests/test_battle_engine.py`

### Web/UI 担当（`app/web_app.py`, `app/static/`, `data/se/`）
- [x] T-011 効果音アセット（`data/se/*.wav`）の配置と検証テスト作成
  - 担当者: Web/UI担当（金子）
  - ブランチ: `T-011-se-assets`
  - 対応: REQ-001, REQ-005, REQ-006, REQ-008, REQ-009 / DES-005, DES-010
  - 完了条件: `attack.wav`, `skill.wav`, `heal.wav`, `buff.wav`, `dodge_success.wav`, `damage.wav`, `victory.wav`, `defeat.wav`, `select.wav` を `data/se/` に配置し、各ファイルが存在し有効な WAV 形式であることを検証する `tests/test_se_assets.py` が全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `data/se/*.wav`, `tests/test_se_assets.py`

- [x] T-012 `GameSessionController` 起動検証・画面遷移・コマンド制御のテスト作成と実装
  - 担当者: Web/UI担当（金）
  - ブランチ: `T-012-session-controller`
  - 対応: REQ-001, REQ-002, REQ-003, REQ-004, REQ-008, REQ-009 / DES-009
  - 完了条件: モック依存注入により `startup()` 失敗時 `STARTUP_ERROR`、難易度変更・無効コマンド無視、ヘルプ/設定（タイトル設定 `TITLE_SETTINGS` 含む）モーダル開閉、BGM ON/OFF 切替・`current_bgm` 決定・勝敗時停止、カメラエラー時 `BATTLE_CAMERA_ERROR` 遷移、勝敗後 Enter で `TITLE` 復帰を検証するテストを `tests/test_web_app.py` に先に書いて失敗を確認し、`GameSessionController` の状態管理・`handle_command()`・`get_state()` を実装してテストが全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `app/web_app.py`, `tests/test_web_app.py`

- [x] T-013 `GameSessionController` フレーム処理・5 秒回避タイマー・遷移待機タイマー・非同期ループのテスト作成と実装
  - 担当者: Web/UI担当（金）
  - ブランチ: `T-013-frame-dodge-timer`
  - 対応: REQ-003, REQ-004, REQ-005, REQ-006, REQ-009, NFR-004 / DES-009
  - 完了条件: モックカメラ/分類器を用い、`process_frame()` による自分ターン 2.5 秒確定・敵ターン 5 秒タイマー（残り時間 > 0 の 2.5 秒連続一致で Fast Sign Bonus 付き回避成功、0 秒時点一致で通常回避成功、0 秒不一致で失敗）・遷移待機タイマー（2.0s / 1.5s / 1.0s、大魔王 3 連撃 1 撃目のみ 1.5s）・待機中およびヘルプ/設定/勝敗確定中のタイマー一時停止＆ポーズ誤発火防止を検証するテストを先に書いて失敗を確認し、実装してテストが全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `app/web_app.py`, `tests/test_web_app.py`

- [x] T-014 `BattleWebServer`（HTTP API・MJPEG 配信・静的配信）のテスト作成と実装
  - 担当者: Web/UI担当（金）
  - ブランチ: `T-014-web-server-api`
  - 対応: REQ-001, REQ-004, NFR-001, NFR-002, NFR-003, NFR-004 / DES-010
  - 完了条件: `ThreadingHTTPServer` を空きポートで起動し、`GET /`, `GET /api/state`, `POST /api/command`, `GET /assets/...`（BGM `.mp3` の `audio/mpeg` 配信・ディレクトリトラバーサル拒否含む）, `GET /video_feed`（MJPEG ヘッダ確認）を検証するテストを先に書いて失敗を確認し、`create_server()` と `run_app()` を実装してテストが全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `app/web_app.py`, `tests/test_web_app.py`

- [x] T-015 ブラウザ UI（タイトル・6 分割戦闘画面・モーダル・キーボード・SE/BGM 再生）の実装
  - 担当者: Web/UI担当（金）
  - ブランチ: `T-015-browser-ui`
  - 対応: REQ-001, REQ-002, REQ-003, REQ-004, REQ-005, REQ-006, REQ-008, REQ-009 / DES-010
  - 完了条件: `app/static/index.html`, `app/static/style.css`, `app/static/app.js` を実装し、`UI.png` に沿った 6 領域（見本アイコン・認識アイコン・ゲーム画面・カメラ映像・HP/MP 直上の常時表示/スクロール専用ダイアログ領域・自分の HP/MP/状態）、タイトル/ヘルプ（2.5 秒＆Fast Sign Bonus 表記）/設定（BGM ON/OFF 含む）/エラー/リザルト表示、1.5 秒待機中の見本・タイマー非表示制御、キーボード操作、HTML5 Audio による `se_queue` 再生および BGM ループ再生/切替/停止が動作し、静的配信テストに合格すること。
  - 確認方法: 自動テスト（配信確認）＋手動テスト（M-01〜M-07）
  - ファイル: `app/static/index.html`, `app/static/style.css`, `app/static/app.js`

## 統合と確認
- [x] T-016 NFR 静的検査（許可ライブラリ・Python 3.10+ 互換）のテスト作成と確認
  - 担当者: リポジトリ管理（〈メンバ名〉）
  - ブランチ: `T-016-nfr-static-check`
  - 対応: NFR-001, NFR-002 / DES-001, DES-002, DES-003, DES-010
  - 完了条件: `tests/test_nfr_imports.py` で `app/` 配下の全 `.py` ファイルを AST 解析し、`cv2`, `numpy`, `PyQt5`, `mediapipe`, Python 標準ライブラリ, `app` 以外の import が含まれないことを検証し合格すること。
  - 確認方法: 自動テスト
  - ファイル: `tests/test_nfr_imports.py`

- [x] T-017 全モジュールの結合と全自動テストの実行
  - 担当者: 全員（主担当: リポジトリ管理）
  - ブランチ: `T-017-integration-test`
  - 対応: REQ-001〜REQ-009, NFR-001〜NFR-005 / DES-001〜DES-010
  - 完了条件: 全モジュールを結合した状態で `python -m unittest discover -s tests -v` を実行し、全テストケースがエラー・スキップなしで合格すること。
  - 確認方法: 自動テスト
  - ファイル: `tests/`

- [x] T-018 Windows / macOS 両環境での手動テスト実施
  - 担当者: 全員
  - ブランチ: `T-018-manual-test`
  - 対応: REQ-001〜REQ-009, NFR-003, NFR-004 / DES-001〜DES-010
  - 完了条件: 下記の「手動テスト項目」M-01〜M-07 すべてについて Windows および macOS の両環境で期待結果が確認され、チェックが完了していること。
  - 確認方法: 手動テスト
  - ファイル: `docs/specs/tasks.md`

## 変更要求（CR-001〜CR-006）対応タスク
> 依存関係順: まず共通基盤（T-020）をマージし、次に補助仕様（T-019）・認識（T-021）・戦闘＆BGMアセット（T-022, T-023）を並行実装し、その後 Web/UI（T-024, T-025）→ CR-006 戦闘＆アセット移行（T-026）・Web/UI 勝利BGM対応（T-027）（並行実施可、実アセット疎通は T-026 反映後）→ 結合テスト（T-028）→ 手動テスト（T-029）の順で進める。

- [x] T-019 補助仕様書（`status.md`, `flow.md`）への CR-001〜CR-003 反映
  - 担当者: 戦闘担当（金子）
  - ブランチ: `T-019-update-game-specs`
  - 対応: CR-001, CR-002, CR-003 / REQ-005, REQ-006, REQ-008
  - 完了条件: `docs/specs/game/status.md`（主人公 `SPD: 20→25`、一刀両断 `ACC: 1.1→1.0`、正拳突き `ACC: 0.8→0.75`）および `docs/specs/game/flow.md`（ポーズ認識時間 `2.5秒`、Fast Sign Bonus［HP+1/MP+2・0 秒一致対象外］、主人公行動後 2.0 秒待機、敵攻撃宣言後 1.5 秒待機［大魔王 3 連撃は 1 撃目前のみ］、非攻撃技宣言後 1.0 秒待機、敵ターンなしウェーブ遷移時 MP+10）を `requirements.md v1.6` と整合するよう更新すること。
  - 確認方法: 目視レビュー
  - ファイル: `docs/specs/game/status.md`, `docs/specs/game/flow.md`

- [x] T-020 `app/models.py` 共通契約の CR-001〜CR-004 対応（関連: T-001）
  - 担当者: 共通基盤（井居）
  - ブランチ: `T-020-models-cr001-004`
  - 対応: CR-001, CR-002, CR-003, CR-004 / REQ-001, REQ-004, REQ-005, REQ-006, REQ-008, REQ-009 / DES-001
  - 完了条件: `tests/test_models.py` に `PlayerState.spd == 25`、`HoldState.required_seconds == 2.5`、`GamePhase`（`PLAYER_ACTION_WAIT`, `ENEMY_ATTACK_ANNOUNCE`, `ENEMY_ACTION_WAIT` 追加）、`ScreenState.TITLE_SETTINGS` 追加および `to_dict()` シリアライズ検証のテストを先に書いて失敗を確認し、`app/models.py` を更新して `python -m unittest tests/test_models.py -v` が全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `app/models.py`, `tests/test_models.py`

- [x] T-021 `PoseHoldTracker` の 2.5 秒連続保持対応（関連: T-006）
  - 担当者: 認識担当（井居）
  - ブランチ: `T-021-hold-tracker-2-5s`
  - 対応: CR-003 / REQ-005, REQ-006 / DES-004
  - 完了条件: `tests/test_hand_recognizer.py` の `TestPoseHoldTracker` を 2.5 秒連続確定・2.4 秒未確定／リセット・デフォルト `hold_seconds == 2.5` へ先に更新して失敗を確認し、`app/hand_recognizer.py` の `PoseHoldTracker(hold_seconds: float = 2.5)` を更新して `python -m unittest tests/test_hand_recognizer.py -v` が全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `app/hand_recognizer.py`, `tests/test_hand_recognizer.py`

- [x] T-022 BGM アセット（`data/bgm/*.mp3` 7 曲）配置・検証テストと `BattleDataLoader` 拡張（関連: T-007, T-011）
  - 担当者: 戦闘担当（金子）
  - ブランチ: `T-022-bgm-assets-loader`
  - 対応: CR-004 / REQ-001, REQ-002, NFR-003 / DES-005
  - 完了条件: `data/bgm/` 配下に 7 ファイル（`BGM_Title.mp3`, `BGM_Battle_{Easy,Normal,Hard}.mp3`, `BGM_Boss_{Easy,Normal,Hard}.mp3`）を配置し、`tests/test_bgm_assets.py`（存在・MP3 ヘッダ／非空検証・`BattleDataLoader` 定義一致）および `tests/test_battle_engine.py`（`_create_complete_data_dir` への BGM 7 ファイル追加、必須アセット検証総数 39→46、BGM 欠損時 `AssetLoadError`）を先に書いて失敗を確認し、`app/battle_engine.py` の `BattleDataLoader.validate_required_assets()` を実装して対象テストが全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `data/bgm/*.mp3`, `app/battle_engine.py`, `tests/test_bgm_assets.py`, `tests/test_battle_engine.py`

- [x] T-023 `BattleEngine` のバランス調整・Fast Sign Bonus・2 段階遷移対応（関連: T-008, T-009, T-010）
  - 担当者: 戦闘担当（金子）
  - ブランチ: `T-023-battle-engine-cr001-002`
  - 対応: CR-001, CR-002 / REQ-005, REQ-006, REQ-008, REQ-009 / DES-006, DES-007, DES-008
  - 完了条件: `tests/test_battle_engine.py` に `PLAYER_BASE_SPD == 25`、一刀両断 `acc=1.0`・正拳突き `acc=0.75` 命中境界値、Fast Sign Bonus（`fast_dodge=True` で HP+1［上限 30］・MP+2［上限 100］・ログ出力、`fast_dodge=False` で非発動）、主人公行動後の `PLAYER_ACTION_WAIT` → `complete_player_action_wait()` 遷移、敵攻撃の `ENEMY_ATTACK_ANNOUNCE` → `begin_enemy_dodge()` 遷移（大魔王 3 連撃は 1 撃目のみ宣言待機・2/3 撃目連続開始）、非攻撃技群（守りがため・力だめ・歌・召喚・無の境地等）の 2 段階適用（宣言 → `resolve_enemy_non_attack_action()`）のテストを先に書いて失敗を確認し、`app/battle_engine.py` を更新して `python -m unittest tests/test_battle_engine.py -v` が全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `app/battle_engine.py`, `tests/test_battle_engine.py`

- [ ] T-024 `GameSessionController` の 2.5 秒保持・Fast Sign Bonus・遷移待機タイマー・BGM 制御対応（関連: T-012, T-013）
  - 担当者: Web/UI担当（金）
  - ブランチ: `T-024-controller-cr001-004`
  - 対応: CR-001, CR-002, CR-003, CR-004 / REQ-001〜REQ-006, REQ-008, REQ-009 / DES-009
  - 完了条件: `tests/test_web_app.py` に `hold_required == 2.5`（2.5 秒確定・2.4 秒リセット）、連続一致回避での `fast_dodge=True` と 0 秒一致での `fast_dodge=False`、2.0s / 1.5s / 1.0s 各遷移ディレイ・待機中ポーズ無視・モーダル／カメラエラー時一時停止・大魔王 3 連撃の 1 撃目のみ 1.5s 待機、`TITLE_SETTINGS` / `BATTLE_SETTINGS` での `toggle_bgm`・画面/難易度/Wave 別 `current_bgm` 決定・勝敗時停止のテストを先に書いて失敗を確認し、`app/web_app.py` の `GameSessionController` を更新して対象テストが全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `app/web_app.py`, `tests/test_web_app.py`

- [ ] T-025 `BattleWebServer` の BGM 配信およびブラウザ UI（BGM ループ・設定・待機表示・2.5 秒＆ボーナス表記・専用ダイアログ領域）更新（関連: T-014, T-015）
  - 担当者: Web/UI担当（金）
  - ブランチ: `T-025-web-ui-cr001-005`
  - 対応: CR-001, CR-002, CR-003, CR-004, CR-005 / REQ-001〜REQ-006, REQ-008, REQ-009, NFR-003 / DES-010
  - 完了条件: `tests/test_web_app.py` に `GET /assets/bgm/...`（`Content-Type: audio/mpeg`）配信テストおよび UI マークアップ・JS 検証（`btn-toggle-dialog` 廃止・`region-dialog` を `region-player-status` 直上に常時表示／スクロール可能領域として配置、タイトル設定ボタン・設定モーダル BGM ON/OFF、HTML5 Audio によるループ BGM 再生・切替・勝敗時停止・自動再生制限リトライ、1.5 秒待機中の見本・タイマー非表示、2.5 秒表記、ヘルプへの Fast Sign Bonus 追記）を先に書いて失敗を確認し、`app/web_app.py` と `app/static/`（`index.html`, `style.css`, `app.js`）を更新して `python -m unittest tests/test_web_app.py -v` が全件合格すること。
  - 確認方法: 自動テスト（配信・マークアップ確認）＋手動テスト（M-01〜M-07）
  - ファイル: `app/web_app.py`, `app/static/index.html`, `app/static/style.css`, `app/static/app.js`, `tests/test_web_app.py`

- [ ] T-026 `Victory.wav` の BGM 移行に伴うアセット配置・`BattleDataLoader`・`BattleEngine` 更新（CR-006 / 関連: T-007, T-009, T-010, T-011, T-022, T-023）
  - 担当者: 戦闘担当（金子）
  - ブランチ: `T-026-victory-bgm-engine`
  - 対応: CR-006 / REQ-001, REQ-008, REQ-009, NFR-003 / DES-005, DES-007, DES-008
  - 完了条件: `data/se/victory.wav` を削除し `data/bgm/Victory.wav`（大文字 `V`）を配置したうえで、先に `tests/test_se_assets.py`（`EXPECTED_SE_FILES` から `"victory.wav"` 削除・必須 SE 件数 9→8 件・`BattleDataLoader` 定義一致）、`tests/test_bgm_assets.py`（`EXPECTED_BGM_FILES` に `"Victory.wav"` 追加・7→8 件・`.mp3` は MP3 ヘッダ検証 / `Victory.wav` は WAV 検証・`BattleDataLoader.REQUIRED_BGM_FILES` 一致）、`tests/test_battle_engine.py`（`EXPECTED_SE_FILES` 8 件・`EXPECTED_BGM_FILES` 8 件・`_create_complete_data_dir()`・欠損時 `AssetLoadError` テスト［SE 欠損対象変更・BGM 欠損対象に `Victory.wav` 追加］・勝利時 `sound_events` テスト 3 件［大魔王撃破・最終ウェーブクリア・メデューサ蛇の目反射］から `"victory"` 不含確認）を更新して失敗を確認し、`app/battle_engine.py`（`REQUIRED_SE_FILES` から `"victory.wav"` 削除、`REQUIRED_BGM_FILES` に `"Victory.wav"` 追加、`_handle_wave_cleared()` から `sound_events.append("victory")` 削除）を実装して `python -m unittest tests/test_se_assets.py tests/test_bgm_assets.py tests/test_battle_engine.py -v` が全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `data/se/victory.wav`（削除）, `data/bgm/Victory.wav`（追加）, `app/battle_engine.py`, `tests/test_se_assets.py`, `tests/test_bgm_assets.py`, `tests/test_battle_engine.py`

- [ ] T-027 `GameSessionController` の勝利時 BGM（`Victory.wav`）制御と `BattleWebServer` の `audio/wav` Range 配信対応（CR-006 / 関連: T-012, T-014, T-015, T-024, T-025）
  - 担当者: Web/UI担当（金）
  - ブランチ: `T-027-victory-bgm-web`
  - 対応: CR-006 / REQ-001, REQ-004, REQ-008, REQ-009, NFR-003 / DES-009, DES-010
  - 完了条件: 先に `tests/test_web_app.py` へ、`RESULT_WIN`（および `GamePhase.WIN`）で `bgm_enabled == True` のとき `current_bgm == "Victory.wav"`・`bgm_enabled == False` のとき `None`、`RESULT_LOSE` は `None`、タイトル復帰時に `"BGM_Title.mp3"` へ切り替わる検証、および `GET /assets/bgm/Victory.wav` の `Content-Type: audio/wav` と Range リクエスト（`206 Partial Content` / `Accept-Ranges: bytes`）配信検証のテストを更新・追加して失敗を確認し、`app/web_app.py`（`GameSessionController._resolve_current_bgm()` の `RESULT_WIN` / `GamePhase.WIN` 判定追加、`_serve_file()` の Range 配信対象へ `"audio/wav"` 追加）を実装（必要に応じ `app/static/app.js` の `syncBgm()` で `Victory.wav` ループ再生・切替・停止を確認・調整）して `python -m unittest tests/test_web_app.py -v` が全件合格すること。
  - 確認方法: 自動テスト
  - ファイル: `app/web_app.py`, `app/static/app.js`（必要時）, `tests/test_web_app.py`

- [ ] T-028 CR-001〜CR-006 反映後の全モジュール結合と全自動テスト実行（旧 T-026 / 関連: T-016, T-017）
  - 担当者: 全員（主担当: リポジトリ管理）
  - ブランチ: `T-028-cr-integration-test`
  - 対応: CR-001〜CR-006 / REQ-001〜REQ-009, NFR-001〜NFR-005 / DES-001〜DES-010
  - 完了条件: T-019〜T-027 をすべて結合した状態で `python -m unittest discover -s tests -v`（NFR インポート静的検査含む）を実行し、全テストケースがエラー・スキップなしで合格すること。
  - 確認方法: 自動テスト
  - ファイル: `tests/`

- [ ] T-029 CR-001〜CR-006 反映後の Windows / macOS 両環境での手動テスト実施（旧 T-027 / 関連: T-018）
  - 担当者: 全員
  - ブランチ: `T-029-cr-manual-test`
  - 対応: CR-001〜CR-006 / REQ-001〜REQ-009, NFR-003, NFR-004 / DES-001〜DES-010
  - 完了条件: 下記の「手動テスト項目」M-01〜M-07 すべてについて Windows および macOS の両環境で期待結果が確認され、チェックが完了していること（必要に応じて `docs/specs/UI.png` も更新する）。
  - 確認方法: 手動テスト
  - ファイル: `docs/specs/tasks.md`

## 手動テスト項目
| No | AC | 手順 | 期待結果 | Windows | macOS |
|----|----|------|----------|---------|-------|
| M-01 | AC-001-1, AC-001-2, AC-002-1, AC-004-4 | アプリを起動し、タイトル画面の表示・`BGM_Title.mp3` ループ再生・難易度変更（Easy/Normal/Hard）・設定モーダルでの BGM ON/OFF 切替を操作する | タイトル画面に「ゲーム開始」「難易度設定」「操作方法の確認」「設定」が表示され、選択中難易度が画面に反映され、BGM ON 時はタイトル BGM がループ再生し OFF で停止する | タイトル画面の項目は正しく表示され、BGMのON/OFFおよびループ再生も正しく行われた。 | 省略 |
| M-02 | AC-001-3 | 必須アセット（例: `pose_templates.json`、画像、`data/bgm/*.mp3`、または `data/bgm/Victory.wav`）を一時的にリネームして起動する | クラッシュせずエラー画面に欠損ファイル名が表示され、安全に停止する | 未確認（CR-006反映後） | 未確認（CR-006反映後） |
| M-03 | AC-003-1, AC-003-2, AC-003-3 | タイトル画面および戦闘画面で `H` キーでヘルプを開き、2.5 秒キープおよび Fast Sign Bonus の記載を確認し、カメラに手を映してから `Esc` で閉じる | ポーズ一覧と操作説明（2.5 秒・Fast Sign Bonus）が表示され、表示中は戦闘行動が誤発火せずタイマーが一時停止し、`Esc` で元の画面に戻る | 正しく動作した | 省略 |
| M-04 | AC-004-1, AC-004-2, AC-NFR-004-1 | カメラ接続状態でゲーム開始し、6 分割画面レイアウト（HP/MP 直上の専用ダイアログ領域の視認性・スクロール）、カメラ映像・タイマー・認識アイコン、および遷移ディレイ（2.0s/1.5s/1.0s）の一時停止を確認する | HP/MP の上にウィンドウメッセージが崩れず見やすく常時表示・スクロールでき、映像とタイマーがフリーズせずリアルタイム（10fps 以上・遅延 0.5 秒以内）で更新される | 正しく動作した | 省略 |
| M-05 | AC-004-3 | 戦闘中にカメラを抜く（または権限をオフにする） | エラーメッセージが表示され、戦闘および各タイマーが一時停止し、再接続またはタイトル復帰が案内される | 正しく動作した | 省略 |
| M-06 | AC-005-1, AC-005-2, AC-006-1〜AC-006-4, AC-004-4 | 自分ターンでスキルポーズを 2.5 秒保持（左右キーでターゲット切替）、行動後 2.0 秒待機を確認し、敵ターンで攻撃宣言後 1.5 秒待機（見本・タイマー非表示）→ 5 秒以内に 2.5 秒連続一致回避（Fast Sign Bonus: HP+1/MP+2）・0 秒一致回避・非攻撃技 1.0 秒待機、および設定モーダルでの BGM ON/OFF・SE ミュートを確認する | 2.5 秒保持で確定し、スキル命中・ログ・HP/MP/状態・SE・2.0s/1.5s/1.0s の各テンポが反映され、残り時間 > 0 の回避成功時は Fast Sign Bonus（HP+1/MP+2）が発動し、BGM ON/OFF・SE ミュートが機能する | 正しく動作した | 省略 |
| M-07 | AC-004-4, AC-008-1, AC-008-2, AC-009-1, AC-009-2, AC-NFR-003-1 | Easy/Normal/Hard で Wave 1〜2（通常戦闘 BGM ループ）→ Wave 3（ボス BGM へ切替ループ）→ 全ウェーブ勝利（BGM ON 時は `Victory.wav` ループ再生・BGM OFF で停止）および HP 0 敗北（BGM 停止・`defeat.wav` SE 再生）まで通しプレイし、`Enter` キーを押す | 難易度・Wave に応じて BGM がループ再生・切替され、勝利確定で `Victory.wav` がループ再生（BGM OFF で停止）、敗北確定で BGM が停止（`defeat.wav` SE 再生）し、終了後はポーズが誤反応せず、`Enter` でタイトル画面に戻り `BGM_Title.mp3` へ切り替わる | 未確認（CR-006反映後） | 未確認（CR-006反映後） |

## 変更履歴
| バージョン | 日付 | 変更内容 |
|------------|------|----------|
| v0.1 | | 初版 |
| v0.2 | 2026-12-01 | `requirements.md v1.0` / `design.md v0.2` に基づき、T-001〜T-018 のタスク分解・ブランチ名・完了条件・手動テスト項目（M-01〜M-07）を作成 |
| v0.3 | 2026-12-01 | T-001〜T-015 の担当者名を更新 | アプリケーション名「Victory Sign」を反映（requirements.md v1.1 / design.md v0.3 に対応） |
| v0.4 | 2026-12-11 | `requirements.md v1.6` / `design.md v0.5` および CR-001〜CR-005 を反映（既存タスク T-006〜T-015 および手動テスト M-01〜M-07 の仕様整合、CR-001〜CR-005 実装用の差分タスク T-019〜T-027 を追加） |
| v0.5 | 2026-12-12 | T-018までにチェックを付加 |
| v0.6 | 2026-12-13 | `requirements.md v1.7` / `design.md v0.6` および CR-006 を反映（T-025 の後に CR-006 用タスク T-026・T-027 を新設、未実施の旧 T-026・T-027 を T-028・T-029 として CR-001〜CR-006 対象へ更新、手動テスト M-02・M-07 を更新） |