# 変更要求

- バージョン: v0.9

## CR-001: 戦闘バランス調整（攻撃命中係数・MP回復量およびウェーブ遷移時MP回復、一部ステータス変更）
- 要求者: Web/UI担当（金）、戦闘ロジック担当（金子）
- 日付: 2026-12-10
- 内容:
  1. `一刀両断` の基本命中係数（`ACC`）を `0.9` → `1.0` に引き上げる。
  2. `正拳突き` の基本命中係数（`ACC`）を `0.5` → `0.75` に引き上げる。
  3. 敵ターンを経ずにウェーブをクリアして次ウェーブのプレイヤーターンへ遷移した場合にも、MP を `+10` 回復する。
  4. 制限時間が0になる前に敵の攻撃を回避することに成功した場合、"Fast Sign Bonus"としてHPを ` +1 `、MPを `+2` 回復する。
  5. 主人公の`SPD`を`20`→`25`に引き上げる
- 理由: テストプレイの結果、通常攻撃のミス率が高く、戦闘テンポが損なわれていること、また MP 回復が緩やかで MP 消費スキル（特に高コスト技）を使いづらいため。
- ステータス: 影響分析済み

## CR-002: 戦闘の早さ調整
- 要求者: 戦闘ロジック担当（金子）
- 日付: 2026-12-10
- 内容:
  1. 主人公のターンにおいて手が認識され、それに対応した攻撃などの行動をとったときに表示されるウィンドウメッセージが表示されてから2秒経過したら敵のターンにうつる。
  2. 敵のターンにおいて、プレイヤーが回避行動をとる必要のある攻撃を敵がする場合、ウィンドウメッセージを表示してから1.5秒後に手の見本とタイマーが表示され、カウントダウンを始める。
  3. 回避行動をとる必要のない敵の行動においては、ウィンドウメッセージが表示されてから1秒後に効果音とその行動による効果の表示を行い、次の敵の行動あるいは主人公のターンに移る。
- 理由: カメラを使用しない行動が行われたときをはじめ、一瞬で次の攻撃に移ることが多く、何が起こったのかをプレイヤーが把握しにくかったため。
- ステータス: 影響分析済み

## CR-003: ポーズ認識時間の変更
- 要求者: 戦闘ロジック担当（金子）
- 日付: 2026-12-10
- 内容:ポーズの認識時間を2.5秒に変更する。
- 理由: 3秒では戦闘のテンポが少し悪く、2.5秒でも十分な時間だと感じたため。
- ステータス: 影響分析済み

## CR-004: BGMの追加、およびそれに伴う設定項目の追加
- 要求者: 戦闘ロジック担当（金子）
- 日付: 2026-12-10
- 内容:
  1. タイトル画面のBGMと、各難易度ごとに通常戦闘BGM、ボスBGM(Wave3のみ)を追加する。
  2. タイトル画面では`BGM_Title.mp3`、Easy、Normal、Hardの３つの難易度においてWave1,2ではそれぞれ`BGM_Battle_Easy.mp3`、`BGM_Battle_Normal.mp3`、`BGM_Battle_Hard.mp3`、Wave3のボス戦では`BGM_Boss_Easy.mp3`、`BGM_Boss_Normal.mp3`、`BGM_Boss_Hard.mp3`をBGMとして流す。
  3. BGMの追加に伴い、設定画面においてBGMの有無の設定項目を追加する。
  4. 各BGM音源はすべてループ再生とする。
- 理由: SEだけではゲームプレイが寂しく感じたため。
- ステータス: 影響分析済み

## CR-005: ウィンドウメッセージの見易さ変更
- 要求者: 戦闘ロジック担当（金子）
- 日付: 2026-12-10
- 内容:ウィンドウメッセージを表示する場所をHPやMPなどの場所の上に専用の領域で配置したい。
- 理由:ウィンドウメッセージが小さくて読みにくい
- ステータス: 影響分析済み

## CR-006: Victory.wavの扱いを変更
- 要求者: 戦闘ロジック担当（金子）
- 日付: 2026-12-13
- 内容:Victory.wavをseではなくbgmに変更したい。
- 理由:他のBGMを追加したときにVictory.wavのみ安っぽい音になってしまい、違和感が生じたため。
- ステータス: 仕様反映済み


### 影響分析（AIの報告をもとに人間が確認して記入）

#### CR-001: 戦闘バランス調整（攻撃命中係数・MP回復・Fast Sign Bonus・SPD）
| 種類 | ID | 変更内容 | 担当者 |
|------|----|----------|--------|
| REQ | REQ-005 | 一刀両断の命中率 ACC を現行 `1.1` → `1.0`、正拳突きの命中率 ACC を現行 `0.8` → `0.75` に更新（[status.md](game/status.md) も合わせて更新し、主人公 `SPD` を `20` → `25` に変更） | 金子 |
| REQ | REQ-006 | `AC-006-2` および [flow.md](game/flow.md) に、制限時間が 0 になる前（残り時間 > 0 の連続一致）の回避成功時 "Fast Sign Bonus" として HP +1（上限 30）・MP +2（上限 100）回復する仕様を追加（0 秒時点一致時は対象外） | 金子 |
| REQ | REQ-008 | 敵ターンを経ずにウェーブクリアして次ウェーブへ遷移した場合も MP +10 回復する旨を `requirements.md` に明文化・確認（設計・実装・テストは既存反映済み） | 金子 |
| DES | DES-001 | `app/models.py` の `PlayerState.spd` デフォルト値を `20` → `25` に変更 | 井居 |
| DES | DES-006 | `app/battle_engine.py` の `PLAYER_BASE_SPD` を `20` → `25` に変更 | 金子 |
| DES | DES-007 | `app/battle_engine.py` の一刀両断 `acc` を `1.1` → `1.0`、正拳突き `acc` を `0.8` → `0.75` に変更 | 金子 |
| DES | DES-008 | `app/battle_engine.py` の `resolve_enemy_dodge()` に引数追加（例: `fast_dodge: bool = False`、※モジュール間 I/F 変更）し、残り時間 > 0 での回避成功時に HP +1（上限 30）・MP +2（上限 100）回復およびログ出力を実装 | 金子 |
| DES | DES-009 | `app/web_app.py` の `GameSessionController` で、連続一致による制限時間前回避（`fast_dodge=True`）と 0 秒時点一致（`fast_dodge=False`）を判別して `resolve_enemy_dodge()` へ渡す | 金 |
| DES | DES-010 | `app/static/index.html` のヘルプ説明に Fast Sign Bonus（HP+1 / MP+2）を追記 | 金 |
| タスク | T-001, T-008, T-009, T-010, T-013, T-017, T-018 | 上記 DES の実装・テスト更新、および結合テスト・手動テスト（M-06）の実施 | 井居 / 金子 / 金 / 全員 |
| テスト | tests/test_models.py | `PlayerState` デフォルト `spd == 25` への更新 | 井居 |
| テスト | tests/test_battle_engine.py | `start_battle` の `spd == 25`、一刀両断・正拳突きの命中率境界値、Fast Sign Bonus（発動・非発動・上限キャップ）のテスト更新・追加 | 金子 |
| テスト | tests/test_web_app.py | 連続一致回避で Fast Sign Bonus 適用・0 秒一致で非適用のテスト更新・追加 | 金 |
| 手動テスト | M-06 | スキル命中・Fast Sign Bonus（HP+1 / MP+2）の実機確認 | 全員 |

#### CR-002: 戦闘の早さ調整（2.0 秒 / 1.5 秒 / 1.0 秒の遷移ディレイ）
| 種類 | ID | 変更内容 | 担当者 |
|------|----|----------|--------|
| REQ | REQ-005 | 主人公の行動確定後、ウィンドウメッセージ表示から 2.0 秒経過後に次の遷移（敵ターン・次ウェーブ・勝敗確定）へ進む仕様を追加（[flow.md](game/flow.md) にも反映） | 金子 |
| REQ | REQ-006 | 回避が必要な敵攻撃はウィンドウメッセージ表示から 1.5 秒後に見本ポーズとタイマーを表示してカウントダウン開始（大魔王の 3 連撃は最初の 1 撃目前のみ 1.5 秒待機し、2・3 撃目は連続開始）。回避不要な敵行動はメッセージ表示から 1.0 秒後に SE・効果を適用して次行動／主人公ターンへ遷移（[flow.md](game/flow.md) にも反映） | 金子 |
| REQ | REQ-008, REQ-009 | 行動結果メッセージの 2.0 秒待機を経てウェーブ遷移・勝敗確定を行う整合と、待機中の誤操作防止を明記 | 金子 |
| DES | DES-001 | `app/models.py` の `GamePhase`（または関連状態型）に待機フェーズ／宣言状態を追加（※共通契約変更） | 井居 |
| DES | DES-007 | `app/battle_engine.py` で主人公行動後の 2.0 秒待機を挟んだ遷移（敵ターン・ウェーブ遷移・勝敗）に対応 | 金子 |
| DES | DES-008 | `app/battle_engine.py` で非攻撃技を「行動宣言（ウィンドウメッセージ）」と「効果・SE 適用（1.0 秒後）」の 2 段階へ分離（※モジュール間 I/F 変更） | 金子 |
| DES | DES-009 | `app/web_app.py` の `GameSessionController` に 2.0 秒 / 1.5 秒 / 1.0 秒の待機タイマー制御、待機中のポーズ入力無効化、およびヘルプ・設定・カメラエラー時の一時停止処理を追加 | 金 |
| DES | DES-010 | `app/static/` で 1.5 秒待機中は手の見本とタイマーを非表示とし、経過後に表示・カウントダウン開始、1.0 秒経過後に非攻撃技の SE・効果を表示 | 金 |
| タスク | T-001, T-009, T-010, T-012, T-013, T-015, T-017, T-018 | 待機フェーズ・2 段階非攻撃技・遷移タイマー・UI 表示制御の実装と結合・手動テスト（M-04, M-06） | 井居 / 金子 / 金 / 全員 |
| テスト | tests/test_models.py | `GamePhase` 等への待機状態追加に伴う列挙型・シリアライズテスト更新 | 井居 |
| テスト | tests/test_battle_engine.py | 非攻撃技テスト群（守りがため・力だめ・歌・召喚・無の境地等）の 2 段階適用対応、および 2.0s 待機遷移・大魔王 3 連撃のテスト更新・追加 | 金子 |
| テスト | tests/test_web_app.py | 2.0s / 1.5s / 1.0s 各ディレイ、待機中の入力無視・モーダル一時停止、大魔王 3 連撃の 1 撃目のみ 1.5s 待機を検証するテスト更新・追加 | 金 |
| 手動テスト | M-04, M-06 | 2.0 秒 / 1.5 秒 / 1.0 秒の各テンポ調整とタイマー一時停止の実機確認 | 全員 |

#### CR-003: ポーズ認識時間の変更（3.0 秒 → 2.5 秒）
| 種類 | ID | 変更内容 | 担当者 |
|------|----|----------|--------|
| REQ | REQ-003 | ヘルプ（操作方法）の連続認識秒数表記を 3 秒 → 2.5 秒へ変更 | 金 |
| REQ | REQ-005 | `AC-005-1`, `AC-005-3` の自分ターン連続認識時間を 3 秒 → 2.5 秒へ変更（[flow.md](game/flow.md) も更新） | 金子 |
| REQ | REQ-006 | `AC-006-2`, `AC-006-3` の相手ターン回避（連続一致）時間を 3 秒 → 2.5 秒へ変更（回避制限時間 5.0 秒は維持、[flow.md](game/flow.md) も更新） | 金子 |
| DES | DES-001 | `app/models.py` の `HoldState.required_seconds` デフォルト値を `3.0` → `2.5` に変更 | 井居 |
| DES | DES-004 | `app/hand_recognizer.py` の `PoseHoldTracker(hold_seconds: float = 2.5)` に変更 | 井居 |
| DES | DES-009 | `app/web_app.py` の `GameSessionController` で `PoseHoldTracker(hold_seconds=2.5)` を使用するよう更新 | 金 |
| DES | DES-010 | `app/static/index.html`, `app/static/app.js` の「3秒キープ」「0.0s / 3.0s」「3秒連続」等の表示を 2.5 秒へ更新 | 金 |
| タスク | T-001, T-006, T-013, T-015, T-017, T-018 | 2.5 秒保持の実装・UI 表記変更・自動テスト更新・手動テスト（M-06） | 井居 / 金 / 全員 |
| テスト | tests/test_models.py | `HoldState.required_seconds` デフォルト `2.5` のテスト更新 | 井居 |
| テスト | tests/test_hand_recognizer.py | `TestPoseHoldTracker` の 2.5 秒確定・2.4 秒未確定／リセットへのテスト更新 | 井居 |
| テスト | tests/test_web_app.py | `TestGameSessionControllerT013` の `hold_required == 2.5`・2.5 秒スキル発動／回避成功・2.4 秒リセットへのテスト更新 | 金 |
| 手動テスト | M-06 | 自分ターン・相手ターンともに 2.5 秒連続保持で認識確定することの実機確認 | 全員 |

#### CR-004: BGM の追加、およびそれに伴う設定項目の追加
| 種類 | ID | 変更内容 | 担当者 |
|------|----|----------|--------|
| REQ | REQ-001 | 3 章スコープ・5 章入出力仕様へ BGM を追加。タイトル画面での `BGM_Title.mp3` ループ再生、タイトル画面からの設定画面アクセス、および `AC-001-3` の起動時必須アセット検証対象に BGM 7 ファイルを追加 | 金子 / 金 |
| REQ | REQ-002 | 難易度（Easy / Normal / Hard）に応じた通常戦闘 BGM（Wave 1, 2）・ボス BGM（Wave 3）の対応を明記 | 金子 |
| REQ | REQ-004 | 設定画面（タイトル・戦闘の両方）に BGM の有無（ON/OFF）設定項目を追加し、戦闘開始時に難易度に応じた通常戦闘 BGM をループ再生 | 金 |
| REQ | REQ-008, REQ-009 | Wave 3 遷移時のボス BGM への切替（ループ再生）、勝敗確定時（`RESULT_WIN` / `RESULT_LOSE`）の BGM 停止、タイトル復帰時の `BGM_Title.mp3` ループ再生再開を明記 | 金 |
| NFR | NFR-003 | Windows / macOS 両環境での `data/bgm/*.mp3` パス解決・HTML5 Audio ループ再生を確認 | 金 |
| DES | DES-001 | `app/models.py` の `ScreenState` にタイトル画面設定用の `TITLE_SETTINGS` を追加（※共通契約変更） | 井居 |
| DES | DES-005 | `app/battle_engine.py` の `BattleDataLoader.validate_required_assets()` に `data/bgm/` 配下 7 ファイル（`BGM_Title.mp3`, `BGM_Battle_{Easy,Normal,Hard}.mp3`, `BGM_Boss_{Easy,Normal,Hard}.mp3`）の存在・読込検証を追加 | 金子 |
| DES | DES-009 | `app/web_app.py` の `GameSessionController` に BGM ON/OFF 状態管理、切替コマンド（例: `toggle_bgm`）、タイトル画面での設定開閉（`TITLE_SETTINGS`）、および画面・難易度・Wave（1,2 vs 3）・勝敗に応じた `current_bgm` 決定ロジックを追加 | 金 |
| DES | DES-010 | `app/web_app.py` の `GET /assets/bgm/...`（`audio/mpeg`）配信対応、および `app/static/`（HTML/CSS/JS）にタイトル画面設定ボタン、設定モーダルへの BGM ON/OFF 項目、HTML5 Audio によるループ BGM 再生・切替・勝敗時停止（ブラウザ自動再生制限対応含む）を追加 | 金 |
| タスク | T-001, T-007, T-011（または BGM タスク新設）, T-012, T-014, T-015, T-017, T-018 | `ScreenState` 拡張、BGM 7 ファイル配置・MP3 検証、`BattleDataLoader` 検証、コントローラ・UI 実装、結合・手動テスト（M-01, M-02, M-06, M-07） | 井居 / 金子 / 金 / 全員 |
| テスト | tests/test_models.py | `ScreenState.TITLE_SETTINGS` 追加に伴う列挙型テスト更新 | 井居 |
| テスト | tests/test_se_assets.py（または新規 tests/test_bgm_assets.py） | `data/bgm/` 配下 7 つの BGM `.mp3` ファイルの存在・MP3 ヘッダ／非空検証・`BattleDataLoader` 定義一致のテスト追加 | 金子 |
| テスト | tests/test_battle_engine.py | `_create_complete_data_dir` への BGM 7 ファイル追加、必須アセット検証（総数 39 → 46）・BGM 欠損時 `AssetLoadError` テスト追加 | 金子 |
| テスト | tests/test_web_app.py | `TITLE_SETTINGS` / `BATTLE_SETTINGS` での BGM ON/OFF 切替、画面・難易度・Wave 別 `current_bgm` 決定、勝敗時 BGM 停止、`GET /assets/bgm/...`（`audio/mpeg`）配信、UI マークアップ・JS 検証のテスト更新・追加 | 金 |
| 手動テスト | M-01, M-02, M-06, M-07 | タイトル・戦闘（Wave 1〜2）・ボス（Wave 3）の BGM ループ再生・切替、勝敗時停止、設定モーダル BGM ON/OFF、欠損時起動エラーの実機確認 | 全員 |

#### CR-005: ウィンドウメッセージの見易さ変更
| 種類 | ID | 変更内容 | 担当者 |
|------|----|----------|--------|
| REQ | REQ-004 | 4 章「画面（GUI）仕様」および `AC-004-1` の「ダイアログ」領域を、HP/MP 領域の直上に独立した常時表示・スクロール可能な専用領域として配置する旨を明記（必要に応じ `docs/specs/UI.png` も更新） | 金 |
| DES | DES-010 | `app/static/index.html`, `app/static/style.css`, `app/static/app.js` で現行の折りたたみトグル（`btn-toggle-dialog`）を廃止し、`region-dialog` を `region-player-status`（HP/MP）の上に常時表示・スクロール可能な専用領域として配置し文字サイズ・視認性を改善 | 金 |
| タスク | T-015, T-017, T-018 | ダイアログ専用領域レイアウト実装・静的 UI テスト更新・手動テスト（M-04, M-06） | 金 / 全員 |
| テスト | tests/test_web_app.py | `test_REQ_001_to_REQ_009_ui_html_contains_required_screens_and_6_regions` のマークアップ検証更新（専用ログ領域配置・折りたたみトグル廃止の確認） | 金 |
| 手動テスト | M-04, M-06 | Windows / macOS 両環境で HP/MP の上にウィンドウメッセージが見やすく崩れず常時表示・スクロールできることを実機確認 | 全員 |


#### CR-006: Victory.wavの扱いを変更（`data/se/victory.wav` → `data/bgm/Victory.wav` ループ再生へ変更）
| 種類 | ID | 変更内容 | 担当者 |
|------|----|----------|--------|
| REQ | REQ-001 | 5 章「入出力ファイル仕様」の音声・画像を `SE［WAV］、BGM［MP3 / WAV］` へ更新し、`AC-001-3` の起動時必須アセット検証対象について SE から `victory.wav` を除外（9→8種）、BGM に `Victory.wav`（`data/bgm/Victory.wav`）を追加（7→8種） | 金子 / 金 |
| REQ | REQ-004 | `AC-004-4` において設定画面の BGM ON/OFF 制御対象に勝利画面（`RESULT_WIN`）の `Victory.wav` を含めることを明記（BGM ON 時は再生・OFF 時は停止、SE ミュート対象からは除外） | 金 |
| REQ | REQ-008 | 説明および `AC-008-1` の勝利確定時 BGM 仕様を「戦闘 BGM を停止し、BGM 設定が ON のときは `Victory.wav` をループ再生する」へ更新（`AC-008-2` のタイトル復帰時に `BGM_Title.mp3` のループ再生へ切り替える動作と整合） | 金子 / 金 |
| REQ | REQ-009 | 敗北確定時（`RESULT_LOSE`）は従来通り BGM 停止・`defeat.wav` を SE として再生する旨を `REQ-008` との対比で整合確認 | 金 |
| NFR | NFR-003 | Windows / macOS 両環境（大文字・小文字を区別する macOS ファイルシステム含む）での `data/bgm/Victory.wav`（大文字 `V`）および `data/bgm/*.mp3` のパス解決・HTML5 Audio ループ再生を確認 | 金子 / 金 |
| DES | DES-005 | `app/battle_engine.py` の `REQUIRED_SE_FILES` から `"victory.wav"` を削除（9→8種）し、`REQUIRED_BGM_FILES` に `"Victory.wav"` を追加（7→8種、必須アセット総数は 46 のまま）。`design.md` 1 章・3.4 節・6 章・7 章の BGM 形式・件数記述を更新 | 金子 |
| DES | DES-007, DES-008 | `app/battle_engine.py` の `_handle_wave_cleared()`（主人公行動後の最終ウェーブ勝利および敵ターン中の敵自滅等による最終ウェーブ勝利の共通処理）から `sound_events.append("victory")` を削除（※`BattleEngine` の `sound_events` 契約変更、勝利音は BGM へ一本化） | 金子 |
| DES | DES-009 | `app/web_app.py` の `GameSessionController._resolve_current_bgm()` を変更し、`bgm_enabled == True` かつ `ScreenState.RESULT_WIN`（および `GamePhase.WIN`）のときに `"Victory.wav"` を返すように更新（`RESULT_LOSE` / `STARTUP_ERROR` / `bgm_enabled == False` は `None` 維持）。`design.md` 5 章状態遷移表も更新 | 金 |
| DES | DES-010 | `app/web_app.py` の `_serve_file()` で `GET /assets/bgm/Victory.wav`（`Content-Type: audio/wav`）配信時も Range リクエスト（`_send_media`・`Accept-Ranges: bytes`）に対応するよう `"audio/wav"` を対象に追加。`app/static/app.js` の `syncBgm()` で `Victory.wav` のループ再生・切替・停止が動作することを確認 | 金 |
| タスク | T-007, T-009, T-010, T-011, T-012, T-014, T-015, T-017, T-018, T-022〜T-027（CR-006 用差分タスク新設推奨） | `data/se/victory.wav` の削除および `data/bgm/Victory.wav` 配置、`BattleDataLoader` / `BattleEngine` / `GameSessionController` / `BattleWebServer` の更新、自動テスト更新、結合テスト・手動テスト（`M-02`, `M-07`）の実施 | 金子 / 金 / 全員 |
| テスト | tests/test_se_assets.py | `EXPECTED_SE_FILES` から `"victory.wav"` を削除し、必須 SE 件数検証（9→8件）および `BattleDataLoader` 定義一致検証を更新 | 金子 |
| テスト | tests/test_bgm_assets.py | `EXPECTED_BGM_FILES` に `"Victory.wav"` を追加（7→8件）。`.mp3` は MP3 ヘッダ検証、`Victory.wav` は WAV 検証を行うよう更新し、`BattleDataLoader.REQUIRED_BGM_FILES` 一致・件数（7→8件）検証を更新 | 金子 |
| テスト | tests/test_battle_engine.py | `EXPECTED_SE_FILES`（`"victory.wav"` 削除）・`EXPECTED_BGM_FILES`（`"Victory.wav"` 追加）・`_create_complete_data_dir()`・欠損時 `AssetLoadError` テスト（SE 欠損対象の変更、BGM 欠損対象に `Victory.wav` 追加）を更新。勝利時 `sound_events` テスト 3 件（大魔王撃破・最終ウェーブクリア・メデューサ蛇の目反射）を `"victory"` 不含へ更新 | 金子 |
| テスト | tests/test_web_app.py | `RESULT_WIN` で `bgm_enabled == True` 時に `current_bgm == "Victory.wav"`・`bgm_enabled == False` 時に `None`・`RESULT_LOSE` は `None` となるテストへ更新。`GET /assets/bgm/Victory.wav` の `Content-Type: audio/wav` および Range 配信（`206` / `Accept-Ranges: bytes`）テストを追加 | 金 |
| 手動テスト | M-02, M-07 | `data/bgm/Victory.wav` 欠損時の起動エラー表示（`M-02`）、および勝利確定時の `Victory.wav` ループ再生・BGM OFF 停止・敗北時停止・`Enter` でのタイトル復帰時 `BGM_Title.mp3` 切替を Windows / macOS 両環境で実機確認（`M-07`） | 全員 |


### 判断（チームで決める）
- 承認 / 却下 と その理由:承認-より良いゲーム体験のため

### 反映結果

#### CR-001〜CR-005
| 文書 | 変更前バージョン | 変更後バージョン |
|------|------------------|------------------|
| requirements.md | v1.5 | v1.6 |
| design.md | v0.4 | v0.5 |
| tasks.md | v0.3 | v0.4 |

#### CR-006
| 文書 | 変更前バージョン | 変更後バージョン |
|------|------------------|------------------|
| requirements.md | v1.6 | v1.7 |
| design.md | v0.5 | v0.6 |
| tasks.md | v0.5 | v0.6 |

## 変更履歴
| バージョン | 日付 | 変更内容 |
|------------|------|----------|
| v0.1 | 2026-12-01 | 初版（テンプレート作成） |
| v0.2 | 2026-12-08 | CR-001（攻撃命中係数・MP回復量・ウェーブ遷移時MP回復の調整）を追加 |
| v0.3 | 2026-12-10 | CR-001の書き換えとCR-002~005の追加 |
| v0.4 | 2026-12-11 | CR-001〜CR-005 の影響分析欄を確認事項の決定内容に基づき記入 |
| v0.5 | 2026-12-11 | CR-004 の BGM ファイル形式を `.wav` から `.mp3` へ変更 |
| v0.6 | 2026-12-11 | CR-004 に各 BGM 音源をループ再生とする旨を追記 |
| v0.7 | 2026-12-11 | CR-001〜CR-005 を requirements.md (v1.6)・design.md (v0.5)・tasks.md (v0.4) へ反映し、反映結果のバージョンを記載 |
| v0.8 | 2026-12-13 | CR-006（`Victory.wav` の SE から BGM への扱い変更）の影響分析欄を確認事項の決定内容に基づき記入し、ステータスを「影響分析済み」に更新 |
| v0.9 | 2026-12-13 | CR-006 を requirements.md (v1.7)・design.md (v0.6)・tasks.md (v0.6) へ反映し、反映結果のバージョンを記載（CR-006 ステータスを「仕様反映済み」に更新） |
