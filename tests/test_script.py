import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from kids_numbers.script import check

# 운영자가 승인한 1편 대본 (2026-12-22)
EPISODE_ONE = json.loads((Path(__file__).parent / "episode1.json").read_text(encoding="utf-8"))


@pytest.fixture
def assets(tmp_path: Path) -> Path:
    """1편에 필요한 그림·소리 파일을 빈 파일로 만든다."""
    for name in [
        "backgrounds/hill-16x9.png",
        "objects/apple.png",
        "characters/puppy.png",
        "sounds/pop.mp3",
        "sounds/sparkle.mp3",
        "sounds/bark.mp3",
        "sounds/roll.mp3",
        "music/marimba.mp3",
    ]:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).touch()
    return tmp_path


def test_episode_one_passes(assets: Path) -> None:
    assert check(EPISODE_ONE, assets) == []


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda s: s["scenes"][0].update(narration="숫자 1이에요."), "아라비아 숫자"),
        (lambda s: s["scenes"][0].update(narration="안녕!"), "숫자 이름이 없습니다: 숫자 일"),
        (lambda s: s["scenes"][0].update(caption="열 글자가 넘는 긴 자막"), "caption"),
        (lambda s: s["scenes"][1].update(sound="meow"), "assets/sounds/meow.mp3"),
        (lambda s: s["scenes"][1].update(sounds="bark"), "모르는 키입니다: sounds"),
        (lambda s: s["scenes"][5].update(count_words=["둘"]), "하나·한(으)로 시작하지"),
        (lambda s: s["scenes"][5].update(count_words=["하나", "둘"]), "count_words가 2개"),
        (lambda s: s["scenes"][5].update(count_words=["한"]), "차례대로 없습니다: 한"),
        (lambda s: s["scenes"][5].update(count=2), "number(1)"),
        (lambda s: s["scenes"][6].pop("pause"), "repeat 장면에는 pause"),
        (lambda s: s["scenes"].pop(5), "빠진 section: count"),
        (lambda s: s["scenes"].reverse(), "순서가 아닙니다"),
        (lambda s: s.update(background="park"), "assets/backgrounds/park-16x9.png"),
    ],
)
def test_finds_problem(
    assets: Path, change: Callable[[dict[str, Any]], object], expected: str
) -> None:
    data = copy.deepcopy(EPISODE_ONE)
    change(data)
    assert any(expected in problem for problem in check(data, assets))
