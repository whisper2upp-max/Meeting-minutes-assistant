"""Exercise real SDK request building with offline HTTP responses."""
import json
from types import SimpleNamespace

import pytest
import requests

from meetingkit.cloud import transcribe
from meetingkit.config import load_config


def test_saved_credentials_and_gateway_survive_sdk_upgrade(tmp_path, monkeypatch):
    monkeypatch.setenv("MEETINGKIT_HOME", str(tmp_path))
    config = tmp_path / "config.toml"
    original = '[api]\nkey = "sk-existing-test"\nhost = "https://company.example"\n[output]\ndir = "saved-meetings"\n'
    config.write_text(original, encoding="utf-8")
    cfg = load_config()
    audio = tmp_path / "sample.wav"
    audio.write_bytes(b"offline-test")
    (tmp_path / "workspace.json").write_text(json.dumps({"terms": [
        {"to": "AFRC", "mistakes": ["AFC"], "aliases": ["FRC"], "meaning": "内部释义"},
        {"to": "afrc"}, {"to": "BTC"}, {"to": "风险复核"},
        {"to": "长" * 16}, {"to": "one two three four five six seven eight"},
    ]}))
    seen = []

    def request(self, method, url, **kwargs):
        seen.append((method.upper(), url, kwargs))
        if url.endswith("/uploads"):
            payload = {"output": {
                "oss_access_key_id": "test", "signature": "test", "policy": "test",
                "upload_dir": "test", "x_oss_object_acl": "private",
                "x_oss_forbid_overwrite": "true", "upload_host": "https://storage.example"}}
        elif url == "https://storage.example":
            payload = {}
        elif url.endswith("/services/audio/asr/transcription"):
            payload = {"output": {"task_id": "test-task", "task_status": "PENDING"}}
        elif url.endswith("/tasks/test-task"):
            payload = {"usage": {"input_tokens": 78, "output_tokens": 16},
                       "output": {"task_id": "test-task", "task_status": "SUCCEEDED",
                                  "results": [{"transcription_url": "https://result.example"}]}}
        elif url == "https://result.example":
            payload = {"transcripts": [{"sentences": [{"text": "测试成功", "speaker_id": 0}]}]}
        else:
            raise AssertionError(f"Unexpected SDK endpoint: {url}")
        response = requests.Response()
        response.status_code = 200
        response.headers["content-type"] = "application/json"
        response._content = json.dumps(payload).encode()
        return response

    monkeypatch.setattr(requests.Session, "request", request)
    monkeypatch.setattr(transcribe.time, "sleep", lambda _: None)
    # Same running application can switch between gateways without cached endpoints.
    for host in (cfg.dashscope_base_url(), "https://other.example/api/v1"):
        enabled = host == cfg.dashscope_base_url()
        result = transcribe.transcribe_file(audio, api_key=cfg.effective_api_key(), base_url=host,
                                            glossary_hotwords=enabled)
        assert result["sentences"][0]["text"] == "测试成功"
        calls = [c for c in seen if c[1].startswith(host)]
        assert len(calls) == 3  # policy, submit, poll
        for _, _, options in calls:
            assert options["headers"]["Authorization"] == "Bearer sk-existing-test"
        submit = calls[1][2]
        assert submit["headers"]["X-DashScope-OssResourceResolve"] == "enable"
        body = submit.get("json") or json.loads(submit["data"])
        assert result["usage"] == {"input_tokens": 78, "output_tokens": 16}
        assert body["model"] == result["model"] == "qwen-audio-3.1-asr-flash-filetrans"
        assert submit["headers"]["X-DashScope-Async"] == "enable"
        assert body["parameters"]["channel_id"] == [0]
        assert "disfluency_removal_enabled" not in body["parameters"]
        assert body["parameters"]["diarization_enabled"]
        if enabled:
            assert body["parameters"]["vocabulary"] == {"AFRC": 4, "BTC": 4, "风险复核": 4}
        else:
            assert "vocabulary" not in body["parameters"]
    assert config.read_text(encoding="utf-8") == original


@pytest.mark.parametrize("model, error, expected", [
    ("qwen-audio-3.1-asr-flash-filetrans", "unsupported vocabulary", [True, False]),
    ("qwen-audio-3.1-asr-flash-filetrans", "unsupported audio codec", [True]),
])
def test_only_retry_an_explicit_hotword_rejection(tmp_path, monkeypatch, model, error, expected):
    uploads, submissions, logs = [], [], []
    monkeypatch.setattr(transcribe, "read_workspace", lambda: {"terms": [{"to": "AFRC"}]})
    monkeypatch.setattr(transcribe, "upload_audio", lambda path, **kw: uploads.append(path) or "oss://test")

    def submit(**params):
        assert params["file_urls"] == ["oss://test"] and params["diarization_enabled"]
        submissions.append("vocabulary" in params)
        return SimpleNamespace(status_code=400, message=error)

    sdk = {"Transcription": SimpleNamespace(async_call=submit)}
    monkeypatch.setattr(transcribe, "_sdk", lambda _: sdk)
    with pytest.raises(transcribe.TranscribeError, match=error):
        transcribe.transcribe_file(tmp_path, model=model, api_key="test",
                                   progress=lambda stage, line: logs.append(line))
    assert submissions == expected and len(uploads) == 1
    assert "AFRC" not in "".join(logs)


def test_invalid_or_empty_workspace_does_not_block_asr(tmp_path, monkeypatch):
    monkeypatch.setenv("MEETINGKIT_HOME", str(tmp_path))
    assert transcribe._glossary_vocabulary(None) == {}
    (tmp_path / "workspace.json").write_text('{"terms":[{}]}')
    assert transcribe._glossary_vocabulary(None) == {}
