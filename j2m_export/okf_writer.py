"""OKF v0.3 バンドル生成・出力モジュール。

既定の結合Markdown形式とは別に、チケットごとに1ファイルの概念文書と
束ルート index.md からなる Open Knowledge Format (OKF) v0.3 バンドルを
書き出す。対応表は docs/okf-mapping.md を参照。
"""

import datetime
import logging
import re
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import yaml

from .utils import bytes_to_mb, get_combined_filename, is_within_size_limit

logger = logging.getLogger(__name__)

# YAML 1.2 コアスキーマで文字列以外（null / bool / int / float）に解決される表記。
# PyYAML（YAML 1.1系の型判定）では引用符なしで出るもの（例: "0.3", "08"）が
# あるため、OKFのYAML 1.2読取側で型が変わらないよう明示的に引用する。
_YAML12_NON_STRING_RE = re.compile(
    r"^(?:"
    r"~|null|Null|NULL"
    r"|true|True|TRUE|false|False|FALSE"
    r"|[-+]?[0-9]+"
    r"|0o[0-7]+"
    r"|0x[0-9a-fA-F]+"
    r"|[-+]?(?:[0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)(?:[eE][-+]?[0-9]+)"
    r"|[-+]?(?:[0-9]+\.[0-9]*|\.[0-9]+)"
    r"|[-+]?\.(?:inf|Inf|INF)"
    r"|\.(?:nan|NaN|NAN)"
    r")$"
)

_DESCRIPTION_MAX_LENGTH = 200


class _OkfYamlDumper(yaml.SafeDumper):
    """フロントマター用YAMLダンパー。文字列の型がYAML 1.2でも保たれるようにする。"""


def _represent_str(dumper: yaml.SafeDumper, data: str) -> yaml.Node:
    """文字列を表現する。YAML 1.2で数値等になる表記には引用符を付ける。"""
    style = "'" if _YAML12_NON_STRING_RE.match(data) else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_OkfYamlDumper.add_representer(str, _represent_str)


def to_rfc3339(value: Any) -> Optional[str]:
    """Jiraの日時文字列をRFC 3339形式へ変換する。変換できない場合はNoneを返す。

    Jira Data Center は ``2024-01-01T10:00:00.000+0900`` のように
    タイムゾーンのコロン無し形式で返すため、コロン付きへ直す。
    日付のみ（期限など）はそのまま返す。
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            datetime.date.fromisoformat(text)
        except ValueError:
            return None
        return text
    normalized = text
    if normalized.endswith(("Z", "z")):
        normalized = normalized[:-1] + "+00:00"
    else:
        # 末尾の +0900 / -0500 形式へコロンを補う
        normalized = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", normalized)
    try:
        parsed = datetime.datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        # タイムゾーン不明の日時へ勝手にオフセットを付けない
        return None
    result = parsed.isoformat(timespec="seconds")
    if parsed.microsecond:
        fraction = f"{parsed.microsecond:06d}".rstrip("0")
        result = result[:19] + "." + fraction + result[19:]
    return result


def summarize_description(text: Any) -> str:
    """説明文から1行の要約を作る（OKF description / index.md 用）。"""
    for line in str(text or "").splitlines():
        collapsed = " ".join(line.split()).lstrip("#").strip()
        if collapsed:
            if len(collapsed) > _DESCRIPTION_MAX_LENGTH:
                return collapsed[: _DESCRIPTION_MAX_LENGTH - 1].rstrip() + "…"
            return collapsed
    return ""


def _display_name(value: Any) -> str:
    """Jiraフィールド値から表示用の文字列を取り出す。"""
    if value is None:
        return ""
    if isinstance(value, dict):
        return str(value.get("displayName") or value.get("name") or value.get("key") or "")
    if isinstance(value, list):
        return ", ".join(filter(None, (_display_name(item) for item in value)))
    return str(value)


class OkfWriter:
    """Jiraチケットを OKF v0.3 バンドルとして書き出すクラス。

    バンドルは出力先ディレクトリ配下の専用サブディレクトリ
    ``{結合ファイル名の基底}_okf/`` に作る（index.md の予約名と、
    既存ファイル上書き禁止時のタイムスタンプSuffixの意味を
    両立させるため）。
    """

    def __init__(
        self,
        output_dir: str,
        base_url: str,
        converter: Any,
        body_formatter: Callable[[Dict], str],
        exclude_fields: Optional[List[str]] = None,
        non_ignorable_ids: Optional[List[str]] = None,
        overwrite: bool = False,
        stop_threshold_mb: Optional[float] = None,
        generated_at: Optional[str] = None,
    ) -> None:
        """OkfWriterを初期化する。

        Args:
            output_dir: 出力先ディレクトリ（バンドル用サブディレクトリの親）
            base_url: JiraのベースURL（末尾スラッシュ無し）
            converter: 説明文のMarkdown変換に使うコンバータ
            body_formatter: チケット辞書から従来形式の本文を生成する関数
            exclude_fields: 除外するフィールドの内部ID
            non_ignorable_ids: 除外設定を無視する必須フィールドの内部ID
            overwrite: 既存バンドルへの上書きを許可するか
            stop_threshold_mb: 概念文書の累計出力上限（MB）。超過前に打ち切る
            generated_at: generated.at に書く RFC 3339 日時（省略時は現在時刻UTC）
        """
        self._output_dir = output_dir
        self._base_url = base_url.rstrip("/")
        self._converter = converter
        self._body_formatter = body_formatter
        self._exclude_fields = exclude_fields or []
        self._non_ignorable_ids = non_ignorable_ids or []
        self._overwrite = overwrite
        self._stop_threshold_mb = stop_threshold_mb
        self._generated_at = generated_at
        # 直近の write() で実際に収録したチケット数と累計バイト数
        self.exported_count = 0
        self.total_bytes = 0
        self.bundle_dir: Optional[Path] = None

    def _excluded(self, field_id: str) -> bool:
        """フィールドが除外対象か（必須フィールドは除外設定を無視する）。"""
        return field_id in self._exclude_fields and field_id not in self._non_ignorable_ids

    def write(
        self,
        issues: Iterable[Dict],
        proj_keys: Optional[List[str]] = None,
        labels: Optional[List[str]] = None,
        jql: Optional[str] = None,
    ) -> List[str]:
        """チケット群を OKF v0.3 バンドルとして出力する。

        1ファイルあたりのサイズ制限（max_mb）とレジュームは適用しない。
        累計上限（stop_threshold_mb）に達する見込みのチケット以降は
        打ち切り、index.md には出力済みチケットだけを載せる。

        Returns:
            出力されたファイルパスのリスト（index.md が先頭）
        """
        generated_at = self._generated_at or self._now_rfc3339()
        bundle_dir = self._resolve_bundle_dir(proj_keys or [], labels or [], jql)
        self.bundle_dir = bundle_dir
        bundle_dir.mkdir(parents=True, exist_ok=True)

        entries: List[Tuple[str, Dict]] = []
        seen_filenames: Dict[str, int] = {}
        self.exported_count = 0
        self.total_bytes = 0
        try:
            for issue in issues:
                key = issue.get("key", "")
                try:
                    document = self.format_issue_document(issue, generated_at=generated_at)
                except Exception as e:
                    logger.error(
                        f"チケット {key} の変換処理中にエラーが発生しました（現象）。"
                        f"Jiraからの取得データを確認してください（対処方法）。詳細: {e}（原因）"
                    )
                    continue
                doc_bytes = len(document.encode("utf-8"))
                if self._stop_threshold_mb is not None and not is_within_size_limit(
                    self.total_bytes + doc_bytes, self._stop_threshold_mb
                ):
                    logger.warning(
                        f"実行全体の停止閾値 ({self._stop_threshold_mb}MB) に達する見込みのため、"
                        "エクスポートを中断します。"
                    )
                    break
                filename = self._concept_filename(key, seen_filenames)
                (bundle_dir / filename).write_text(document, encoding="utf-8")
                self.total_bytes += doc_bytes
                self.exported_count += 1
                entries.append((filename, issue))
                logger.info(f"処理中: {key}")
        except BaseException:
            # 中断時も出力済みチケットで index.md を作り、バンドルとして読める形にする
            if entries:
                self._write_index(bundle_dir, entries)
            raise

        index_path = self._write_index(bundle_dir, entries)
        logger.info(
            f"OKFバンドルを保存しました: {bundle_dir} "
            f"({self.exported_count} 件, {bytes_to_mb(self.total_bytes):.2f}MB)"
        )
        return [str(index_path)] + [str(bundle_dir / filename) for filename, _ in entries]

    def format_issue_document(self, issue: Dict, generated_at: Optional[str] = None) -> str:
        """単一チケットの OKF 概念文書（フロントマター＋本文）を生成する。"""
        at = generated_at or self._generated_at or self._now_rfc3339()
        frontmatter = self._frontmatter(issue, at)
        body = self._body_formatter(issue)
        # 従来形式のチケット間セパレータは単一概念文書では不要
        body = body.lstrip("\n")
        if body.startswith("---\n"):
            body = body[len("---\n"):].lstrip("\n")
        if not body.endswith("\n"):
            body += "\n"
        return self._dump_frontmatter(frontmatter) + "\n" + body

    def _frontmatter(self, issue: Dict, generated_at: str) -> Dict[str, Any]:
        """概念文書のフロントマター辞書を構築する。空の任意項目は省略する。"""
        fields = issue.get("fields") or {}
        rendered = issue.get("renderedFields") or {}
        key = str(issue.get("key") or "")
        summary = str(fields.get("summary") or "No Summary")
        url = f"{self._base_url}/browse/{key}" if key else ""

        frontmatter: Dict[str, Any] = {"type": "Jira Issue", "title": summary}
        description = ""
        if not self._excluded("description"):
            description = summarize_description(
                self._converter.convert(rendered.get("description", fields.get("description", "")))
            )
        if description:
            frontmatter["description"] = description
        if url:
            frontmatter["resource"] = url
        if not self._excluded("labels"):
            tags = self._tags(fields.get("labels"))
            if tags:
                frontmatter["tags"] = tags
        if url:
            source: Dict[str, Any] = {"id": key, "resource": url, "title": summary}
            if not self._excluded("reporter"):
                author = _display_name(fields.get("reporter"))
                if author:
                    source["author"] = author
            if not self._excluded("updated"):
                last_modified = to_rfc3339(fields.get("updated"))
                if last_modified:
                    source["last_modified"] = last_modified
            frontmatter["sources"] = [source]
        frontmatter["generated"] = {"by": "process:j2m-export", "at": generated_at}

        # x-j2m-* 拡張キー。OKFの status（知識のライフサイクル）と課題状態を
        # 混同しないため、課題状態はこちらに置く。
        if key:
            frontmatter["x-j2m-issue-key"] = key
        project = fields.get("project")
        project_value = ""
        if isinstance(project, dict):
            project_value = str(project.get("key") or project.get("name") or "")
        elif project:
            project_value = str(project)
        if project_value:
            frontmatter["x-j2m-project"] = project_value
        self._add_x(frontmatter, "x-j2m-status", "status", fields.get("status"))
        self._add_x(frontmatter, "x-j2m-priority", "priority", fields.get("priority"))
        self._add_x(frontmatter, "x-j2m-assignee", "assignee", fields.get("assignee"))
        self._add_x(frontmatter, "x-j2m-reporter", "reporter", fields.get("reporter"))
        self._add_x_datetime(frontmatter, "x-j2m-created", "created", fields.get("created"))
        self._add_x_datetime(frontmatter, "x-j2m-updated", "updated", fields.get("updated"))
        self._add_x_datetime(frontmatter, "x-j2m-due-date", "duedate", fields.get("duedate"))
        self._add_x(frontmatter, "x-j2m-resolution", "resolution", fields.get("resolution"))
        return frontmatter

    def _add_x(self, frontmatter: Dict[str, Any], x_key: str, field_id: str, value: Any) -> None:
        """表示名系の x-j2m-* キーを、除外・空でなければ追加する。"""
        if self._excluded(field_id):
            return
        text = _display_name(value)
        if text:
            frontmatter[x_key] = text

    def _add_x_datetime(
        self, frontmatter: Dict[str, Any], x_key: str, field_id: str, value: Any
    ) -> None:
        """日時系の x-j2m-* キーを追加する。RFC 3339化できれば変換し、できなければ生値を残す。"""
        if self._excluded(field_id) or value is None or value == "":
            return
        frontmatter[x_key] = to_rfc3339(value) or str(value)

    def _write_index(self, bundle_dir: Path, entries: List[Tuple[str, Dict]]) -> Path:
        """束ルート index.md を書き出してパスを返す。"""
        index_path = bundle_dir / "index.md"
        index_path.write_text(self._index_document(entries), encoding="utf-8")
        return index_path

    def _index_document(self, entries: List[Tuple[str, Dict]]) -> str:
        """束ルート index.md（バンドルメタデータ＋相対リンク一覧）を生成する。"""
        frontmatter = {
            "okf_version": "0.3",
            "title": "Jira Issues",
            "description": f"Jiraチケット {len(entries)} 件を収録した OKF v0.3 バンドル。",
        }
        lines = ["# Jira Issues", ""]
        for filename, issue in entries:
            fields = issue.get("fields") or {}
            key = str(issue.get("key") or "")
            summary = str(fields.get("summary") or "No Summary")
            label = f"{key}: {summary}".replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")
            lines.append(f"* [{label}]({filename})")
        return self._dump_frontmatter(frontmatter) + "\n" + "\n".join(lines) + "\n"

    def _concept_filename(self, key: str, seen: Dict[str, int]) -> str:
        """概念文書のファイル名を決める。予約名 index.md / log.md は避ける。"""
        base = re.sub(r"[^0-9A-Za-z_-]", "-", str(key or "unknown"))
        if base in ("index", "log"):
            base = f"issue-{base}"
        count = seen.get(base, 0) + 1
        seen[base] = count
        if count == 1:
            return f"{base}.md"
        return f"{base}-{count}.md"

    def _resolve_bundle_dir(
        self, proj_keys: List[str], labels: List[str], jql: Optional[str]
    ) -> Path:
        """バンドル用サブディレクトリを解決する。

        overwrite=False で同名バンドルが既にある場合は、従来形式と同じ
        タイムスタンプSuffixを付けた別バンドルにする。
        """
        stem = get_combined_filename(self._output_dir, proj_keys, labels, jql, "", 1).stem
        bundle_dir = Path(self._output_dir) / f"{stem}_okf"
        if self._overwrite or not bundle_dir.exists():
            return bundle_dir
        suffix = datetime.datetime.now().strftime("_%y%m%d_%H%M%S")
        candidate = Path(self._output_dir) / f"{stem}_okf{suffix}"
        counter = 2
        while candidate.exists():
            candidate = Path(self._output_dir) / f"{stem}_okf{suffix}_{counter}"
            counter += 1
        return candidate

    @staticmethod
    def _tags(labels: Any) -> List[str]:
        """ラベル一覧を tags 用に整える（空要素除去・重複除去・順序保持）。"""
        tags: List[str] = []
        if isinstance(labels, (list, tuple)):
            for label in labels:
                value = str(label or "").strip()
                if value and value not in tags:
                    tags.append(value)
        return tags

    @staticmethod
    def _dump_frontmatter(frontmatter: Dict[str, Any]) -> str:
        """フロントマター辞書を YAML ブロック文字列にする。"""
        dumped = yaml.dump(
            frontmatter,
            Dumper=_OkfYamlDumper,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
            width=1000000,
        )
        return f"---\n{dumped}---\n"

    @staticmethod
    def _now_rfc3339() -> str:
        """現在時刻を RFC 3339（UTC、秒精度）で返す。"""
        return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
