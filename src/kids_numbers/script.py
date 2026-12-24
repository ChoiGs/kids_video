"""`대본_JSON`(docs/SPEC.md "4.3")을 렌더링 전에 검사한다.

규칙과 그림·소리 파일이 있는지를 본다. 길이(30초~2분)는 음성을 만든 뒤에 잰다.
"""

import re
from pathlib import Path
from typing import Any

SECTIONS = ("intro", "appear", "count", "repeat", "summary")
# 숫자 이름("숫자 삼")에 쓰는 한자어 수. 인덱스가 그 수다.
SINO = ("영", "일", "이", "삼", "사", "오", "육", "칠", "팔", "구", "십")
# 셀 때 쓰는 고유어 수. n번째 낱말은 NATIVE[n - 1] 가운데 하나로 시작한다("세 개"는 "세").
NATIVE = (
    ("하나", "한"),
    ("둘", "두"),
    ("셋", "세"),
    ("넷", "네"),
    ("다섯",),
    ("여섯",),
    ("일곱",),
    ("여덟",),
    ("아홉",),
    ("열",),
)
SCRIPT_KEYS = {"version", "number", "background", "scenes"}
SCENE_KEYS = {
    "section",
    "narration",
    "caption",
    "object",
    "count",
    "count_words",
    "character",
    "sound",
    "pause",
}
# 장면에 적지 않아도 늘 쓰는 소리: 사물이 나타날 때 pop, 큰 숫자가 나올 때 sparkle (SPEC "4.4").
AUTO_SOUNDS = ("pop", "sparkle")
# 운영자가 견본에서 고른 배경 음악 (2026-12-23).
MUSIC = "marimba"


def check(data: Any, assets: Path) -> list[str]:
    """어긋난 점을 한 줄씩 돌려준다. 빈 목록이면 렌더링해도 된다."""
    if not isinstance(data, dict):
        return ["대본이 { }로 감싼 객체가 아닙니다"]
    problems = _unknown_keys(data, SCRIPT_KEYS)
    if data.get("version") != 1:
        problems.append("version이 1이 아닙니다")
    number = data.get("number")
    if not _is_number(number, 0, 10, whole=True):
        problems.append("number가 0~10의 정수가 아닙니다")
        number = None
    problems += _missing(assets, "backgrounds", data.get("background"), "-16x9.png")
    for sound in AUTO_SOUNDS:
        problems += _missing(assets, "sounds", sound, ".mp3")
    problems += _missing(assets, "music", MUSIC, ".mp3")

    scenes = data.get("scenes")
    if not isinstance(scenes, list) or not scenes or not all(isinstance(s, dict) for s in scenes):
        return [*problems, "scenes가 장면 객체의 목록이 아닙니다"]
    for i, scene in enumerate(scenes, 1):
        problems += [f"장면 {i}: {problem}" for problem in _check_scene(scene, assets)]

    sections = [scene.get("section") for scene in scenes]
    order = [SECTIONS.index(s) for s in sections if s in SECTIONS]
    if order != sorted(order):
        problems.append("section이 intro → appear → count → repeat → summary 순서가 아닙니다")
    if missing := [s for s in SECTIONS if s not in sections]:
        problems.append(f"빠진 section: {', '.join(missing)}")
    if number is not None:
        # shortcut: 글자가 들어 있는지만 본다("숫자 일곱"도 "숫자 일"로 통과한다).
        # 잘못 통과하는 대본이 나오면 낱말 경계를 본다.
        name = f"숫자 {SINO[number]}"
        intro = [str(s.get("narration")) for s in scenes if s.get("section") == "intro"]
        if not any(name in narration for narration in intro):
            problems.append(f"intro 장면의 narration에 숫자 이름이 없습니다: {name}")
        counted = [s for s in scenes if s.get("section") == "count"]
        if counted and counted[-1].get("count") != number:
            problems.append(f"마지막 count 장면의 count가 number({number})와 다릅니다")
    return problems


def _check_scene(scene: dict[str, Any], assets: Path) -> list[str]:
    """장면 하나의 규칙을 본다."""
    problems = _unknown_keys(scene, SCENE_KEYS)
    section = scene.get("section")
    if section not in SECTIONS:
        problems.append(f"section이 {', '.join(SECTIONS)} 가운데 하나가 아닙니다")
    narration = scene.get("narration")
    if not isinstance(narration, str) or not narration.strip():
        problems.append("narration이 비었습니다")
        narration = ""
    elif re.search(r"\d", narration):
        problems.append("narration에 아라비아 숫자가 있습니다. 한글로 씁니다")
    caption = scene.get("caption")
    if caption is not None and not (isinstance(caption, str) and len(caption) <= 10):
        problems.append("caption이 공백 포함 10자 이내의 글이 아닙니다")
    count = scene.get("count")
    if ("object" in scene) != ("count" in scene):
        problems.append("object와 count는 함께 씁니다")
    if "object" in scene:
        problems += _missing(assets, "objects", scene["object"], ".png")
    if "count" in scene and not _is_number(count, 0, 10, whole=True):
        problems.append("count가 0~10의 정수가 아닙니다")
    if "count_words" in scene:
        problems += _check_count_words(scene["count_words"], count, narration)
    if "character" in scene:
        problems += _missing(assets, "characters", scene["character"], ".png")
    if "sound" in scene:
        problems += _missing(assets, "sounds", scene["sound"], ".mp3")
    pause = scene.get("pause", 0)
    if section == "repeat" and not _is_number(pause, 1, 2):
        problems.append("repeat 장면에는 pause를 1~2초 넣습니다")
    elif not _is_number(pause, 0, 2):
        problems.append("pause가 0~2초가 아닙니다")
    return problems


def _check_count_words(words: Any, count: Any, narration: str) -> list[str]:
    """사물이 하나씩 나타날 낱말이 개수, 차례, 나레이션과 맞는지 본다."""
    if not isinstance(words, list) or not all(isinstance(w, str) and w for w in words):
        return ["count_words가 낱말 목록이 아닙니다"]
    problems = []
    if len(words) != count:
        problems.append(f"count_words가 {len(words)}개인데 count는 {count}입니다")
    start = 0
    for n, word in enumerate(words, 1):
        if n <= len(NATIVE) and not word.startswith(NATIVE[n - 1]):
            first = "·".join(NATIVE[n - 1])
            problems.append(f"count_words의 {n}번째 낱말이 {first}(으)로 시작하지 않습니다: {word}")
        found = narration.find(word, start)
        if found < 0:
            problems.append(f"count_words의 낱말이 narration에 차례대로 없습니다: {word}")
        else:
            start = found + len(word)
    return problems


def _is_number(value: Any, low: float, high: float, *, whole: bool = False) -> bool:
    """low~high 안의 수인지 본다. JSON의 true·false는 파이썬에서 int로도 보여 뺀다."""
    kinds = int if whole else (int, float)
    return isinstance(value, kinds) and not isinstance(value, bool) and low <= value <= high


def _missing(assets: Path, folder: str, name: Any, *suffixes: str) -> list[str]:
    """`assets/<folder>/<name><suffix>` 가운데 없는 파일을 알린다."""
    if not isinstance(name, str) or not name:
        return [f"{folder}의 파일 이름이 비었습니다"]
    return [
        f"파일이 없습니다: assets/{folder}/{name}{suffix}"
        for suffix in suffixes
        if not (assets / folder / f"{name}{suffix}").is_file()
    ]


def _unknown_keys(data: dict[str, Any], known: set[str]) -> list[str]:
    """오타가 난 키는 렌더링이 그냥 지나치므로 알린다."""
    return [f"모르는 키입니다: {key}" for key in sorted(data) if key not in known]
