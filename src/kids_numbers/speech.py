"""음성 합성: 장면마다 ElevenLabs로 나레이션 음성과 글자별 시각을 받는다 (docs/SPEC.md "4.4").

뉴스 프로젝트(`social_links`)의 speech.py를 복사해 고쳤다. 대사의 숫자를 처음부터 한글로 쓰므로
뉴스의 숫자 변환과 받아쓰기 검사는 뺐다.
"""

import base64
import hashlib
import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from kids_numbers.config import OUTPUT_DIR

API_URL = "https://api.elevenlabs.io/v1/text-to-speech"
MODEL = "eleven_multilingual_v2"
VOICE_DIR = OUTPUT_DIR / "voice"


class SpeechError(RuntimeError):
    """음성을 만들지 못했다."""


@dataclass(frozen=True)
class Speech:
    """장면 하나의 음성. 시각은 초로 적는다."""

    audio: Path
    text: str  # 보낸 나레이션
    starts: list[float]  # text의 글자마다 말하기 시작하는 시각
    length: float


def voice_scenes(
    narrations: Sequence[str],
    speak: Callable[[str, str, str], dict[str, Any]],
    *,
    folder: Path,
) -> list[Speech]:
    """장면마다 음성을 만든다.

    받은 음성은 folder에 남겨, 나레이션이 그대로인 장면은 다시 실행해도 크레딧을 또 쓰지 않는다.
    """
    # shortcut: 파일 이름을 나레이션으로만 정한다. 목소리나 모델을 바꾸면 folder를 지우고 만든다.
    folder.mkdir(parents=True, exist_ok=True)
    texts = [narration.strip() for narration in narrations]
    speeches: list[Speech] = []
    for i, text in enumerate(texts):
        digest = hashlib.sha256(text.encode()).hexdigest()[:16]
        path = folder / f"{i + 1}-{digest}.json"
        if not path.exists():
            data = speak(text, " ".join(texts[:i]), " ".join(texts[i + 1 :]))
            path.write_text(json.dumps(data), encoding="utf-8")
        speeches.append(_load(path))
    return speeches


def _load(path: Path) -> Speech:
    data = json.loads(path.read_text(encoding="utf-8"))
    audio = path.with_suffix(".mp3")
    audio.write_bytes(base64.b64decode(data["audio_base64"]))
    alignment = data["alignment"]
    return Speech(
        audio=audio,
        text="".join(alignment["characters"]),
        starts=alignment["character_start_times_seconds"],
        length=alignment["character_end_times_seconds"][-1],
    )


def speak(
    http: httpx.Client, api_key: str, voice_id: str, text: str, before: str, after: str
) -> dict[str, Any]:
    """글 하나의 음성(mp3)과 글자별 시각을 받는다. before와 after는 앞뒤 장면의 글이다.

    말 빠르기 같은 음성 설정은 보내지 않아 목소리의 기본 설정으로 읽는다. 운영자가 목소리를 고른
    견본(2026-12-22)도 그렇게 만들었다. 3~5세에게는 빠른 말이 맞지 않아 뉴스처럼 빠르게 하지 않는다.
    """
    body = {
        "text": text,
        "model_id": MODEL,
        "previous_text": before or None,
        "next_text": after or None,
    }
    for wait in (2, 8, None):
        try:
            response = http.post(
                f"{API_URL}/{voice_id}/with-timestamps",
                params={"output_format": "mp3_44100_128"},
                headers={"xi-api-key": api_key},
                json=body,
            )
        except httpx.HTTPError as exc:
            raise SpeechError(f"ElevenLabs에 접속하지 못했습니다: {exc}") from exc
        if wait is None or response.status_code not in (429, 500, 502, 503, 504):
            break
        time.sleep(wait)
    if response.is_error:
        raise SpeechError(_error_message(response))
    data = response.json()
    if "".join(data["alignment"]["characters"]) != text:
        raise SpeechError("ElevenLabs가 준 글자별 시각이 보낸 글과 다릅니다.")
    return data


def _error_message(response: httpx.Response) -> str:
    try:
        detail = response.json()["detail"]
        message = detail["message"] if isinstance(detail, dict) else str(detail)
    except ValueError, KeyError, TypeError:
        message = response.text[:200]
    hint = {
        401: "ELEVENLABS_API_KEY가 맞는지, 키에 Text to Speech 권한이 있는지 확인해 주세요.",
        402: "크레딧이 모자라거나 지금 요금제에서 쓸 수 없는 음성입니다.",
        404: "ELEVENLABS_VOICE_ID가 맞는지 확인해 주세요.",
    }.get(response.status_code, "")
    return f"ElevenLabs API 오류 {response.status_code}: {message} {hint}".strip()
