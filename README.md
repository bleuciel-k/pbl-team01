# Victory Sign

Webカメラで手のポーズ（ハンドサイン）を認識して戦う、ターン制ダンジョンRPGバトルゲームです。  
仕様駆動開発（SDD）に基づき、ローカル Web サーバ（Python）＋ブラウザ UI（6分割画面）の構成で実装されています。

---

## 目次

- [主な特徴・ゲームシステム](#主な特徴ゲームシステム)
- [動作環境・前提条件](#動作環境前提条件)
- [セットアップと起動方法](#セットアップと起動方法)
- [操作方法](#操作方法)
- [トラブルシューティング](#トラブルシューティング)
- [リポジトリ構成](#リポジトリ構成)
- [テストの実行](#テストの実行)
- [開発ルール・仕様書](#開発ルール仕様書)

---

## 主な特徴・ゲームシステム

- **リアルタイム・ハンドサイン認識**: OpenCV でカメラ映像を取得し、MediaPipe Hands で抽出した 21 点の 3D 関節座標ベクトルと `data/pose_templates.json` の見本ベクトルとのコサイン類似度で 10 種類のポーズを分類します。
- **自分のターン（7種のスキル）**: 対象のハンドサインを **2.5秒以上連続** して認識させることでスキルを発動します。
  - `vサイン` (`peace`): **一刀両断**（敵単体 100% / MP 0）
  - `グーパンチ` (`punch`): **正拳突き**（敵単体 140% / 命中率低 / MP 0）
  - `右向き指差し` (`gun`): **マジックショット**（敵全体 80% / クリティカルあり / MP 15）
  - `人差し指と親指を交差` (`heart`): **ラブアンドピース**（HP +15・毒解除 / MP 30）
  - `手（パー）` (`guard`): **ガードフォーム**（2ターン DEF 1.5倍 / MP 10）
  - `電話して` (`phone`): **力だめ**（MP +10・次攻撃威力 1.8倍 / MP 0）
  - `閲覧者に向いた人差し指` (`smash`): **必殺技 ヒーロースマッシュ**（単体 300%＋他 70% / MP 90）
- **相手のターン（10種の回避ポーズ）**: 敵の攻撃時にランダムで指定される見本ポーズを **制限時間 5秒以内** にとります（2.5秒連続一致、または制限時間 0秒時点で一致していれば回避成功。0秒になる前に2.5秒連続一致でHP、MPが少し回復するボーナスがあります。）。
- **難易度・ウェーブ制**: `Easy` / `Normal` / `Hard` の 3 段階の難易度があり、各難易度に応じた 3 ウェーブ構成の連戦を行います。

---

## 動作環境・前提条件

- **Python**:
  - `uv` 利用時: **3.12**（[`.python-version`](.python-version) で `3.12` に固定、`pyproject.toml` の `requires-python = ">=3.12"` 準拠）
  - `venv` + `pip` 利用時: **3.10 〜 3.12**（推奨: **3.12**。本アプリのコードは Python 3.10 以上対応ですが、`mediapipe==0.10.21` の公式 wheel が Python 3.9〜3.12 のみ提供されており、Python 3.13 以上ではインストールできないため）
- **パッケージ管理**: `uv`（推奨）または `pip`
- **主要ライブラリ**: `mediapipe==0.10.21`（依存関係として OpenCV / NumPy 等を含む）
  - ※ `util/capture-save-hand-pose.py` を使用する場合は別途 `PyQt5` が必要です。
- **ハードウェア**: Web カメラ（1台以上）
- **対応 OS**: Windows / macOS（公式対応。Linux 環境でも動作可能）
- **ブラウザ**: モダンブラウザ（WebGL2 / HTML5 Audio / MJPEG ストリーミング対応）

---

## セットアップと起動方法

リポジトリのルートディレクトリ（`pyproject.toml` がある階層）で実行してください。

### 方法 1: `uv` を使う場合（推奨）

`.python-version` で Python `3.12` に固定されているため、環境に 3.12 がない場合でも `uv` が自動で取得して仮想環境を作成します。

```bash
# 依存関係の同期（Python 3.12 の仮想環境 .venv が自動作成されます）
uv sync

# アプリケーションの起動
uv run python -m app.web_app
```

### 方法 2: `venv` + `pip` を使う場合

**実行可能な Python バージョン範囲: `3.10 〜 3.12`**（推奨: `3.12`）  
※ Python 3.13 以上では `mediapipe==0.10.21` の wheel が提供されていないためインストールに失敗します。事前に `python --version` 等で確認してください。

```bash
# 仮想環境の作成と有効化（Python 3.10〜3.12 を使用）
python -m venv .venv

# Windows (PowerShell) の場合:
.venv\Scripts\Activate.ps1
# macOS / Linux の場合:
# source .venv/bin/activate

# 依存パッケージのインストール
pip install mediapipe==0.10.21

# アプリケーションの起動
python -m app.web_app
```

### 起動後の動作

1. 必須アセット（敵データ・ポーズテンプレート・画像・効果音）の検証が行われます。
2. ローカル HTTP サーバが `http://127.0.0.1:8000/` で起動し、ターミナルに `[Victory Sign] Listening on http://127.0.0.1:8000/` と表示されます。
3. 既定の Web ブラウザが自動で開き、タイトル画面が表示されます。
4. 終了するときはターミナル上で `Ctrl + C` を押してください。

---

## 操作方法

| 画面 | 操作 | 説明 |
|---|---|---|
| **タイトル画面** | `←` / `→`（または `↑` / `↓`） / クリック | 難易度の変更（Easy / Normal / Hard） |
| | `Enter` / 「ゲーム開始」ボタン | 戦闘画面へ進む |
| | `H` / 「操作方法の確認」ボタン | ヘルプ（ポーズ一覧）を表示 |
| **戦闘画面** | カメラにハンドサインを映す | 自分のターンは 3秒キープでスキル発動、回避フェーズは 5秒以内に見本ポーズをとる |
| | `←` / `→` / `1`〜`9` / 敵カードクリック | 単体攻撃のターゲット切り替え |
| | `H` / 「ヘルプ」ボタン | 操作方法モーダルを開く |
| | `Esc` / 「設定」ボタン | 設定モーダル（ミュート・カメラ切替・タイトルへ戻る）を開く |
| **ヘルプ / 設定** | `Esc` / 閉じるボタン | モーダルを閉じる |
| **リザルト画面** | `Enter` / ボタン | タイトル画面へ戻る |

---

## トラブルシューティング

### 1. `python: command not found` や Python バージョンエラーが出る

- **原因**: `python` コマンドが PATH に通っていない、または Python バージョンが要件を満たしていない。
- **対処**:
  - `uv` を利用している場合は `uv run python -m app.web_app` を使用してください（`.python-version` に基づき `uv` が適切な Python バージョン `3.12` を管理します）。
  - `venv` + `pip` の場合は `python` の代わりに `python3` を試すか、Python `3.10 〜 3.12`（推奨: `3.12`）をインストールしてください。

### 2. Python 3.13 以上で `uv sync` が失敗する（`mediapipe==0.10.21` の wheel が見つからない）

- **症状（エラー例）**:
  ```text
  error: Distribution `mediapipe==0.10.21 @ registry+https://pypi.org/simple`
         can't be installed because it doesn't have a source distribution or wheel
         for the current platform

  hint: You're using CPython 3.13 (`cp313`), but `mediapipe` (v0.10.21) only has wheels with the following Python ABI tag: `cp312`
  ```
- **原因**: `mediapipe==0.10.21` には Python 3.13 以降の wheel およびソース配布（sdist）が存在せず、提供されている wheel は Python 3.9〜3.12（`cp39`〜`cp312`）のみであるため、`--python 3.13` の指定や環境変数 `UV_PYTHON` 等により Python 3.13 以上で `uv sync` を実行すると解決に失敗します。
- **対処**:
  - 本リポジトリでは `.python-version` で `3.12` に固定しているため、通常は `--python` を指定せず `uv sync` を実行すれば Python 3.12 が使用されます。
  - それでも 3.13 以上が使われて失敗する場合は、`uv sync --python 3.12` を実行するか、`UV_PYTHON` 等の環境変数を確認した上で `uv python pin 3.12 && uv sync` を実行してください。
  - `venv` + `pip` を使う場合も、Python **3.10 〜 3.12**（推奨: `3.12`）のインタプリタで仮想環境を作成してください。

### 3. `ModuleNotFoundError`（`mediapipe`, `cv2`, `app` 等が見つからない）

- **原因**: 仮想環境が有効化されていない、またはリポジトリルート以外から実行している。
- **対処**:
  - `uv run python -m app.web_app` を使うか、`.venv` を有効化した状態で実行してください。
  - `No module named 'app'` と出る場合は、必ずリポジトリルート（`app/` フォルダが見える階層）に移動してから `python -m app.web_app` を実行してください。

### 4. 起動エラー画面（`STARTUP_ERROR` / `[Victory Sign] Startup error: ...`）が表示される

- **原因**: 起動時検証で必須ファイルが見つからない、または JSON 等が破損している。
- **対処**: エラーメッセージに表示されたパスを確認し、以下の必須ファイルが揃っているか確認してください。
  - `data/pose_templates.json`
  - `data/hand_sign/hand_*.jpg`（10種）
  - `data/enemy/assets/monsters.json`、`patterns.json`、および敵画像
  - `data/se/*.wav`（9種）

### 5. カメラエラー（`カメラが接続されていません／映像の取得に失敗しました`）が出る

- **原因**: カメラ未接続、他アプリによるカメラ占有、OS のカメラ権限不足、またはデバイス番号（`#0` / `#1`）の不一致。
- **対処**:
  1. **他アプリの終了**: Zoom / Teams / Discord / 別ブラウザタブなど、カメラを使用中のアプリを閉じて「再試行」を押してください。
  2. **カメラデバイスの切り替え**: 仮想カメラや複数カメラが接続されている場合は、エラー画面または戦闘画面右上の「カメラ切替」ボタン（あるいは `Esc` → 設定画面）でカメラ番号（`#0`, `#1`）を切り替えてください。
  3. **macOS の権限確認**: 「システム設定」→「プライバシーとセキュリティ」→「カメラ」で、使用しているターミナルアプリ（Terminal / iTerm2 / VS Code 等）にカメラアクセスを許可し、再起動してください。
  4. **Windows の権限確認**: 「設定」→「プライバシーとセキュリティ」→「カメラ」で「デスクトップ アプリがカメラにアクセスできるようにする」がオンになっているか確認してください（本アプリは Windows では DirectShow `CAP_DSHOW`、macOS では `CAP_AVFOUNDATION` を優先使用し、失敗時は既定バックエンドへフォールバックします）。

### 6. ブラウザが自動で開かない / ページに接続できない

- **原因**: 既定ブラウザの起動がブロックされた、またはポート `8000` がすでに使用中。
- **対処**:
  - ターミナルに出力される `[Victory Sign] Listening on http://127.0.0.1:<port>/` の URL をコピーし、ブラウザのアドレスバーに直接貼り付けてアクセスしてください（ポート `8000` が使用中の場合は自動で別の空きポートが割り当てられます）。

### 7. 起動時に MediaPipe / TensorFlow Lite のログが大量に出る

- **原因**: `WARNING: All log messages before absl::InitializeLog()...` や `INFO: Created TensorFlow Lite XNNPACK delegate for CPU.`、`gl_context_egl.cc` 等のメッセージは MediaPipe 内部の初期化ログです。
- **対処**: その後ろに `[Victory Sign] Listening on ...` が出力されていれば正常に起動しているため、そのままご利用ください。

### 8. 手のポーズが認識されない・反応しづらい

- **対処**:
  - 手首から指先までがカメラ枠内に収まるよう、カメラから少し距離をとってください。
  - 逆光を避け、手元が明るい場所で撮影してください。
  - 左右どちらの手でも認識可能ですが、ヘルプ画面（`H` キー）の見本画像と指の形・向きを揃えてください。

---

## リポジトリ構成

```text
.
├── .python-version             # uv 用の固定 Python バージョン (3.12)
├── AGENTS.md                   # AIエージェント開発ルール
├── CLAUDE.md                   # AGENTS.md への参照
├── pyproject.toml              # プロジェクト設定 (Python >= 3.12, mediapipe==0.10.21)
├── uv.lock                     # 依存関係ロックファイル
├── app/                        # アプリケーション本体
│   ├── __init__.py
│   ├── models.py               # 共通データ型・列挙型・例外定義
│   ├── hand_recognizer.py      # カメラ取得・MediaPipe 骨格抽出・ポーズ分類・3秒判定
│   ├── battle_engine.py        # 戦闘ロジック・アセット検証・ウェーブ/状態変化計算
│   ├── web_app.py              # ローカル HTTP サーバ・ゲーム制御・MJPEG 配信
│   └── static/                 # ブラウザ UI (HTML / CSS / JS / 背景動画 / VFX)
├── data/                       # ゲームデータ・アセット
│   ├── pose_templates.json     # 10種ハンドサインの見本特徴量ベクトル
│   ├── hand_sign/              # ハンドサイン見本画像 (hand_*.jpg)
│   ├── enemy/assets/           # 敵マスタ (monsters.json), 出現パターン (patterns.json), 敵画像
│   ├── se/                     # 効果音 (.wav 9種)
│   └── test_images/            # 認識精度テスト用画像配置ディレクトリ (.gitignore 対象)
├── docs/                       # 仕様書・レビュー記録・チームルール
│   ├── specs/                  # requirements.md, design.md, tasks.md, trace.md, game/ 等
│   ├── reviews/                # spec_review.md, acceptance_review.md, demo_checklist.md
│   ├── team_rules.md
│   └── retrospective.md
├── tests/                      # 単体テスト (unittest)
│   ├── test_models.py
│   ├── test_hand_recognizer.py
│   ├── test_battle_engine.py
│   ├── test_se_assets.py
│   └── test_web_app.py
└── util/                       # 開発用ユーティリティ
    ├── capture-save-hand-pose.py  # PyQt5 テスト画像撮影ツール
    └── generate_pose_templates.py # data/test_images/ から pose_templates.json を生成
```

---

## テストの実行

単体テストは `unittest` で実行できます。

```bash
uv run python -m unittest discover -s tests -v
```

> **補足**: `data/test_images/` にテスト画像が配置されていない環境では、テスト画像枚数チェック（`test_REQ_001_NFR_005_test_images_exist_and_counts`）が失敗します。

---

## 見本ベクトル（`pose_templates.json`）の再生成

`data/test_images/<pose_id>/` に配置した画像から `data/pose_templates.json` を自動生成できます。

```bash
uv run python util/generate_pose_templates.py
```

- 手の検出に失敗した画像を削除しつつ再生成したい場合は `--delete-failed` を付けて実行してください。
- 入力ディレクトリや出力先などを変更したい場合は `--help` でオプションを確認できます。

---

## 開発ルール・仕様書

本リポジトリでは仕様書を唯一の正しい情報源（Single Source of Truth）としています。詳細は以下を参照してください。

- 開発ルール: [AGENTS.md](AGENTS.md)
- 要求仕様書: [docs/specs/requirements.md](docs/specs/requirements.md)
- 設計書: [docs/specs/design.md](docs/specs/design.md)
- 戦闘仕様: [docs/specs/game/flow.md](docs/specs/game/flow.md) / [docs/specs/game/status.md](docs/specs/game/status.md) / [docs/specs/game/pattern.md](docs/specs/game/pattern.md)
