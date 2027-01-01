# OKF v0.3 対応表（J2M-Export）

J2M-Export の出力項目と [Open Knowledge Format (OKF) v0.3](https://raw.githubusercontent.com/open-knowledge-format/open-knowledge-format/main/SPEC.md)
のフロントマター項目との対応をまとめる。本書を OKF 出力の仕様として扱う。

## 出力モード

| モード | 指定方法 | 出力 |
| --- | --- | --- |
| 従来形式（既定） | `--output-format markdown` / 設定 `output_format: "markdown"` | 複数チケットを結合した Markdown ファイル（従来どおり） |
| OKF形式 | `--output-format okf` / 設定 `output_format: "okf"` | OKF v0.3 バンドル（`index.md` + チケットごとに1ファイル） |

既定は従来形式であり、指定しない場合の出力は変わらない。

## バンドル構成

OKF形式では、出力先ディレクトリ配下に専用サブディレクトリを作り、そこを束ルートとする。
サブディレクトリ名は従来形式の結合ファイル名の基底（Basicモードは
`【<proj_keys>】 and (<labels>)`、AdvancedモードはサニタイズされたJQL）に `_okf` を付けたもの。

```text
{output_dir}/
└── {結合ファイル名の基底}_okf/   ← 束ルート
    ├── index.md                   ← バンドルメタデータ + チケット一覧への相対リンク
    ├── {チケットキー}.md          ← チケットごとの概念文書（例: PROJ-123.md）
    └── ...
```

- `--overwrite` を指定せず同名バンドルが既にある場合は、従来形式と同じ
  タイムスタンプSuffix付きの別バンドル（`{基底}_okf_YYMMDD_HHMMSS/`）を作る。
  `index.md` は OKF の予約名のため、ファイル名自体にはSuffixを付けない。
- `--overwrite` 指定時は同じバンドルへ上書きする。今回の対象でなくなった
  概念文書ファイルは削除しないため、不要になった場合は手で片付けること。
- 同じチケットキーが複数回現れた場合は `{キー}-2.md` のように連番を付けて衝突を避ける。
  キーが予約名 `index` / `log` の場合は `issue-index.md` のように接頭辞を付ける。
- チケットが0件の場合は従来形式と同じくファイルを作らない。

### index.md（束ルート）

| フロントマター | 値 |
| --- | --- |
| `okf_version` | `"0.3"`（文字列として引用符付き） |
| `title` | `Jira Issues` |
| `description` | `Jiraチケット {件数} 件を収録した OKF v0.3 バンドル。` |

本文は `# Jira Issues` 見出しの下に、各概念文書への相対リンクを
`* [{キー}: {サマリー}]({キー}.md)` の形で並べる。

## チケット概念文書のフロントマター対応表

| OKFキー | 値 | 元データ | 備考 |
| --- | --- | --- | --- |
| `type` | `Jira Issue` | 固定値 | OKFの必須項目 |
| `title` | サマリー | `summary` | 空の場合は従来形式と同じく `No Summary` |
| `description` | 説明の要約（1行） | `description`（レンダリング済みHTMLをMarkdown変換した最初の非空行） | 空白を畳み、200文字を超える場合は切り詰める。空の場合は省略 |
| `resource` | チケットのWeb URL | `{base_url}/browse/{key}` | |
| `tags` | ラベルの一覧 | `labels` | 重複は除去。空の場合と `labels` を除外指定した場合は省略 |
| `sources` | `[{id, resource, title, author, last_modified}]` | `id` はチケットキー、`resource` はチケットURL、`title` はサマリー、`author` は報告者、`last_modified` は更新日時（RFC 3339変換） | 報告者が無い・除外指定の場合は `author` を省略。更新日時が変換できない・除外指定の場合は `last_modified` を省略 |
| `generated` | `{by: "process:j2m-export", at: 出力時刻}` | 出力時刻（UTC、RFC 3339） | バンドル内の全概念文書で同じ時刻 |
| `x-j2m-issue-key` | チケットキー | `key` | 拡張キー |
| `x-j2m-project` | プロジェクトキー | `project.key`（無ければプロジェクト名） | 拡張キー |
| `x-j2m-status` | 課題状態 | `status.name` | OKFの `status` と混同しないため拡張キーに置く |
| `x-j2m-priority` | 優先度 | `priority.name` | 空・除外指定の場合は省略 |
| `x-j2m-assignee` | 担当者 | `assignee.displayName` | 空の場合は省略 |
| `x-j2m-reporter` | 報告者 | `reporter.displayName` | 空・除外指定の場合は省略 |
| `x-j2m-created` | 作成日時 | `created` | RFC 3339変換。変換できない場合は生値 |
| `x-j2m-updated` | 更新日時 | `updated` | RFC 3339変換。変換できない場合は生値。除外指定の場合は省略 |
| `x-j2m-due-date` | 期限 | `duedate` | 日付のみの値はそのまま。空・除外指定の場合は省略 |
| `x-j2m-resolution` | 解決策 | `resolution.name` | 未解決（null）・除外指定の場合は省略 |

本文は従来形式のチケット整形（見出し・メタ情報・説明・コメント）を再利用し、
チケット間セパレータを除いたもの。そのため、フロントマターに載せていない
標準フィールド（課題タイプ、コンポーネント、修正バージョンなど、値が存在するもの）も
本文のメタ情報には従来どおり出力される。

## 日時の変換

Jira Data Center の日時は `2024-01-01T10:00:00.000+0900` のように
タイムゾーンのコロン無し形式で返る。OKF形式では RFC 3339
（`2024-01-01T10:00:00+09:00`）へ変換する。ミリ秒が `.000` の場合は落とし、
それ以外の小数秒は保持する。日付のみの値（期限）はそのまま書く。
タイムゾーン不明・形式不明で変換できない値は、情報を落とさないため
`x-j2m-*` には生値を残し、`sources[].last_modified` のように
RFC 3339 が前提の項目では省略する。

## 除外フィールド（exclude_fields）との整合

`--exclude-fields` / 設定 `exclude_fields` は OKF形式にも適用する。
除外指定されたフィールドは、本文のメタ情報に加えて、対応する
フロントマター項目（`tags`、`sources` の `author` / `last_modified`、
`x-j2m-*`）も省略する。`description` を除外指定した場合は
フロントマターの `description` と本文の説明セクションを、`comment` を
除外指定した場合は本文のコメントセクションを省略する（従来形式も同じ）。ただし必須フィールド
（`summary`、`project`、`status`、`assignee`、`created`、`key`）は
従来形式と同じく除外設定を無視して常に出力する。

## 書かない項目（捏造・混同の回避）

| OKFキー | 扱い | 理由 |
| --- | --- | --- |
| `status` | 省略 | OKFの `status` は知識のライフサイクル（`draft` / `stable` / `deprecated`）であり、課題状態ではない。課題状態は `x-j2m-status` に置く |
| `verified` | 省略 | 検証イベントの実績が無いため捏造しない |
| `stale_after` | 省略 | 鮮度期限の根拠が無いため捏造しない |
| `superseded_by` | 省略 | 置き換え先の概念が無い |

## カスタムフィールド・添付・worklog

従来形式と同じく、カスタムフィールド、添付ファイル、worklog は出力しない。
将来カスタムフィールドを扱う場合は、内部IDを基にした拡張キー
（例: `x-j2m-customfield-10001`）としてフロントマターへ載せる方向を想定するが、
表示名・型の安定性を確認してから別途決める。

## サイズ上限・レジュームの扱い

| 機能 | OKF形式での扱い |
| --- | --- |
| `--max-mb`（1ファイルあたり上限） | 適用しない。チケットごとに1ファイルであり、概念文書を分割しないため |
| `--stop-threshold-mb`（累計上限） | 適用する。概念文書の累計バイト数が上限を超える見込みになったら、そのチケット以降を打ち切り、`index.md` には出力済みチケットだけを載せる |
| レジューム（`.j2m_resume.json`） | 適用しない。概念文書はチケット単位で完結し、再実行で同じバンドルへ上書き（`--overwrite` 時）または別バンドル作成ができるため、途中状態の追跡は不要。従来形式のチェックポイントファイルが残っていても OKF形式では読み書きしない |
| 中断時 | 出力済みチケット分で `index.md` を保存してから終了するため、バンドルとして読める形が残る |
