"""명령줄 진입점. Claude Code 대화에서 실행한다.

- image: 사물·캐릭터·배경 그림을 만들어 `output/images/`에 저장하고 장당 비용을 보여 준다.
- check: `대본_JSON` 파일을 렌더링 전에 검사한다.
- speech: 검사를 통과한 대본의 장면마다 나레이션 음성을 만들어 `output/voice/<숫자>/`에 저장한다.
- video: 검사, 음성, 렌더링을 이어서 하고 `output/videos/<숫자>-16x9.mp4`를 만든다.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from functools import partial
from pathlib import Path
from typing import Any

import httpx

from kids_numbers import images, script, speech, video
from kids_numbers.config import ASSETS_DIR, Settings


def run_image(args: argparse.Namespace) -> int:
    key = Settings().openai_api_key
    if key is None:
        print("OPENAI_API_KEY가 .env에 없습니다.", file=sys.stderr)
        return 1
    try:
        for path, dollars in images.make(
            args.name,
            args.description,
            api_key=key.get_secret_value(),
            background=args.background,
            base=args.base,
            model=args.model,
            quality=args.quality,
        ):
            print(f"{path}  약 ${dollars:.3f}")
    except images.ImageError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def _checked_script(path: str) -> dict[str, Any] | None:
    """대본을 읽어 검사한다. 읽지 못하거나 어긋나면 알리고 None을 돌려준다."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"대본을 읽지 못했습니다: {error}", file=sys.stderr)
        return None
    if problems := script.check(data, ASSETS_DIR):
        print("\n".join(problems), file=sys.stderr)
        return None
    return data


def run_check(args: argparse.Namespace) -> int:
    if _checked_script(args.path) is None:
        return 1
    print("문제 없음")
    return 0


def _voices(data: dict[str, Any]) -> list[speech.Speech]:
    """장면마다 음성을 만든다. 나레이션이 그대로인 장면은 받아 둔 음성을 쓴다."""
    settings = Settings()
    if settings.elevenlabs_api_key is None:
        raise speech.SpeechError("ELEVENLABS_API_KEY가 .env에 없습니다.")
    key = settings.elevenlabs_api_key.get_secret_value()
    with httpx.Client(timeout=120) as http:
        return speech.voice_scenes(
            [scene["narration"] for scene in data["scenes"]],
            partial(speech.speak, http, key, settings.elevenlabs_voice_id),
            folder=speech.VOICE_DIR / str(data["number"]),
        )


def run_speech(args: argparse.Namespace) -> int:
    data = _checked_script(args.path)  # 어긋난 대본에 크레딧을 쓰지 않는다
    if data is None:
        return 1
    scenes = data["scenes"]
    try:
        speeches = _voices(data)
    except speech.SpeechError as error:
        print(error, file=sys.stderr)
        return 1
    for n, voice in enumerate(speeches, start=1):
        print(f"장면 {n}  {voice.length:.1f}초  {voice.audio}")
    spoken = sum(voice.length for voice in speeches)
    pauses = sum(scene.get("pause", 0) for scene in scenes)
    print(f"나레이션 {spoken:.1f}초 + 여백 {pauses:.1f}초 = {spoken + pauses:.1f}초")
    if not 30 <= spoken + pauses <= 120:
        print("30초~2분을 벗어납니다. 2분을 넘으면 음성을 빠르게 하지 말고 대본을 줄입니다.")
    return 0


def run_video(args: argparse.Namespace) -> int:
    data = _checked_script(args.path)
    if data is None:
        return 1
    try:
        speeches = _voices(data)
        for ratio in video.LAYOUTS:
            target = video.VIDEO_DIR / f"{data['number']}-{ratio}.mp4"
            made = video.plan(data, speeches, ratio)
            video.render(made, speeches, target)
            print(f"{target}  {made.length:.1f}초")
    except (speech.SpeechError, video.VideoError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kids-numbers", description="영유아 숫자 시리즈 제작 도구"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    image = commands.add_parser(
        "image",
        help="그림을 만든다. 사물·캐릭터는 배경 투명 한 장, --background는 16:9 한 장",
    )
    image.add_argument("name", help="파일 이름 (예: apple → output/images/apple.png)")
    image.add_argument(
        "description", help="그릴 것을 영어로 (예: 'A red apple'). 화풍 문구는 코드가 붙인다"
    )
    kind = image.add_mutually_exclusive_group()
    kind.add_argument("--background", action="store_true", help="배경 그림을 만든다")
    kind.add_argument(
        "--base",
        type=Path,
        help="이 PNG에 설명한 것만 더한다 (예: assets/characters/puppy.png에 모자)",
    )
    image.add_argument("--model", default=images.MODEL, help=f"이미지 모델 (기본 {images.MODEL})")
    image.add_argument(
        "--quality", default="medium", choices=["low", "medium", "high"], help="품질 (기본 medium)"
    )
    image.set_defaults(handler=run_image)

    check = commands.add_parser(
        "check", help='대본_JSON을 검사한다 (SPEC "4.3"의 규칙과 그림·소리 파일)'
    )
    check.add_argument("path", help="대본 파일 (예: output/scripts/1.json)")
    check.set_defaults(handler=run_check)

    voice = commands.add_parser(
        "speech",
        help="대본을 검사한 뒤 장면마다 나레이션 음성을 만든다. 나레이션이 그대로인 장면은 다시 쓴다",
    )
    voice.add_argument("path", help="대본 파일 (예: output/scripts/1.json)")
    voice.set_defaults(handler=run_speech)

    movie = commands.add_parser(
        "video", help="대본 검사, 음성, 렌더링을 이어서 해 MP4를 만든다 (output/videos/)"
    )
    movie.add_argument("path", help="대본 파일 (예: output/scripts/1.json)")
    movie.set_defaults(handler=run_video)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.handler(args)
