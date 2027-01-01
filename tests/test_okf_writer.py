"""OKF v0.3 出力（okf_writer / 設定連携）のテスト。"""

import sys

import pytest
import yaml

from j2m_export.cli import NON_IGNORABLE_IDS, format_issue_md
from j2m_export.config import Config
from j2m_export.converter import MarkdownConverter
from j2m_export.okf_writer import OkfWriter, to_rfc3339

BASE_URL = "https://jira.example.com"
GENERATED_AT = "2027-01-01T00:00:00Z"


def make_issue(**field_overrides):
    """テスト用チケット辞書を作る。"""
    fields = {
        "summary": "ログイン画面でエラーが発生する",
        "project": {"key": "PROJ", "name": "サンプルプロジェクト"},
        "status": {"name": "Open"},
        "priority": {"name": "High"},
        "assignee": {"displayName": "山田 太郎"},
        "reporter": {"displayName": "佐藤 次郎"},
        "created": "2024-01-01T10:00:00.000+0900",
        "updated": "2024-01-02T15:30:00.000+0900",
        "duedate": "2024-01-31",
        "resolution": None,
        "labels": ["bug", "login", "bug"],
        "description": "ログインボタンをクリックすると、500エラーが発生します。",
        "comment": {"comments": []},
    }
    fields.update(field_overrides)
    return {"key": "PROJ-123", "fields": fields, "names": {}, "schema": {}}


def make_writer(tmp_path=None, **kwargs):
    """テスト用OkfWriterを作る。"""
    converter = MarkdownConverter(BASE_URL)
    exclude = kwargs.pop("exclude_fields", [])
    return OkfWriter(
        output_dir=str(tmp_path or "output"),
        base_url=BASE_URL,
        converter=converter,
        body_formatter=lambda issue: format_issue_md(issue, converter, BASE_URL, exclude),
        exclude_fields=exclude,
        non_ignorable_ids=NON_IGNORABLE_IDS,
        generated_at=GENERATED_AT,
        **kwargs,
    )


def parse_frontmatter(document):
    """概念文書のフロントマターを辞書として取り出す。"""
    assert document.startswith("---\n")
    _, frontmatter, _ = document.split("---\n", 2)
    return yaml.safe_load(frontmatter)


class TestToRfc3339:
    """Jira日時からRFC 3339への変換テスト。"""

    def test_jira_format_with_millis(self):
        assert to_rfc3339("2024-01-01T10:00:00.000+0900") == "2024-01-01T10:00:00+09:00"

    def test_fractional_seconds_kept(self):
        assert to_rfc3339("2024-01-01T10:00:00.500+0900") == "2024-01-01T10:00:00.5+09:00"

    def test_already_rfc3339(self):
        assert to_rfc3339("2024-01-01T10:00:00+09:00") == "2024-01-01T10:00:00+09:00"
        assert to_rfc3339("2024-01-01T01:00:00Z") == "2024-01-01T01:00:00+00:00"

    def test_date_only(self):
        assert to_rfc3339("2024-01-31") == "2024-01-31"

    def test_unconvertible(self):
        assert to_rfc3339("not-a-date") is None
        assert to_rfc3339("2024-01-01T10:00:00") is None  # タイムゾーン不明
        assert to_rfc3339("") is None
        assert to_rfc3339(None) is None


class TestFrontmatter:
    """概念文書フロントマターのテスト。"""

    def test_full_frontmatter(self):
        document = make_writer().format_issue_document(make_issue())
        fm = parse_frontmatter(document)
        assert fm["type"] == "Jira Issue"
        assert fm["title"] == "ログイン画面でエラーが発生する"
        assert fm["description"] == "ログインボタンをクリックすると、500エラーが発生します。"
        assert fm["resource"] == "https://jira.example.com/browse/PROJ-123"
        assert fm["tags"] == ["bug", "login"]
        assert fm["sources"] == [
            {
                "id": "PROJ-123",
                "resource": "https://jira.example.com/browse/PROJ-123",
                "title": "ログイン画面でエラーが発生する",
                "author": "佐藤 次郎",
                "last_modified": "2024-01-02T15:30:00+09:00",
            }
        ]
        assert fm["generated"] == {"by": "process:j2m-export", "at": GENERATED_AT}
        assert fm["x-j2m-issue-key"] == "PROJ-123"
        assert fm["x-j2m-project"] == "PROJ"
        assert fm["x-j2m-status"] == "Open"
        assert fm["x-j2m-priority"] == "High"
        assert fm["x-j2m-assignee"] == "山田 太郎"
        assert fm["x-j2m-reporter"] == "佐藤 次郎"
        assert fm["x-j2m-created"] == "2024-01-01T10:00:00+09:00"
        assert fm["x-j2m-updated"] == "2024-01-02T15:30:00+09:00"
        assert fm["x-j2m-due-date"] == "2024-01-31"
        # 捏造・混同回避: status / verified / stale_after は書かない
        assert "status" not in fm
        assert "verified" not in fm
        assert "stale_after" not in fm
        # resolution が無い場合は省略
        assert "x-j2m-resolution" not in fm

    def test_body_reuses_traditional_format_without_separator(self):
        document = make_writer().format_issue_document(make_issue())
        body = document.split("---\n", 2)[2]
        assert body.lstrip().startswith("# ログイン画面でエラーが発生する")
        assert "- **Key**: PROJ-123" in body
        assert "## Description" in body

    def test_unconvertible_datetime_falls_back_to_raw(self):
        issue = make_issue(updated="不明な日時")
        fm = parse_frontmatter(make_writer().format_issue_document(issue))
        assert fm["x-j2m-updated"] == "不明な日時"
        assert "last_modified" not in fm["sources"][0]

    def test_exclude_fields(self):
        writer = make_writer(exclude_fields=["priority", "reporter", "labels", "updated"])
        fm = parse_frontmatter(writer.format_issue_document(make_issue()))
        assert "x-j2m-priority" not in fm
        assert "x-j2m-reporter" not in fm
        assert "x-j2m-updated" not in fm
        assert "tags" not in fm
        assert "author" not in fm["sources"][0]
        assert "last_modified" not in fm["sources"][0]

    def test_non_ignorable_fields_ignore_exclude(self):
        writer = make_writer(exclude_fields=["status", "assignee", "created"])
        fm = parse_frontmatter(writer.format_issue_document(make_issue()))
        assert fm["x-j2m-status"] == "Open"
        assert fm["x-j2m-assignee"] == "山田 太郎"
        assert fm["x-j2m-created"] == "2024-01-01T10:00:00+09:00"

    def test_numeric_like_summary_stays_string(self):
        fm = parse_frontmatter(make_writer().format_issue_document(make_issue(summary="0.3")))
        assert fm["title"] == "0.3"
        assert isinstance(fm["title"], str)


class TestBundleWrite:
    """バンドル書き出しのテスト。"""

    def test_write_bundle_with_index(self, tmp_path):
        writer = make_writer(tmp_path)
        paths = writer.write([make_issue()], proj_keys=["PROJ"], labels=[])
        bundle = tmp_path / "【PROJ】 and (all)_okf"
        assert writer.bundle_dir == bundle
        assert (bundle / "PROJ-123.md").exists()
        index = (bundle / "index.md").read_text(encoding="utf-8")
        fm = parse_frontmatter(index)
        assert fm["okf_version"] == "0.3"
        assert isinstance(fm["okf_version"], str)
        assert "1 件" in fm["description"]
        assert "[PROJ-123: ログイン画面でエラーが発生する](PROJ-123.md)" in index
        assert paths[0] == str(bundle / "index.md")
        assert writer.exported_count == 1

    def test_existing_bundle_gets_suffix_without_overwrite(self, tmp_path):
        make_writer(tmp_path).write([make_issue()], proj_keys=["PROJ"], labels=[])
        writer = make_writer(tmp_path, overwrite=False)
        writer.write([make_issue()], proj_keys=["PROJ"], labels=[])
        assert writer.bundle_dir != tmp_path / "【PROJ】 and (all)_okf"
        assert "_okf_" in writer.bundle_dir.name

    def test_overwrite_reuses_bundle(self, tmp_path):
        make_writer(tmp_path).write([make_issue()], proj_keys=["PROJ"], labels=[])
        writer = make_writer(tmp_path, overwrite=True)
        writer.write([make_issue()], proj_keys=["PROJ"], labels=[])
        assert writer.bundle_dir == tmp_path / "【PROJ】 and (all)_okf"

    def test_duplicate_keys_get_numbered(self, tmp_path):
        writer = make_writer(tmp_path)
        writer.write([make_issue(), make_issue()], proj_keys=["PROJ"], labels=[])
        assert (writer.bundle_dir / "PROJ-123.md").exists()
        assert (writer.bundle_dir / "PROJ-123-2.md").exists()

    def test_stop_threshold_truncates(self, tmp_path):
        writer = make_writer(tmp_path, stop_threshold_mb=0.000001)
        writer.write([make_issue()], proj_keys=["PROJ"], labels=[])
        assert writer.exported_count == 0
        index = (writer.bundle_dir / "index.md").read_text(encoding="utf-8")
        assert "0 件" in parse_frontmatter(index)["description"]


class TestConfigOutputFormat:
    """output_format 設定連携のテスト。"""

    def _load(self, monkeypatch, tmp_path, config_text, argv):
        config_path = tmp_path / "j2m_config.yaml"
        config_path.write_text(config_text, encoding="utf-8")
        monkeypatch.setattr(sys, "argv", ["j2m_export", "--config", str(config_path)] + argv)
        config = Config()
        config.load()
        return config

    def test_default_is_markdown(self, monkeypatch, tmp_path):
        config = self._load(
            monkeypatch, tmp_path,
            'base_url: "https://jira.example.com"\ntoken: "x"\nproj_keys: ["PROJ"]\n', [],
        )
        config.validate()
        assert config.output_format == "markdown"

    def test_config_file_okf(self, monkeypatch, tmp_path):
        config = self._load(
            monkeypatch, tmp_path,
            'base_url: "https://jira.example.com"\ntoken: "x"\nproj_keys: ["PROJ"]\noutput_format: "okf"\n',
            [],
        )
        config.validate()
        assert config.output_format == "okf"

    def test_cli_overrides_config(self, monkeypatch, tmp_path):
        config = self._load(
            monkeypatch, tmp_path,
            'base_url: "https://jira.example.com"\ntoken: "x"\nproj_keys: ["PROJ"]\noutput_format: "okf"\n',
            ["--output-format", "markdown"],
        )
        config.validate()
        assert config.output_format == "markdown"

    def test_invalid_output_format_rejected(self, monkeypatch, tmp_path):
        config = self._load(
            monkeypatch, tmp_path,
            'base_url: "https://jira.example.com"\ntoken: "x"\nproj_keys: ["PROJ"]\noutput_format: "yaml"\n',
            [],
        )
        with pytest.raises(ValueError):
            config.validate()


def test_exclude_description_and_comment():
    """description / comment の除外がフロントマターと本文の両方に効くこと。"""
    issue = make_issue(
        comment={"comments": [{"author": {"displayName": "山田 太郎"},
                                "created": "2024-01-02T11:00:00.000+0900",
                                "body": "調査中です。"}]}
    )
    writer = make_writer(exclude_fields=["description", "comment"])
    document = writer.format_issue_document(issue)
    fm = parse_frontmatter(document)
    assert "description" not in fm
    assert "## Description" not in document
    assert "## Comments" not in document
    assert "調査中です" not in document
