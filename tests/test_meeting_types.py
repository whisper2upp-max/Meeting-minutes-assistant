"""Cover meeting type, granularity and speaker formatting independently."""
import pytest

from meetingkit import pipeline
from meetingkit.config import Config
from meetingkit.prompt import (DETAIL_LEVELS, MEETING_TYPES, TEMPLATES, build_minutes_prompt,
                               format_minutes_sections, normalize_meeting_type)
from meetingkit.webui import server


@pytest.mark.parametrize("kind", ["general", "training", "report", "discussion"])
@pytest.mark.parametrize("level", ["brief", "standard", "detailed"])
def test_independent_prompt_choices(kind, level):
    prompt = build_minutes_prompt("测试", meeting_type=kind, detail_level=level)[1]["content"]
    assert MEETING_TYPES[kind] in prompt
    assert DETAIL_LEVELS[level]["label"] in prompt
    assert prompt.endswith(TEMPLATES[kind][level])
    assert "正文不加圆点" in prompt
    assert "依赖" not in prompt
    if kind != "general":
        assert "## 会议决议" not in prompt
    if level == "standard":
        assert "## 风险与待确认" not in prompt
    if kind == "report":
        assert "提问" in prompt and "答复" in prompt
    if kind == "training":
        assert "主讲人" in prompt and "时间" in prompt
    if kind == "discussion":
        assert "支持或反对" in prompt and "回应" in prompt


@pytest.mark.parametrize("level", ["brief", "standard", "detailed"])
def test_report_groups_views_and_names_questions_by_subject(level):
    prompt = build_minutes_prompt("测试", attendees=["陈卓", "许宁"], meeting_type="report",
                                  detail_level=level)[1]["content"]
    assert "姓名：观点" in prompt and "保留原说话人编号" in prompt
    assert "没有问答就省略" in prompt
    template = TEMPLATES["report"][level]
    assert [line for line in template.splitlines() if line.startswith("- **")] == [
        "- **汇报内容**", "- **主要观点**", "- **具体问题？**"]
    assert template.count("## Follow-up\n") == 1
    raw = """### 交接班
- **汇报内容**
  - 有三张重复派单。
- **主要观点**
  - 陈卓：先复查。
  - 许宁：建议暂缓上线。
- **涉及哪些班次？**
  - 许宁：夜班也有吗？
  - 陈卓：有一张。
- **何时复测？**
  - 许宁：今天能完成吗？
  - 会上未答。
## Follow-up
| 事项 | 负责人 |
|---|---|
| 复查 | 陈卓 |
"""
    result = format_minutes_sections(raw, "report", level)
    assert result.count("- ") == 4
    assert "- **主要观点**  \n  陈卓：先复查。  \n  许宁：建议暂缓上线。" in result
    assert "- **涉及哪些班次？**  \n  许宁：夜班也有吗？  \n  陈卓：有一张。" in result
    assert "- **何时复测？**  \n  许宁：今天能完成吗？  \n  会上未答。\n## Follow-up" in result
    assert format_minutes_sections(result, "report", level) == result


def test_markdown_label_wrap_and_risk_section():
    raw = """## 议题讨论
### 议题 1
- **主要观点**：
  - 陈卓建议先检查。
  - 许宁要求重放。

- **关键事实：**共三张工单。
- 讨论结论：明天验证。

## 会议决议
1. 先验证。
## 待办事项
| 事项 | 负责人 | 期限 |
|---|---|---|
| 回测 | 许宁 | 明天 |
## 风险与待确认
无
"""
    normalized = format_minutes_sections(raw, "general", "standard")
    assert "- **主要观点**  \n  陈卓建议先检查。  \n  许宁要求重放。" in normalized
    assert "- **关键事实**  \n  共三张工单。" in normalized
    assert "## 风险与待确认" not in normalized
    assert "1. 先验证。" in normalized and "| 回测 | 许宁 | 明天 |" in normalized
    assert format_minutes_sections(normalized, "general", "standard") == normalized
    assert "## 风险与待确认" in format_minutes_sections(raw, "general", "brief")


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("MEETINGKIT_HOME", str(tmp_path / "config"))
    state = server.UiState()
    state.cfg = Config(output_dir=str(tmp_path / "sessions"), api_key="test")
    monkeypatch.setattr(server, "_state", state)
    monkeypatch.setattr(server, "IS_MACOS", False)
    return server.Api()


def test_record_and_import_independent_inputs(tmp_path, api, monkeypatch):
    monkeypatch.setattr(server, "_spawn", lambda *args: None)
    assert api.start_recording(detail_level="detailed", meeting_type="training")["ok"]
    assert (server._state.meeting_type, server._state.meeting_detail_level) == ("training", "detailed")
    server._state.phase = "idle"
    media = tmp_path / "file.mp4"
    media.write_bytes(b"test")
    assert api.process_file(str(media), "", "standard", "", "discussion")["ok"]
    assert (server._state.meeting_type, server._state.meeting_detail_level) == ("discussion", "standard")


def test_preserve_type_on_regeneration_and_restore_on_failure(tmp_path, api, monkeypatch):
    cfg = server._state.cfg
    source = tmp_path / "meeting.mp4"
    source.write_bytes(b"test")
    calls = []

    def generate(text, **kwargs):
        calls.append((kwargs["meeting_type"], kwargs["detail_level"]))
        return "# 会议纪要"

    def transcribe(*args, **kwargs):
        return {"sentences": [dict(text="今天汇报进度", begin_ms=0, end_ms=2500, speaker_id=0)]}

    minutes = pipeline.run_pipeline(source, cfg, transcribe_fn=transcribe, minutes_fn=generate,
                                    meeting_type="report", detail_level="brief")
    assert api.get_minutes(str(minutes))["meeting_type"] == "report"
    assert api.list_sessions()["sessions"][0]["meeting_type"] == "report"
    monkeypatch.setattr(server, "_spawn", lambda fn, *args: fn(*args))
    monkeypatch.setattr(server.llm_mod, "generate_minutes", generate)
    api.regenerate_minutes(str(minutes), "standard")
    api.regenerate_minutes(str(minutes), "detailed", "", "discussion")
    assert calls == [("report", "brief"), ("report", "standard"), ("discussion", "detailed")]
    assert api.get_minutes(str(minutes))["meeting_type"] == "discussion"
    monkeypatch.setattr(server.llm_mod, "generate_minutes", lambda *args, **kwargs: "")
    api.regenerate_minutes(str(minutes), "brief", "", "training")
    assert server._state.phase == "error"
    assert api.get_minutes(str(minutes))["meeting_type"] == "discussion"
    assert api.get_minutes(str(minutes))["detail_level"] == "detailed"


def test_old_sessions_and_unknown_values_use_general(tmp_path):
    assert pipeline.load_session_metadata(tmp_path)["meeting_type"] == "general"
    assert normalize_meeting_type("missing") == "general"
