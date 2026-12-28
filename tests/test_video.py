import json
import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from kids_numbers import video
from kids_numbers.speech import Speech
from kids_numbers.video import LAYOUTS, VideoError, place, plan

# 운영자가 승인한 1편 대본 (2026-12-22)
EPISODE_ONE = json.loads((Path(__file__).parent / "episode1.json").read_text(encoding="utf-8"))
ASSETS = Path("assets")


def voices(data: dict[str, Any]) -> list[Speech]:
    """장면마다 글자 하나를 0.1초씩 말한 것으로 한다."""
    return [
        Speech(
            audio=Path(f"{n}.mp3"),
            text=scene["narration"],
            starts=[i / 10 for i in range(len(scene["narration"]))],
            length=len(scene["narration"]) / 10,
        )
        for n, scene in enumerate(data["scenes"], start=1)
    ]


@pytest.mark.parametrize("ratio", list(LAYOUTS))
@pytest.mark.parametrize("count", range(1, 11))
def test_place_fits_area_without_overlap(ratio: str, count: int) -> None:
    left, top, right, bottom = area = LAYOUTS[ratio].objects
    spots, size = place(count, area)
    assert len(spots) == count
    for x, y in spots:
        assert left <= x - size / 2 and x + size / 2 <= right
        assert top <= y - size / 2 and y + size / 2 <= bottom
    for i, (x1, y1) in enumerate(spots):
        for x2, y2 in spots[i + 1 :]:
            assert max(abs(x1 - x2), abs(y1 - y2)) >= size


def test_plan_episode_one() -> None:
    p = plan(EPISODE_ONE, voices(EPISODE_ONE), "16x9", assets=ASSETS)
    scenes = EPISODE_ONE["scenes"]
    begins = [begin for begin, _ in p.scenes]
    ends = [end for _, end in p.scenes]
    # 장면 길이는 말하는 시간, 쉼, 장면 사이 0.3초를 더해 프레임 단위로 올린 값이다
    assert ends[0] == math.ceil((len(scenes[0]["narration"]) / 10 + 0.3) * 30) / 30
    assert p.length == ends[-1] <= 60

    puppy, apple = p.sprites  # 보들이가 2장면, 사과가 4장면에 나온다
    assert (apple.image.name, apple.start, apple.end, apple.appear) == (
        "apple.png",
        begins[3],
        p.length,
        True,
    )
    counted = begins[5] + scenes[5]["narration"].index("하나") / 10
    assert apple.bounces == [counted]  # 이미 놓인 사과는 "하나"에 통통 튄다
    assert (puppy.image.name, puppy.start, puppy.appear) == ("puppy.png", begins[1], True)
    assert puppy.sways == [(begins[4], ends[4])]  # 살랑살랑
    assert (begins[9], ends[9]) in puppy.hops  # 폴짝폴짝
    rest = begins[6] + len(scenes[6]["narration"]) / 10
    assert (rest, rest + 1.5) in apple.hops and (rest, rest + 1.5) in puppy.hops

    assert p.numbers == [(0.0, ends[1]), (begins[8], p.length)]
    assert [text for _, _, text in p.captions] == ["숫자 1", "사과 1개", "숫자 1", "사과 1개"]
    assert p.captions[2][:2] == (begins[6], ends[7])  # 같은 자막이 이어지면 하나로 둔다
    # 사과가 나타나는 4장면에는 데굴데굴이 나므로 뿅은 내지 않는다
    assert p.sounds == [
        (0.0, "sparkle"),
        (begins[1], "bark"),
        (begins[3], "roll"),
        (counted, "pop"),
        (begins[8], "sparkle"),
    ]


def test_plan_adds_new_objects_on_their_words() -> None:
    data = {
        "number": 3,
        "background": "hill",
        "scenes": [
            {"section": "appear", "narration": "사과가 와요.", "object": "apple", "count": 1},
            {
                "section": "count",
                "narration": "하나, 둘, 세 개!",
                "object": "apple",
                "count": 3,
                "count_words": ["하나", "둘", "세 개"],
            },
        ],
    }
    p = plan(data, voices(data), "16x9", assets=ASSETS)
    second = p.scenes[1][0]
    old, kept, two, three = p.sprites
    assert old.end == second
    words = [second + 0.0, second + 0.4, second + 0.7]  # "하나", "둘", "세 개"의 글자 위치
    assert (kept.appear, kept.start, kept.bounces) == (False, second, [words[0]])
    assert [(s.appear, s.start) for s in (two, three)] == [(True, words[1]), (True, words[2])]
    assert [at for at, name in p.sounds if name == "pop"] == [0.0, *words]


def test_plan_takes_objects_away_one_by_one() -> None:
    bubble = {"object": "bubble", "sound": "burst"}
    data = {
        "number": 0,
        "background": "hill",
        "scenes": [
            {"section": "appear", "narration": "셋이에요.", "object": "bubble", "count": 3},
            {"section": "count", "narration": "퐁! 이제 두 개.", "count": 2, **bubble},
            {"section": "count", "narration": "퐁! 없어요.", "count": 0, **bubble},
        ],
    }
    p = plan(data, voices(data), "16x9", assets=ASSETS)
    first, second = p.scenes[1][0], p.scenes[2][0]
    # 보들이와 가까운 왼쪽부터 사라지고, 남는 비눗방울은 제자리에 있다
    assert [s.x for s in p.sprites] == sorted(s.x for s in p.sprites)
    assert [s.end for s in p.sprites] == [first, second, second]
    assert p.sounds == [(0.0, "pop"), (first, "burst"), (second, "burst")]


@pytest.mark.parametrize(("word", "action"), video.ACTIONS.items())
def test_character_moves_on_word(word: str, action: str) -> None:
    scene = {"section": "appear", "narration": f"보들이가 {word} 움직여요.", "character": "puppy"}
    data = {"number": 1, "background": "hill", "scenes": [scene]}
    p = plan(data, voices(data), "16x9", assets=ASSETS)
    puppy = p.sprites[0]
    assert getattr(puppy, action) == p.scenes

    def pose(sprite: video.Sprite) -> list[str]:
        return [
            video._lift(sprite),
            video._slide(sprite, 1920),
            video._tilt(sprite),
            video._turn(sprite),
        ]

    assert pose(puppy) != pose(replace(puppy, **{action: []}))


def test_character_walks_to_the_other_side() -> None:
    puppy = video.Sprite(Path("puppy.png"), 360, 700, 460, 0, 9, walks=[(2.0, 6.0)])
    assert video._slide(puppy, 1920) == "360-w/2+1200*clip((t-2.000)/4.000,0,1)"


def test_plan_rejects_video_over_sixty_seconds() -> None:
    data = {
        "number": 1,
        "background": "hill",
        "scenes": [{"section": "intro", "narration": "가" * 1200}],
    }
    with pytest.raises(VideoError, match="대본을 줄여"):
        plan(data, voices(data), "16x9", assets=ASSETS)


def test_ass_shows_number_and_captions() -> None:
    ass = video._ass(plan(EPISODE_ONE, voices(EPISODE_ONE), "16x9", assets=ASSETS))
    assert "PlayResX: 1920" in ass and ass.count(",Number,") == 2
    assert "\\pos(1200,960)\\fad(120,120)}사과 1개" in ass
    assert video._clock(61.234) == "0:01:01.23"
