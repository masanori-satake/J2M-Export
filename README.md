# Jira to Markdown Exporter (J2M-Export)

Jira Data Center のチケット情報を REST API で取得し、AIナレッジ向けに Markdown へエクスポートするローカルCLIツールです。

## 特徴

- Jira Data Center v10.3.9 対応 (REST API)
- チケットの「説明」や「コメント」を Markdown に変換
- JQL による一括エクスポート対応
- プロジェクト単位の一括エクスポート対応
- 複数チケットの情報を単一（またはサイズ上限ごとの複数）ファイルに結合出力
- HTTP/HTTPS Proxy (CONNECTトンネル) 対応
- 出力ファイルサイズ制限機能（1ファイルあたりの上限および実行全体の上限）
- 中断・エラー発生時の自動レジューム（再開）機能
- Open Knowledge Format (OKF) v0.3 バンドル形式での出力（`--output-format okf`、既定は従来の結合形式）

## セットアップ

Python 3.8以上が必要です。

```bash
pip install -r requirements.txt
```

## 実行方法

### 1. 設定ファイルの準備

リポジトリ直下の `j2m_config_sample.yaml` を `j2m_config.yaml` にコピーし、環境に合わせて内容を編集してください。

```bash
cp j2m_config_sample.yaml j2m_config.yaml
```

`j2m_config.yaml` の例:

```yaml
base_url: "https://your-jira.com"
token: "your_bearer_token_here"
proj_keys:
  - "PROJ"
# または JQL を使用
# jql: "project = PROJ AND status = Done"
output_dir: "output"
```

### 2. 実行

最も簡単な実行方法:

```bash
python -m j2m_export.cli
```

引数で上書きして実行:

```bash
python -m j2m_export.cli --base-url https://other-jira.com --token other_token --proj-keys PROJ OTHER
```

## チケット収集ロジック

本ツールには、簡易的に指定する「Basicモード」と、JQLを駆使する「Advancedモード」があり、JQLの指定がある場合は常にAdvancedモードが優先されます。
また、チケット選択に関する引数（jql, proj_keys, labels）が一つでもコマンドライン引数で指定された場合、設定ファイル内のチケット選択設定はすべて無視されます。

### Advancedモード
`jql` が指定されている場合に有効になります。指定されたJQLクエリのみを使用してチケットを収集し、`proj_keys` や `labels` の指定は無視されます。

### Basicモード
`jql` が指定されていない場合に有効になります。プロジェクトキー（`proj_keys`）やラベル（`labels`）を組み合わせて対象を絞り込みます。

#### 1. プロジェクトキー（proj_keys）による指定
指定したプロジェクトに含まれるすべてのチケットを取得します。複数をスペース区切り（CLI）またはリスト形式（YAML）で指定可能です（複数指定時はOR条件）。
- **CLI**: `--proj-keys PROJ1 PROJ2`
- **YAML**:
  ```yaml
  proj_keys:
    - "PROJ1"
    - "PROJ2"
  ```

#### 2. ラベル（labels）による指定
指定したラベルの**いずれか**を持つチケットを抽出します（OR条件）。
- **CLI**: `--labels target-a target-b`
- **YAML**:
  ```yaml
  labels:
    - "target-a"
    - "target-b"
  ```

#### 3. プロジェクトキーとラベルの組み合わせ
`proj_keys` と `labels` の両方を指定した場合、**指定したプロジェクトのいずれかに属し、かつ指定したラベルのいずれかを持つもの**だけが抽出されます（プロジェクトとラベルの間は AND条件）。

```mermaid
graph TD
    Start(["開始"]) --> LoadConfig["設定・引数の読み込み"]
    LoadConfig --> IsAdvanced{"JQL指定あり?"}

    IsAdvanced -- "Yes" --> FetchJQL["Advancedモード: JQLで検索"]
    FetchJQL --> ProcessIssues["チケット処理・結合保存"]

    IsAdvanced -- "No" --> HasParams{"proj_keys または labels 指定あり?"}

    HasParams -- "Yes" --> FetchBasic["Basicモード: プロジェクト・ラベルで検索"]
    FetchBasic --> ProcessIssues

    HasParams -- "No" --> NoIssues(["ターゲットなしで終了"])

    ProcessIssues --> End(["終了"])
```

## パラメータ

- `--base-url`: JiraのベースURL
- `--proj-keys`: 対象とするプロジェクトキー（複数指定可能。スペース区切り）
- `--jql`: 対象を特定するJQLクエリ
- `--labels`: 対象とするラベル（複数指定可能。スペース区切り。指定されたラベルのいずれかを持つチケットのみを抽出）
- `--output-dir`: 出力先ディレクトリ
- `--max-mb`: 1ファイルあたりの最大サイズ(MB) (既定: 95.0)
- `--stop-threshold-mb`: 実行全体での処理合計サイズ上限(MB) (既定: 950.0)
- `--proxy`: プロキシURL
- `--config`: 設定ファイルパス
- `--token`: Bearerトークン
- `--exclude-fields`: 除外するフィールドの内部ID（複数指定可能。スペース区切り）
- `--overwrite`: 同名ファイルが存在する場合に上書きする（指定しない場合はSuffixが付与されます）
- `--no-resume`: 途中からの再開を行わず、最初から新規エクスポートを実行します
- `--output-format`: 出力形式（`markdown`: 従来の結合形式（既定）、`okf`: OKF v0.3 バンドル形式）。設定ファイルの `output_format` でも指定可能

## 出力形式

出力形式は2種類あり、`--output-format` オプションまたは設定ファイルの `output_format` キーで切り替えます。既定は従来形式です。

| 形式 | 指定値 | 出力 |
| --- | --- | --- |
| 従来形式（既定） | `markdown` | 複数チケットを結合した Markdown ファイル |
| OKF形式 | `okf` | [Open Knowledge Format (OKF) v0.3](https://raw.githubusercontent.com/open-knowledge-format/open-knowledge-format/main/SPEC.md) バンドル（`index.md` + チケットごとに1ファイル） |

### OKF v0.3 バンドル形式

`--output-format okf` を指定すると、出力先ディレクトリ配下に専用サブディレクトリを作り、そこを束ルートとして出力します。

```bash
python -m j2m_export.cli --output-format okf
```

```text
{output_dir}/
└── {結合ファイル名の基底}_okf/   ← 束ルート
    ├── index.md                   ← バンドルメタデータ（okf_version: "0.3"）+ チケット一覧への相対リンク
    ├── {チケットキー}.md          ← チケットごとの概念文書（例: PROJ-123.md）
    └── ...
```

チケット概念文書のフロントマターには、`type: Jira Issue`、`title`（サマリー）、`description`（説明の1行要約）、`resource`（チケットURL）、`tags`（ラベル）、`sources`、`generated` と、`x-j2m-status` などの拡張キーを書きます。OKFの `status` は知識のライフサイクルであり課題状態ではないため書かず、課題状態は `x-j2m-status` に置きます。OKF形式では1ファイルあたりのサイズ制限（`--max-mb`）とレジュームは適用されず、累計上限（`--stop-threshold-mb`）は適用されます。項目ごとの対応は [docs/okf-mapping.md](docs/okf-mapping.md) を参照してください。

## ファイル名規則

出力される Markdown ファイルは、指定された条件に基づいて結合されます。ファイル名は以下の形式になります。

- **Basicモード**: `【<proj_keys>】 and (<labels>)<Suffix><Index>.md`
  - 例: `【PROJ1 or PROJ2】 and (labelA or labelB)_250124_120000.md`
  - 指定がない項目は `all` と表記されます。
- **Advancedモード**: `<サニタイズされたJQL><Suffix><Index>.md`

- **サニタイズ**: ファイル名に使用できない文字（`\ / * ? : " < > |`）は自動的に削除されます。
- **Suffix**: 上書き指定（`--overwrite`）がない場合、ツール実行時点に基づく年月日時分秒のSuffixが付与されます（例: `_250124_120000`）。
- **Index**: ファイルサイズ制限により分割された場合、2つ目以降のファイルに `_2`, `_3` ... と付与されます。
- **上書き**: 上書き指定がある場合はSuffixを付与せずに出力し、同名の既存ファイルがあれば上書きします。

## サイズ制限の挙動

- **1ファイルあたりの制限 (`--max-mb`)**:
  結合後の1ファイルあたりのサイズがこの値（既定 95.0MB）を超えないように制御します。超える場合は新しいファイルに分割されます。チケットの情報が複数のファイルに跨ることはありません。
- **実行全体の制限 (`--stop-threshold-mb`)**:
  全出力ファイルの合計サイズがこの値（既定 950.0MB）を超える見込みになった時点で、チケットの取得と出力を停止し、処理を終了します。

## レジューム（再開）機能の挙動

※ レジュームは従来形式（`markdown`）のみの機能です。OKF形式では適用されず、中断時は出力済みチケット分で `index.md` を保存したうえで、再実行時に先頭から再取得します（`--overwrite` を指定しない場合は別バンドルが作成されます）。

- **自動進捗保存と再開**:
  大量のチケット取得中に 504 Gateway Timeout や一時的なネットワーク障害が発生した場合、それまで処理したデータを即座にファイル出力し、出力ディレクトリに進捗状態ファイル（`.j2m_resume.json`）を保存します。
- **再実行時の動作**:
  障害解消後に同一の検索条件で再度コマンドを実行すると、ステートファイルから処理済みチケット一覧を自動読み込みし、中断した箇所からエクスポートを再開します。非上書きモードの場合も、前回生成されたファイル名（タイムスタンプ）を引き継いで追記・分割保存が行われます。
- **クリーンアップと新規実行**:
  全チケットのエクスポートが正常に完了すると、ステートファイルは自動削除されます。途中で最初からやり直したい場合は `--no-resume` オプションを指定して実行するか、`.j2m_resume.json` を削除してください。

## よくあるエラーと対処方法

- **401/403 Unauthorized/Forbidden**:
  - 現象: チケットの取得に失敗する。
  - 原因: トークンが無効、期限切れ、または対象チケットへの閲覧権限がない。
  - 対処: `j2m_config.yaml` の `token` が正しいか、および対象のJiraプロジェクトにアクセス可能か確認してください。
- **404 Not Found**:
  - 現象: 指定したチケットキーが見つからない。
  - 原因: チケットキーの間違い、またはベースURLの設定ミス。
  - 対処: チケットキーが正しいか、また `base_url` に正しいホスト名が設定されているか確認してください。
- **Connection Error / Proxy Error**:
  - 現象: リクエストに失敗する。
  - 原因: ネットワークの不通、またはプロキシ設定の誤り。
  - 対処: ネットワーク接続を確認し、必要に応じて `--proxy` オプションまたは環境変数（`HTTPS_PROXY`）でプロキシを指定してください。
- **504 Gateway Timeout / 最大リトライ回数超過による中断**:
  - 現象: 取得の途中で504エラー等のネットワーク例外が発生し停止する。
  - 原因: レート制限やJiraサーバーの一時的な高負荷。
  - 対処: それまでに取得できたデータはファイルに保存され、`.j2m_resume.json` に進捗が記録されています。ネットワーク状態やJiraの状態を確認後、再度コマンドを実行することで途中からエクスポートを再開できます（OKF形式ではレジュームは適用されず、先頭から再取得します）。
- **Configuration error**:
  - 現象: 実行時にエラーが発生して停止する。
  - 原因: `base_url` や `token` などの必須設定が不足している。
  - 対処: `j2m_config.yaml` を作成するか、コマンドライン引数で必須パラメータを指定してください。

### 標準フィールドの指定 (内部ID)

`--exclude-fields` や設定ファイルの `exclude_fields` で指定可能な主な標準フィールドは以下の通りです。

| 内部ID | 表示名 (例) | 説明 | 無視(除外)設定 |
| :--- | :--- | :--- | :--- |
| `summary` | サマリー | チケットのタイトル | 不可 |
| `project` | プロジェクト | 所属プロジェクト | 不可 |
| `status` | ステータス | 現在のステータス | 不可 |
| `assignee` | 担当者 | 現在の担当者 | 不可 |
| `created` | 作成日 | チケットの作成日時 | 不可 |
| `priority` | 優先度 | チケットの優先順位 | 可能 |
| `reporter` | 報告者 | チケットの作成者 | 可能 |
| `updated` | 更新日 | 最終更新日時 | 可能 |
| `duedate` | 期限 | 完了予定日 | 可能 |
| `resolution` | 解決策 | 解決のステータス | 可能 |
| `labels` | ラベル | 付けられたラベルのリスト | 可能 |
| `components` | コンポーネント | 関連するコンポーネント | 可能 |
| `fixVersions` | 修正バージョン | 修正が反映されるバージョン | 可能 |
| `versions` | 影響バージョン | 影響を受けるバージョン | 可能 |
| `issuetype` | 課題タイプ | バグ、タスク、改善など | 可能 |

※ これら以外にも、Jira APIから取得可能な標準フィールド（カスタムフィールドを除く）は網羅的に出力されます。

## 出力フィールド一覧

エクスポートされる主なフィールドは以下の通りです。これら以外の標準フィールドも、値が存在すれば出力されます。

| フィールド名 | Jira内部ID | 内容 |
| :--- | :--- | :--- |
| サマリー | `summary` | チケットのタイトル |
| キー | `key` | チケットID (例: PROJ-123) |
| プロジェクト | `project` | 所属プロジェクト名 |
| ステータス | `status` | 現在のステータス |
| 優先度 | `priority` | チケットの優先順位 |
| 担当者 | `assignee` | 現在の担当者 |
| 報告者 | `reporter` | チケットの作成者 |
| 作成日 | `created` | チケットの作成日時 |
| 更新日 | `updated` | 最終更新日時 |
| 期限 | `duedate` | 完了予定日 |
| 解決策 | `resolution` | 解決のステータス |
| URL | (自動生成) | Jiraチケットへの直接リンク |
| 説明 | `description` | チケットの詳細説明 (Markdown変換) |
| コメント | `comment` | 投稿されたコメント履歴 (Markdown変換) |

## 出力サンプル

エクスポートされる Markdown ファイルの構造サンプルです。

```markdown

---
# ログイン画面でエラーが発生する
- **Key**: PROJ-123
- **Project**: サンプルプロジェクト
- **Status**: Open
- **Priority**: High
- **Assignee**: 山田 太郎
- **Reporter**: 佐藤 次郎
- **Created**: 2024-01-01T10:00:00.000+0900
- **Updated**: 2024-01-02T15:30:00.000+0900
- **URL**: https://your-jira.com/browse/PROJ-123

## Description
ログインボタンをクリックすると、500エラーが発生します。
再現手順:
1. トップページにアクセス
2. ユーザー名とパスワードを入力
3. ログインをクリック

## Comments

### Comment by 山田 太郎 (2024-01-02T11:00:00.000+0900)
現在調査中です。ログを確認します。

### Comment by 鈴木 花子 (2024-01-02T14:00:00.000+0900)
特定のブラウザでのみ発生している可能性があります。
```

---

# Jira to Markdown Exporter (J2M-Export)

A local CLI tool to export Jira Data Center ticket information to Markdown for AI knowledge bases using the REST API.

## Features

- Supports Jira Data Center v10.3.9 (REST API)
- Converts ticket "Description" and "Comments" to Markdown
- Supports bulk export via JQL
- Supports export by specific issue keys
- HTTP/HTTPS Proxy support
- Output file size limit functionality
- Open Knowledge Format (OKF) v0.3 bundle output (`--output-format okf`; the combined format remains the default)

## Setup

Requires Python 3.8+.

```bash
pip install -r requirements.txt
```

## Usage

### 1. Prepare Configuration

Copy `j2m_config_sample.yaml` to `j2m_config.yaml` and edit it.

```bash
cp j2m_config_sample.yaml j2m_config.yaml
```

### 2. Run

```bash
python -m j2m_export.cli
```

## Output Formats

Two output formats are available via the `--output-format` option or the `output_format` key in the configuration file. The default is the traditional combined format.

| Format | Value | Output |
| --- | --- | --- |
| Traditional (default) | `markdown` | Combined Markdown file(s) containing multiple tickets |
| OKF | `okf` | [Open Knowledge Format (OKF) v0.3](https://raw.githubusercontent.com/open-knowledge-format/open-knowledge-format/main/SPEC.md) bundle (`index.md` + one file per ticket) |

With `--output-format okf`, a dedicated subdirectory under the output directory becomes the bundle root, containing `index.md` (bundle metadata with `okf_version: "0.3"` plus relative links) and one concept document per ticket (`{issue-key}.md`). Each concept document carries frontmatter such as `type: Jira Issue`, `title`, `description`, `resource`, `tags`, `sources`, `generated`, and `x-j2m-*` extension keys; the issue status is stored in `x-j2m-status` because OKF `status` means the knowledge lifecycle. The per-file size limit (`--max-mb`) and resume do not apply to the OKF format, while the total size limit (`--stop-threshold-mb`) does. See [docs/okf-mapping.md](docs/okf-mapping.md) for the field-by-field mapping (in Japanese).
