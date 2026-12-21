import json
from zipfile import ZipFile

import pytest

from meetingkit import pipeline, teams
from meetingkit.config import Config
from meetingkit.prompt import build_minutes_prompt
from meetingkit.webui import server


@pytest.fixture
def meeting(tmp_path, monkeypatch):
    root = tmp_path / "meetings"
    session = root / "example"
    session.mkdir(parents=True)
    state = server.UiState()
    state.cfg = Config(output_dir=str(root), api_key="test")
    monkeypatch.setattr(server, "_state", state)
    monkeypatch.setattr(server, "_spawn", lambda fn, *args: fn(*args))
    return session


def test_docx_runs_breaks_and_unpadded_milliseconds(tmp_path):
    path = tmp_path / "teams.docx"
    with ZipFile(path, "w") as file:
        file.writestr("word/document.xml", """<w:document xmlns:w="urn:test"><w:body>
          <w:p><w:r><w:t>0:18:23.38 --&gt; 0:18:23.158</w:t><w:br/><w:t>Alex </w:t></w:r>
          <w:r><w:t>Lee</w:t><w:br/><w:t>开始</w:t><w:t>讨论。</w:t></w:r></w:p>
          </w:body></w:document>""")
    assert teams.parse(path) == [dict(name="Alex Lee", begin_ms=1103038, end_ms=1103158, text="开始讨论。")]


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-16", "gb18030"])
def test_text_formats_and_multiline(tmp_path, encoding):
    path = tmp_path / "脚本.txt"
    path.write_text("会议记录\n林悦  0:12\n今天先\n确认进度。\n00:14 陈卓\n预计周五交付。", encoding=encoding)
    first, second = teams.parse(path)
    assert first["text"] == "今天先 确认进度。"
    assert first["end_ms"] == second["begin_ms"] == 14000
    assert second["name"] == "陈卓"


def test_supplement_after_recording_and_regenerate(meeting, monkeypatch):
    script = meeting.parent.parent / "附加.txt"
    script.write_text("0:0:3.2 --> 0:0:6.2\nAlex Lee\n我们先核对交付清单。\n"
                      "0:0:7.2 --> 0:0:12.2\n张三\n下星期五发出。\n"
                      "0:0:13.2 --> 0:0:15.2\nAlex Lee\n我会通知对方。", encoding="utf-8")
    minutes = meeting / pipeline.MINUTES_MD
    minutes.write_text("# 人工整理的稿件", encoding="utf-8")
    pipeline.save_session_metadata(meeting, attendees=["Alec Lee", "张山"])
    (meeting / pipeline.TRANSCRIPT_MD).write_text("未校准", encoding="utf-8")
    raw = meeting / pipeline.TRANSCRIPT_JSON
    raw.write_text(json.dumps({"sentences": [
        dict(begin_ms=93000, end_ms=96100, text="我们先核对交付清单", speaker_id=4),
        dict(begin_ms=97200, end_ms=102000, text="下周五寄给客户", speaker_id=0),
        dict(begin_ms=103000, end_ms=105000, text="午餐吃什么", speaker_id=1),
    ]}), encoding="utf-8")
    original = raw.read_bytes()
    calls = []

    def match(payload, **kwargs):
        assert kwargs["model"] == "qwen3.7-plus"
        assert [s[0] for s in payload["asr"]] == [1, 2]
        assert payload["teams"][0][1] == 93000
        return {1: 1, 2: None}

    def correct(batch, **kwargs):
        assert kwargs["model"] == "qwen3.7-plus"
        assert batch[0]["teams"] == "下星期五发出。"
        assert batch[0]["asr"] == "下周五寄给客户"
        return {1: "下周五寄给客户。"}

    def generate(text, **kwargs):
        calls.append((text, kwargs))
        return "# 交付例会"

    monkeypatch.setattr(server.llm_mod, "match_turns", match)
    monkeypatch.setattr(server.llm_mod, "correct_turns", correct)
    monkeypatch.setattr(server.llm_mod, "generate_minutes", generate)
    api = server.Api()
    assert api.regenerate_minutes(str(minutes), "standard", str(script))["ok"]
    assert server._state.phase == "done", server._state.error
    assert raw.read_bytes() == original
    assert calls[0][1]["attendees"] == ["Alex Lee", "张三"]
    assert calls[0][1]["model"] == "qwen3.8-flash"
    assert calls[0][1]["previous_draft"] == "# 人工整理的稿件"
    assert "下周五寄给客户。" in calls[0][0] and "午餐吃什么" in calls[0][0]
    assert "我会通知对方" in calls[0][0]
    assert api.get_speaker_mapping(str(minutes))["mapping"] == {"1": "Alex Lee", "2": "张三"}
    segments = api.get_meeting_segments(str(minutes))["segments"]
    assert segments[0]["begin"] == 93 and segments[1]["speaker"] == "张三"
    assert next(x for x in segments if x["text"] == "午餐吃什么")["speaker"].startswith("说话人")
    assert next((meeting / pipeline.MINUTES_HISTORY_DIR).glob("*.md")).read_text(encoding="utf-8") == "# 人工整理的稿件"
    script.unlink()
    assert api.regenerate_minutes(str(minutes), "detailed")["ok"]
    assert calls[1][0] == calls[0][0] and "previous_draft" not in calls[1][1]
    assert calls[1][1]["teams_calibrated"]
    assert calls[1][1]["model"] == "qwen3.7-plus"


def test_initial_import_uses_teams_names_and_one_asr(meeting, monkeypatch):
    script = meeting.parent.parent / "会议.txt"
    script.write_text("0:0:0.000 --> 0:0:5.000\n林悦\n本周交付时间不变。", encoding="utf-8")
    media = script.with_suffix(".mp4")
    media.write_bytes(b"video")
    calls = []

    def asr(*args, **kwargs):
        calls.append("asr")
        return {"sentences": [dict(begin_ms=84000, end_ms=89000, speaker_id=-1, text="本周交付时间不变。")]}

    def generate(text, **kwargs):
        calls.append("generate")
        assert kwargs["attendees"] == ["林悦"] and kwargs["teams_calibrated"]
        assert "林悦" in text
        return "# 已校准"

    path = pipeline.run_pipeline(media, server._state.cfg, session_dir=meeting,
                                 teams_cues=teams.parse(script), transcribe_fn=asr, minutes_fn=generate)
    assert calls == ["asr", "generate"]
    assert server.Api().get_minutes(str(path))["teams"]
    assert (meeting / teams.FILE).is_file()
    assert "逐字保留姓名" in build_minutes_prompt("原文", ["林悦"], teams_calibrated=True)[1]["content"]


def test_invalid_or_unrelated_material_does_not_replace_files(meeting, monkeypatch):
    api = server.Api()
    script = meeting / "test.txt"
    script.write_text("无时间戳", encoding="utf-8")
    assert not api.process_file(str(script), "", "brief", str(script))["ok"]
    assert server._state.phase == "idle"
    minutes = meeting / pipeline.MINUTES_MD
    minutes.write_text("# 初稿", encoding="utf-8")
    (meeting / pipeline.TRANSCRIPT_MD).write_text("旧稿", encoding="utf-8")
    (meeting / pipeline.TRANSCRIPT_JSON).write_text(json.dumps({"sentences": [
        dict(begin_ms=3000, end_ms=6000, speaker_id=0, text="完全不同的议题")
    ]}), encoding="utf-8")
    script.write_text("0:0:3 --> 0:0:6\n李明\n午餐吃什么", encoding="utf-8")
    monkeypatch.setattr(server.llm_mod, "match_turns", lambda *a, **k: {0: None})
    assert api.regenerate_minutes(str(minutes), "brief", str(script))["ok"]
    assert server._state.phase == "error"
    assert minutes.read_text(encoding="utf-8") == "# 初稿"
    assert not (meeting / teams.CALIBRATED).exists()
    assert (meeting / pipeline.TRANSCRIPT_MD).read_text(encoding="utf-8") == "旧稿"


def test_cleanup_selection_and_boundaries(meeting):
    api = server.Api()
    other = meeting.parent / "other"
    other.mkdir()
    for folder in (meeting, other):
        (folder / pipeline.MINUTES_MD).write_text("# 标题\n\n预览正文", encoding="utf-8")
        (folder / pipeline.AUDIO_WAV).write_bytes(b"mixed")
        (folder / "track_mic.wav").write_bytes(b"mic")
        (folder / "custom.wav").write_bytes(b"personal")
    rows = api.list_cleanup_sessions()["sessions"]
    assert len(rows) == 2 and all("预览正文" in x["preview"] for x in rows)
    assert api.cleanup_selected("session_raw", [str(meeting)])["freed_bytes"] == 3
    assert (meeting / pipeline.AUDIO_WAV).is_file() and (other / "track_mic.wav").is_file()
    assert api.cleanup_selected("session_all", [str(meeting), str(other)])["freed_bytes"] == 13
    assert (other / "custom.wav").is_file()
    server._state.phase = "recording"
    assert not api.cleanup_selected("meeting", [str(meeting)])["ok"]
    assert meeting.is_dir()
    server._state.phase = "idle"
    result = api.cleanup_selected("meeting", [str(meeting), str(meeting.parent), str(other / "nested")])
    assert result["completed"] == [str(meeting)] and len(result["errors"]) == 2
    assert other.is_dir() and not meeting.exists()
    assert len(api.list_sessions()["sessions"]) == 1


def test_staged_write_failure_restores_every_original(meeting, monkeypatch):
    from pathlib import Path

    minutes = meeting / pipeline.MINUTES_MD
    minutes.write_text("保留初稿", encoding="utf-8")
    transcript = meeting / pipeline.TRANSCRIPT_MD
    transcript.write_text("旧转写", encoding="utf-8")
    replace = Path.replace

    def fail_once(src, target):
        if target == minutes:
            raise PermissionError("文件被占用")
        return replace(src, target)

    monkeypatch.setattr(Path, "replace", fail_once)
    with pytest.raises(PermissionError):
        pipeline.store_minutes(meeting, "新稿", {pipeline.TRANSCRIPT_MD: "新转写", teams.FILE: "[]"})
    assert minutes.read_text(encoding="utf-8") == "保留初稿"
    assert transcript.read_text(encoding="utf-8") == "旧转写"
    assert not (meeting / teams.FILE).exists()
    assert not (meeting / "proofreading.json").exists()


def test_language_model_requests_and_authoritative_attendee_line(monkeypatch):
    from types import SimpleNamespace
    from meetingkit.cloud import llm

    replies = iter(['{"0":1,"1":null}', '{"1":"确认时间。"}',
                    '# 周会\n\n## 基本信息\n- 参会人：张山\n', '{"corrections":[],"uncertain":[]}'])
    requests = []

    def create(**kwargs):
        requests.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=next(replies)))])

    monkeypatch.setattr(llm, "OpenAI", lambda **kw: SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    monkeypatch.setattr(llm, "read_workspace", lambda: {})
    options = dict(api_key="test", model="qwen3.7-plus", base_url="")
    assert llm.match_turns({}, **options) == {0: 1, 1: None}
    assert llm.correct_turns([], **options) == {1: "确认时间。"}
    generated = llm.generate_minutes("校准原话", attendees=["张三"], teams_calibrated=True,
                                     previous_draft="旧纪要", **options)
    assert "参会人：张三" in generated and "张山" not in generated
    assert "旧纪要" in requests[2]["messages"][1]["content"]
    assert "校准原话" in requests[2]["messages"][1]["content"]
    assert len(requests) == 4
    assert all(r["extra_body"] == {"enable_thinking": False} for r in requests)
