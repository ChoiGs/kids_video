"""영상 합성: 배경, 사물, 캐릭터, 큰 숫자, 자막과 나레이션·효과음·배경 음악을 합친다 (docs/SPEC.md "4.4").

뉴스 프로젝트(`social_links`)의 video.py를 복사해 고쳤다. 차트, 뉴스 카테고리, 음성 빠르게 하기를 뺐다.
사물을 개수만큼 놓고 낱말에 맞춰 하나씩 통통 나타나게 하기, 큰 숫자, 캐릭터, 효과음·음악을 더했고, 가로 16:9로 만든다.
로컬 FFmpeg로 MP4를 만든다. 큰 숫자와 자막은 ASS다. libass는 폰트를 못 찾으면 오류 없이 다른 글꼴로
바꾸므로, 폰트 파일이 있는지 먼저 확인하고 폰트 폴더를 직접 알려 준다.
"""

import math
import os
import re
import subprocess
import tempfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kids_numbers.config import ASSETS_DIR, OUTPUT_DIR
from kids_numbers.script import AUTO_SOUNDS, MUSIC
from kids_numbers.speech import Speech

VIDEO_DIR = OUTPUT_DIR / "videos"
FONT_FILE = Path.home() / "Library" / "Fonts" / "Pretendard-ExtraBold.otf"

FPS = 30
GAP = 0.3  # 장면 사이 쉼(초). 운영자가 나레이션 견본으로 들어 봤다 (2026-12-23)
TAIL = 1.0  # 마지막 장면 뒤에 배경 음악이 잦아드는 시간(초)
MAX_SECONDS = 120  # 넘으면 음성을 빠르게 하지 않고 대본을 줄인다 (SPEC "4.2", "4.4")
ZOOM = 0.05  # 영상 내내 배경이 이만큼 천천히 커진다
VOICE_LUFS = -14  # 나레이션 크기 (뉴스와 같다)
MUSIC_LUFS = -28  # 배경 음악은 목소리보다 14LU 작게 깐다 (운영자가 들어 본 견본과 같다)
SOUND_PEAK = -13  # 효과음의 가장 큰 순간 크기(LUFS). 짧은 소리라 평균 대신 순간 최댓값으로 맞춘다
MAX_OBJECT = 380  # 사물 그림의 가장 큰 크기(픽셀)
HOP, SWAY = 0.5, 0.6  # 한 번 깡충 뛰는 시간, 좌우로 한 번 흔들리는 시간(초)
LEAN, SHAKE = 0.8, 0.12  # 한 번 숙였다 펴는 시간, 부르르 한 번 떠는 시간(초)
SPIN, GLIDE, MARCH = 1.4, 1.8, 1.0  # 한 바퀴 도는, 한 번 날았다 오는, 두 걸음 걷는 시간(초)
POP, SPARKLE = AUTO_SOUNDS  # 사물이 나타나거나 셀 때, 큰 숫자가 나올 때 내는 소리
# 배경이 PNG여도 동영상 표준 색(BT.709, 제한 범위)으로 맞춘다. 안 맞추면 플랫폼에서 색이 변한다.
COLOR = "out_color_matrix=bt709:out_range=tv"
# 나레이션의 흉내말에 맞춰 캐릭터가 하는 동작. 값은 Sprite에서 그 동작을 하는 동안을 모으는 목록이다.
# shortcut: 흉내말로 동작을 고른다. 11편 뒤로 시리즈를 늘리면 대본_JSON에 동작을 적는 키를 둔다.
ACTIONS = {
    "폴짝": "hops",
    "첨벙": "hops",
    "살랑": "sways",
    "뒤뚱": "sways",
    "손을 흔들": "sways",  # '흔들'만 쓰면 1편의 "꼬리를 살랑살랑 흔들어요"에서 두 번 걸린다
    "콕": "leans",
    "킁킁": "leans",
    "통통": "leans",
    "냠냠": "leans",
    "꾸벅": "leans",
    "부르르": "shakes",
    "번쩍": "walks",
    "빙글": "spins",
    "쭉": "glides",
    "뚜벅": "marches",
}


class VideoError(RuntimeError):
    """영상을 만들지 못했다."""


@dataclass(frozen=True)
class Layout:
    """화면 비율마다 그릴 자리. (가운데 x, 가운데 y, 크기) 픽셀로 적는다."""

    width: int
    height: int
    number: tuple[int, int, int]  # 큰 숫자 (글자 크기)
    objects: tuple[int, int, int, int]  # 사물을 놓을 영역 (왼쪽, 위, 오른쪽, 아래)
    caption: tuple[int, int, int]  # 자막 (글자 크기)
    character: tuple[int, int, int]  # 캐릭터 (그림 크기)


LAYOUTS = {
    "16x9": Layout(
        1920,
        1080,
        number=(1200, 200, 280),
        objects=(640, 340, 1760, 830),
        caption=(1200, 960, 72),
        character=(360, 700, 460),
    ),
}


@dataclass
class Sprite:
    """배경 위에 겹쳐 놓는 그림 하나. 시각은 영상 처음부터 센 초다."""

    image: Path
    x: int
    y: int
    size: int
    start: float
    end: float
    appear: bool = False  # start에 위에서 떨어지듯 통통 나타난다
    idle: bool = False  # 늘 살짝 들썩인다 (캐릭터)
    bounces: list[float] = field(default_factory=list)  # 이때마다 한 번 통통 튄다 (셀 때)
    hops: list[tuple[float, float]] = field(default_factory=list)  # 이 동안 깡충깡충 뛴다
    sways: list[tuple[float, float]] = field(default_factory=list)  # 이 동안 좌우로 흔들린다
    leans: list[tuple[float, float]] = field(default_factory=list)  # 이 동안 사물 쪽으로 숙인다
    shakes: list[tuple[float, float]] = field(default_factory=list)  # 이 동안 부르르 떤다
    walks: list[tuple[float, float]] = field(default_factory=list)  # 이 동안 반대편으로 걸어간다
    spins: list[tuple[float, float]] = field(default_factory=list)  # 이 동안 제자리에서 빙글 돈다
    glides: list[tuple[float, float]] = field(default_factory=list)  # 이 동안 비행기처럼 난다
    marches: list[tuple[float, float]] = field(default_factory=list)  # 이 동안 제자리에서 걷는다


@dataclass
class Plan:
    """영상 한 편에서 언제 무엇을 어디에 보여 주고 어떤 소리를 낼지."""

    ratio: str
    number: int
    background: Path
    music: Path
    length: float = 0.0
    scenes: list[tuple[float, float]] = field(default_factory=list)  # 장면마다 시작과 끝
    sprites: list[Sprite] = field(default_factory=list)
    numbers: list[tuple[float, float]] = field(default_factory=list)  # 큰 숫자가 나와 있는 동안
    captions: list[tuple[float, float, str]] = field(default_factory=list)
    sounds: list[tuple[float, str]] = field(default_factory=list)  # 효과음을 낼 때와 이름


def place(count: int, area: tuple[int, int, int, int]) -> tuple[list[tuple[int, int]], int]:
    """사물 count개의 가운데 자리와 그림 크기.

    칸이 가장 크게 나오는 열 수로 위 줄부터 채우고, 줄마다 가운데로 모은다.
    """
    if count == 0:
        return [], 0
    left, top, right, bottom = area
    width, height = right - left, bottom - top
    columns = max(range(1, count + 1), key=lambda c: min(width / c, height / math.ceil(count / c)))
    rows = math.ceil(count / columns)
    cell = min(width / columns, height / rows)
    spots = []
    for row in range(rows):
        in_row = min(columns, count - row * columns)
        y = top + height / 2 + (row - (rows - 1) / 2) * cell
        for column in range(in_row):
            x = left + width / 2 + (column - (in_row - 1) / 2) * cell
            spots.append((round(x), round(y)))
    return spots, min(round(cell * 0.82), MAX_OBJECT)


def plan(
    data: dict[str, Any], speeches: Sequence[Speech], ratio: str, assets: Path = ASSETS_DIR
) -> Plan:
    """검사를 통과한 대본과 장면별 음성으로 화면과 소리의 시각을 정한다."""
    layout = LAYOUTS[ratio]
    scenes = data["scenes"]
    # 장면 길이를 프레임 단위로 맞춰야 장면이 이어질수록 음성과 화면이 어긋나지 않는다.
    frames = [
        math.ceil((voice.length + scene.get("pause", 0) + GAP) * FPS)
        for scene, voice in zip(scenes, speeches, strict=True)
    ]
    frames[-1] += round(TAIL * FPS)
    edges = [sum(frames[:i]) / FPS for i in range(len(frames) + 1)]
    result = Plan(
        ratio=ratio,
        number=data["number"],
        background=assets / "backgrounds" / f"{data['background']}-{ratio}.png",
        music=assets / "music" / f"{MUSIC}.mp3",
        length=edges[-1],
        scenes=list(zip(edges, edges[1:], strict=False)),
    )
    if result.length > MAX_SECONDS:
        raise VideoError(
            f"영상이 {result.length:.0f}초라 {MAX_SECONDS}초를 넘습니다. "
            "음성을 빠르게 하지 않고 대본을 줄여 주세요."
        )

    shown: list[Sprite] = []  # 지금 놓여 있는 사물
    showing: tuple[str | None, int] = (None, 0)  # 지금 놓인 사물의 이름과 개수
    character: Sprite | None = None
    for scene, voice, (begin, end) in zip(scenes, speeches, result.scenes, strict=True):
        if sound := scene.get("sound"):
            result.sounds.append((begin, sound))

        name, count = scene.get("object"), scene.get("count", 0)
        kept = showing[1] if showing[0] == name else 0
        if count < kept:  # 줄어들면 캐릭터 쪽부터 사라지고, 남는 사물은 제자리에 둔다
            for sprite in shown[: kept - count]:
                sprite.end = begin
            shown = shown[kept - count :]
            showing = (name, count)
        elif (name, count) != showing:
            # shortcut: 개수가 늘면 남는 사물도 새 자리로 옮겨 간다. 거슬리면 자리를 이어 받게 한다.
            for sprite in shown:
                sprite.end = begin
            spots, size = place(count, layout.objects)
            image = assets / "objects" / f"{name}.png"
            shown = [
                Sprite(image, x, y, size, start=begin, end=result.length, appear=k >= kept)
                for k, (x, y) in enumerate(spots)
            ]
            result.sprites += shown
            showing = (name, count)
        words = _word_times(scene.get("count_words", []), voice, begin)
        for sprite, at in zip(shown, words, strict=False):
            if sprite.appear and sprite.start == begin:
                sprite.start = at  # 새 사물은 그 낱말을 말할 때 나타난다
            else:
                sprite.bounces.append(at)  # 이미 놓인 사물은 낱말에 맞춰 통통 튄다
            result.sounds.append((at, POP))
        # 장면이 시작할 때 장면의 효과음이 있으면 소리가 겹치지 않게 뿅은 내지 않는다.
        if not sound and any(s.appear and s.start == begin for s in shown):
            result.sounds.append((begin, POP))

        who = scene.get("character")
        if character and character.image.stem != who:
            character.end = begin
            character = None
        if who and character is None:
            x, y, size = layout.character
            image = assets / "characters" / f"{who}.png"
            character = Sprite(image, x, y, size, begin, result.length, appear=True, idle=True)
            result.sprites.append(character)
        if character:
            for word, action in ACTIONS.items():
                if word in voice.text:
                    getattr(character, action).append((begin, end))
        if scene["section"] == "repeat":  # 따라 말하는 동안 사물과 캐릭터가 가볍게 움직인다
            rest = (begin + voice.length, begin + voice.length + scene["pause"])
            for sprite in [*shown, *([character] if character else [])]:
                sprite.hops.append(rest)

        if scene["section"] in ("intro", "summary"):
            if result.numbers and result.numbers[-1][1] == begin:
                result.numbers[-1] = (result.numbers[-1][0], end)  # 이어지는 장면이면 늘린다
            else:
                result.numbers.append((begin, end))
                result.sounds.append((begin, SPARKLE))
        if caption := scene.get("caption"):
            last = result.captions[-1] if result.captions else None
            if last and last[1] == begin and last[2] == caption:
                result.captions[-1] = (last[0], end, caption)
            else:
                result.captions.append((begin, end, caption))
    result.sounds = sorted(set(result.sounds))
    return result


def _word_times(words: Sequence[str], voice: Speech, begin: float) -> list[float]:
    """낱말마다 말하기 시작하는 시각. 검사가 낱말이 나레이션에 차례대로 있는 것을 확인했다."""
    times, start = [], 0
    for word in words:
        at = voice.text.index(word, start)
        times.append(begin + voice.starts[at])
        start = at + len(word)
    return times


def render(
    plan: Plan, speeches: Sequence[Speech], target: Path, *, assets: Path = ASSETS_DIR
) -> None:
    """MP4를 만든다. 다 만든 뒤에 target으로 옮겨 반쯤 만든 파일을 남기지 않는다."""
    picture_inputs, picture = _picture(plan)
    sound_inputs, sound = _sound(plan, speeches, picture_inputs.count("-i"), assets)
    command = ["ffmpeg", "-v", "error", "-y", *picture_inputs, *sound_inputs]
    command += ["-filter_complex", ";".join(picture + sound), "-map", "[v]", "-map", "[a]"]
    command += ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r", str(FPS)]
    command += ["-pix_fmt", "yuv420p"]
    command += ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
    command += ["-c:a", "aac", "-b:a", "192k", "-ac", "2"]
    # YouTube의 파일 규격: 목차(moov)는 파일 앞에 두고, 편집 목록은 넣지 않는다.
    command += ["-movflags", "+faststart", "-use_editlist", "0", "video.mp4"]
    _run(command, plan, target)


def still(
    ratio: str,
    count: int,
    caption: str,
    target: Path,
    *,
    thing: str = "apple",
    character: str = "puppy",
    background: str = "hill",
    assets: Path = ASSETS_DIR,
) -> None:
    """사물 count개와 캐릭터, 큰 숫자, 자막을 놓은 정지 화면(PNG). 사물 배치 견본에 쓴다."""
    layout = LAYOUTS[ratio]
    spots, size = place(count, layout.objects)
    x, y, character_size = layout.character
    picture = Plan(
        ratio=ratio,
        number=count,
        background=assets / "backgrounds" / f"{background}-{ratio}.png",
        music=assets / "music" / f"{MUSIC}.mp3",
        length=0.6,
        numbers=[(0.0, 0.6)],
        captions=[(0.0, 0.6, caption)],
        sprites=[
            *(Sprite(assets / "objects" / f"{thing}.png", sx, sy, size, 0, 1) for sx, sy in spots),
            Sprite(assets / "characters" / f"{character}.png", x, y, character_size, 0, 1),
        ],
    )
    inputs, graph = _picture(picture)
    # 큰 숫자가 커지며 나타나는 0.3초가 지난 뒤의 화면을 남긴다.
    command = ["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(graph)]
    command += ["-map", "[v]", "-ss", "0.5", "-frames:v", "1", "video.png"]
    _run(command, picture, target)


def _run(command: list[str], plan: Plan, target: Path) -> None:
    """ASS 파일을 둔 임시 폴더에서 FFmpeg를 실행하고, 만든 파일을 target으로 옮긴다."""
    if not FONT_FILE.exists():
        raise VideoError("자막 폰트가 없습니다. `brew install font-pretendard`로 설치해 주세요.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        Path(folder, "video.ass").write_text(_ass(plan), encoding="utf-8")
        result = subprocess.run(
            command, cwd=folder, capture_output=True, text=True, timeout=1800, check=False
        )
        if result.returncode:
            raise VideoError(f"FFmpeg 렌더링에 실패했습니다: {result.stderr.strip()[-1000:]}")
        os.replace(Path(folder, command[-1]), target)


def _picture(plan: Plan) -> tuple[list[str], list[str]]:
    """배경을 천천히 키우고, 그림을 겹치고, 큰 숫자와 자막을 쓰는 FFmpeg 입력과 필터."""
    layout = LAYOUTS[plan.ratio]
    width, height = layout.width, layout.height
    total = round(plan.length * FPS)
    inputs = ["-i", str(plan.background)]
    graph = [
        # 네 배로 키운 뒤 줌해야 좌표가 반올림되면서 화면이 떨리지 않는다.
        f"[0:v]scale={4 * width}:{4 * height}:force_original_aspect_ratio=increase:{COLOR},"
        f"format=yuv420p,crop={4 * width}:{4 * height},"
        f"zoompan=z='1+{ZOOM}*on/{total}':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':d={total}"
        f":s={width}x{height}:fps={FPS},setsar=1[base]"
    ]
    last = "base"
    # 캐릭터는 걸어서 사물 앞을 지나가므로 맨 위에 그린다.
    images = list(dict.fromkeys(s.image for s in sorted(plan.sprites, key=lambda s: s.idle)))
    for i, image in enumerate(images, start=1):
        inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{plan.length:.3f}"]
        inputs += ["-i", str(image)]
        mine = [sprite for sprite in plan.sprites if sprite.image == image]
        graph.append(
            f"[{i}:v]format=rgba,split={len(mine)}"
            + "".join(f"[g{i}_{k}]" for k in range(len(mine)))
        )
        for k, sprite in enumerate(mine):
            chain = f"[g{i}_{k}]scale={sprite.size}:-1"
            if sprite.appear:
                chain += f",fade=t=in:st={sprite.start:.3f}:d=0.12:alpha=1"
            if tilt := _tilt(sprite):
                # 빈 곳을 투명하게 칠한다. none이면 앞 프레임의 그림이 남아 발밑에 선이 생긴다.
                chain += f",rotate=a='{tilt}':c=black@0:ow='hypot(iw,ih)':oh=ow"
            if turn := _turn(sprite):
                chain += f",scale=w='{turn}':h=ih:eval=frame"
            graph.append(f"{chain}[s{i}_{k}]")
            graph.append(
                f"[{last}][s{i}_{k}]overlay=x='{_slide(sprite, width)}':y='{_lift(sprite)}'"
                f":enable='between(t,{sprite.start:.3f},{sprite.end:.3f})'[o{i}_{k}]"
            )
            last = f"o{i}_{k}"
    graph.append(f"[{last}]ass=video.ass:fontsdir={FONT_FILE.parent}[v]")
    return inputs, graph


def _lift(sprite: Sprite) -> str:
    """그림 가운데의 y 식. 나타날 때, 셀 때, 깡충 뛸 때, 쉴 때 위로 들어 올린다."""
    size, terms = sprite.size, []
    if sprite.appear:
        a = sprite.start
        terms.append(
            f"{0.6 * size:.0f}*pow(1-(t-{a:.3f})/0.25,2)*between(t,{a:.3f},{a + 0.25:.3f})"
        )
        terms.append(
            f"{0.12 * size:.0f}*sin(PI*(t-{a + 0.25:.3f})/0.2)*between(t,{a + 0.25:.3f},{a + 0.45:.3f})"
        )
    for at in sprite.bounces:
        terms.append(
            f"{0.25 * size:.0f}*sin(PI*(t-{at:.3f})/0.35)*between(t,{at:.3f},{at + 0.35:.3f})"
        )
    for start, end in _whole(sprite.hops, HOP):
        terms.append(
            f"{0.12 * size:.0f}*abs(sin(PI*(t-{start:.3f})/{HOP}))*between(t,{start:.3f},{end:.3f})"
        )
    for start, end in _whole(sprite.marches, MARCH):  # 걸음마다 한 번 들썩인다
        terms.append(
            f"{0.06 * size:.0f}*abs(sin(2*PI*(t-{start:.3f})/{MARCH}))*between(t,{start:.3f},{end:.3f})"
        )
    for start, end in _whole(sprite.glides, GLIDE):
        terms.append(
            f"{0.15 * size:.0f}*pow(sin(PI*(t-{start:.3f})/{GLIDE}),2)*between(t,{start:.3f},{end:.3f})"
        )
    if sprite.idle:
        terms.append(f"{0.03 * size:.0f}*(1-cos(2*PI*t/1.6))/2")
    return f"{sprite.y}-h/2" + "".join(f"-{term}" for term in terms)


def _whole(spans: list[tuple[float, float]], period: float) -> Iterator[tuple[float, float]]:
    """동작이 끝까지 되풀이되는 동안만 남긴다. 공중에 뜨거나 기울어진 채로 멈추지 않게 한다."""
    for start, end in spans:
        end = start + period * math.floor((end - start) / period)
        if end > start:
            yield start, end


def _slide(sprite: Sprite, width: int) -> str:
    """그림 가운데의 x 식. 숙이거나 날 때는 사물 쪽에 다녀오고, 걸을 때는 화면 반대편까지 간다."""
    terms = [
        f"{reach * sprite.size:.0f}*pow(sin(PI*(t-{start:.3f})/{period}),2)*between(t,{start:.3f},{end:.3f})"
        for spans, period, reach in ((sprite.leans, LEAN, 0.1), (sprite.glides, GLIDE, 0.25))
        for start, end in _whole(spans, period)
    ]
    terms += [
        f"{width - 2 * sprite.x}*clip((t-{start:.3f})/{end - start:.3f},0,1)"
        for start, end in sprite.walks
    ]
    return f"{sprite.x}-w/2" + "".join(f"+{term}" for term in terms)


def _tilt(sprite: Sprite) -> str:
    """기울어지는 각도(라디안) 식. 양수면 오른쪽, 곧 사물 쪽으로 기운다. 기울 일이 없으면 비어 있다."""
    moves = [
        (sprite.sways + sprite.walks, SWAY, "0.12*sin(2*PI*{})"),  # 걸을 때도 뒤뚱거린다
        (sprite.shakes, SHAKE, "0.05*sin(2*PI*{})"),
        (sprite.leans, LEAN, "0.2*pow(sin(PI*{}),2)"),
        (sprite.glides, GLIDE, "0.25*sin(2*PI*{})"),  # 나아가는 쪽으로 기운다
        (sprite.marches, MARCH, "0.06*sin(2*PI*{})"),
    ]
    return "+".join(
        wave.format(f"(t-{start:.3f})/{period}") + f"*between(t,{start:.3f},{end:.3f})"
        for spans, period, wave in moves
        for start, end in _whole(spans, period)
    )


def _turn(sprite: Sprite) -> str:
    """빙글 도는 너비 식. 종이 인형이 돌듯 좁아졌다 넓어진다. 돌 일이 없으면 비어 있다."""
    narrow = "+".join(
        f"(1-max(0.08,abs(cos(2*PI*(t-{start:.3f})/{SPIN}))))*between(t,{start:.3f},{end:.3f})"
        for start, end in _whole(sprite.spins, SPIN)
    )
    return f"iw*(1-({narrow}))" if narrow else ""


def _sound(
    plan: Plan, speeches: Sequence[Speech], first: int, assets: Path
) -> tuple[list[str], list[str]]:
    """나레이션을 장면 길이에 맞춰 잇고, 배경 음악과 효과음을 섞는 FFmpeg 입력과 필터."""
    inputs: list[str] = []
    graph: list[str] = []
    index = first
    for i, (voice, (begin, end)) in enumerate(zip(speeches, plan.scenes, strict=True)):
        inputs += ["-i", str(voice.audio)]
        graph.append(f"[{index}:a]aresample=48000,apad,atrim=duration={end - begin:.6f}[a{i}]")
        index += 1
    graph.append(
        "".join(f"[a{i}]" for i in range(len(speeches)))
        + f"concat=n={len(speeches)}:v=0:a=1,loudnorm=I={VOICE_LUFS}:TP=-1.5:LRA=11,"
        "aresample=48000[voice]"
    )
    # shortcut: 배경 음악이 1분짜리라 60초가 넘는 영상에서는 처음부터 다시 나온다. 그런 편이 나오면 이음매를 손본다
    inputs += ["-stream_loop", "-1", "-i", str(plan.music)]
    graph.append(
        f"[{index}:a]atrim=duration={plan.length:.3f},loudnorm=I={MUSIC_LUFS}:TP=-9:LRA=11,"
        f"aresample=48000,afade=t=out:st={plan.length - 2:.3f}:d=2[music]"
    )
    index += 1
    labels = ["[voice]", "[music]"]
    gains: dict[str, float] = {}
    for k, (at, name) in enumerate(plan.sounds):
        path = assets / "sounds" / f"{name}.mp3"
        if name not in gains:
            gains[name] = SOUND_PEAK - _loudest(path)
        inputs += ["-i", str(path)]
        graph.append(
            f"[{index}:a]aresample=48000,volume={gains[name]:.1f}dB,"
            f"adelay={round(at * 1000)}:all=1[x{k}]"
        )
        labels.append(f"[x{k}]")
        index += 1
    graph.append(
        "".join(labels) + f"amix=inputs={len(labels)}:normalize=0:duration=first,"
        "alimiter=limit=0.79:level=0[a]"
    )
    return inputs, graph


def _loudest(path: Path) -> float:
    """소리의 가장 큰 순간 크기(LUFS)."""
    command = ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path)]
    command += ["-af", "ebur128", "-f", "null", "-"]
    result = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
    values = [float(v) for v in re.findall(r" M:\s*(-?\d+(?:\.\d+)?)", result.stderr)]
    if not values:
        raise VideoError(f"효과음의 크기를 재지 못했습니다: {path.name}")
    return max(values)


def _ass(plan: Plan) -> str:
    """큰 숫자와 자막(ASS). 큰 숫자는 작게 시작해 통통 커지며 나타난다."""
    layout = LAYOUTS[plan.ratio]
    nx, ny, number_size = layout.number
    cx, cy, caption_size = layout.caption
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {layout.width}
PlayResY: {layout.height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, \
Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, \
Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Number,Pretendard ExtraBold,{number_size},&H00007AFF,&H00007AFF,&H00FFFFFF,&H64000000,\
0,0,0,0,100,100,0,0,1,{number_size // 18},{number_size // 40},5,0,0,0,1
Style: Caption,Pretendard ExtraBold,{caption_size},&H00FFFFFF,&H00FFFFFF,&H00302010,&H64000000,\
0,0,0,0,100,100,0,0,1,{caption_size // 10},{caption_size // 25},5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"""
    pop = r"\fscx30\fscy30\t(0,180,\fscx115\fscy115)\t(180,300,\fscx100\fscy100)"
    events = [
        f"Dialogue: 0,{_clock(start)},{_clock(end)},Number,,0,0,0,,"
        f"{{\\pos({nx},{ny}){pop}}}{plan.number}"
        for start, end in plan.numbers
    ]
    events += [
        f"Dialogue: 0,{_clock(start)},{_clock(end)},Caption,,0,0,0,,"
        f"{{\\pos({cx},{cy})\\fad(120,120)}}{text}"
        for start, end, text in plan.captions
    ]
    return "\n".join([header, *events, ""])


def _clock(seconds: float) -> str:
    """ASS 시각 (시:분:초.100분의 1초)."""
    cs = round(seconds * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"
