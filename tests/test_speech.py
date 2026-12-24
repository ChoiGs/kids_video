import base64
import json
from pathlib import Path

import httpx
import pytest

from kids_numbers import speech
from kids_numbers.speech import SpeechError, voice_scenes


def spoken(text: str) -> dict:
    """ElevenLabs 응답. 글자마다 0.1초씩 말한다."""
    return {
        "audio_base64": base64.b64encode(b"mp3").decode(),
        "alignment": {
            "characters": list(text),
            "character_start_times_seconds": [i / 10 for i in range(len(text))],
            "character_end_times_seconds": [(i + 1) / 10 for i in range(len(text))],
        },
    }


def test_voice_scenes_makes_only_changed_scenes(tmp_path: Path) -> None:
    calls: list[tuple[str, str, str]] = []

    def speak(text: str, before: str, after: str) -> dict:
        calls.append((text, before, after))
        return spoken(text)

    first, second = voice_scenes(["숫자 일이에요.", " 하나! "], speak, folder=tmp_path)
    assert calls == [("숫자 일이에요.", "", "하나!"), ("하나!", "숫자 일이에요.", "")]
    assert (second.text, second.length) == ("하나!", pytest.approx(0.3))
    assert first.audio.read_bytes() == b"mp3"

    voice_scenes(["숫자 일이에요.", "하나!"], speak, folder=tmp_path)
    assert len(calls) == 2  # 다시 실행하면 받아 둔 음성을 쓴다
    voice_scenes(["숫자 일이에요.", "둘!"], speak, folder=tmp_path)
    assert calls[2:] == [("둘!", "숫자 일이에요.", "")]  # 바뀐 장면만 새로 만든다


def test_speak_sends_text_and_reports_errors() -> None:
    replies = [
        httpx.Response(200, json=spoken("안녕")),
        httpx.Response(402, json={"detail": {"message": "Not enough credits"}}),
        httpx.Response(200, json=spoken("다른 글")),
    ]
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return replies.pop(0)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    assert speech.speak(http, "secret", "voice", "안녕", "", "다음")["audio_base64"]
    body = json.loads(requests[0].content)
    assert (body["text"], body["previous_text"], body["next_text"]) == ("안녕", None, "다음")
    assert "voice_settings" not in body  # 운영자가 고른 견본처럼 목소리의 기본 설정으로 읽는다
    assert requests[0].url.path == "/v1/text-to-speech/voice/with-timestamps"
    assert requests[0].headers["xi-api-key"] == "secret"

    with pytest.raises(SpeechError, match="402: Not enough credits 크레딧이 모자라거나"):
        speech.speak(http, "secret", "voice", "안녕", "", "")
    with pytest.raises(SpeechError, match="글자별 시각"):
        speech.speak(http, "secret", "voice", "안녕", "", "")
