"""OpenAI 이미지 API로 사물·캐릭터·배경 그림을 만든다 (docs/SPEC.md "6. 기술 스택"의 그림 만들기).

만든 그림은 `output/images/`에 저장한다. 운영자가 견본 페이지에서 고른 그림만 `assets/`로 옮긴다.
"""

import base64
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx

from kids_numbers.config import OUTPUT_DIR

IMAGES_DIR = OUTPUT_DIR / "images"

# 운영자가 같은 사과를 flare와 견줘 골랐다 (2026-12-22, docs/SPEC.md "10. 결정 기록").
MODEL = "gpt-image-2.6-sunburst"

# 모든 그림에 똑같이 붙여 그림체를 맞춘다. 바꾸면 이미 만든 그림과 그림체가 달라진다.
# 운영자가 사과 견본으로 확인했다 (2026-12-22).
STYLE = (
    "Style: cute and simple 2D cartoon illustration for toddlers aged 3 to 5, "
    "soft rounded shapes, clean slightly thick outlines, bright cheerful colors, "
    "gentle soft shading. No text, letters, numbers or logos."
)
# 사물·캐릭터는 영상 코드가 배경 위에 개수만큼 놓으므로 하나만, 주변 없이 그린다.
ITEM_RULE = (
    "Draw exactly one subject, centered and fully in frame, with nothing else around it: "
    "no ground, no cast shadow, no scenery."
)
# 배경 가운데에는 영상 코드가 사물과 숫자를 놓으므로 비워 둔다.
BACKGROUND_RULE = (
    "A background scene only, with no people, animals or characters. "
    "Keep the middle area simple and uncluttered so objects can be placed on top."
)

ITEM_SIZE = "1024x1024"
# 변이 16의 배수여야 해서 1920×1080보다 조금 큰 정확한 16:9로 만들고 영상에서 줄인다.
BACKGROUND_SIZES = {"16x9": "2048x1152"}

# 100만 토큰당 달러. gpt-image-2.6의 flare와 sunburst가 같다 (2026-12-22 확인).
# shortcut: 모델마다 다를 수 있다. 2.6이 아닌 모델을 쓰면 가격을 다시 확인한다.
PRICE_PER_MILLION = {"text_input": 5.0, "image_input": 8.0, "output": 30.0}


class ImageError(Exception):
    """그림을 만들지 못했다."""


def cost(usage: dict[str, Any]) -> float:
    """응답의 `usage`(토큰 수)로 그림 한 장의 비용(달러)을 계산한다."""
    inputs = usage["input_tokens_details"]
    return (
        inputs["text_tokens"] * PRICE_PER_MILLION["text_input"]
        + inputs["image_tokens"] * PRICE_PER_MILLION["image_input"]
        + usage["output_tokens"] * PRICE_PER_MILLION["output"]
    ) / 1_000_000


def make(
    name: str,
    description: str,
    *,
    api_key: str,
    background: bool = False,
    model: str = MODEL,
    quality: str = "medium",
    out_dir: Path = IMAGES_DIR,
) -> Iterator[tuple[Path, float]]:
    """그림을 만들어 `out_dir`에 PNG로 저장하고, 한 장씩 (파일, 비용 달러)을 돌려준다.

    사물·캐릭터는 배경이 투명한 정사각형 한 장(`<name>.png`), 배경은 16:9 한 장
    (`<name>-16x9.png`)이다. 같은 이름의 파일은 덮어쓴다.
    """
    if background:
        prompt = "\n".join([description, BACKGROUND_RULE, STYLE])
        jobs = {f"{name}-{ratio}.png": size for ratio, size in BACKGROUND_SIZES.items()}
    else:
        prompt = "\n".join([description, ITEM_RULE, STYLE])
        jobs = {f"{name}.png": ITEM_SIZE}
    out_dir.mkdir(parents=True, exist_ok=True)
    for filename, size in jobs.items():
        response = httpx.post(
            "https://api.openai.com/v1/images/generations",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "prompt": prompt,
                "size": size,
                "quality": quality,
                "background": "opaque" if background else "transparent",
                "output_format": "png",
            },
            timeout=300,
        )
        if response.is_error:
            raise ImageError(f"그림 만들기 실패 ({response.status_code}): {response.text}")
        data = response.json()
        path = out_dir / filename
        path.write_bytes(base64.b64decode(data["data"][0]["b64_json"]))
        yield path, cost(data["usage"])
