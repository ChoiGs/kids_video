import base64
import subprocess
from pathlib import Path

import httpx
import pytest

from kids_numbers import images


def test_cost_of_low_quality_square() -> None:
    # 2026-12-21 시험: gpt-image-2.6, 1024×1024 low 한 장
    usage = {"input_tokens_details": {"text_tokens": 18, "image_tokens": 0}, "output_tokens": 824}
    assert images.cost(usage) == pytest.approx(0.02481)


def test_make_item_and_background(tmp_path, monkeypatch) -> None:
    sent = []

    def fake_post(url: str, **kwargs) -> httpx.Response:
        sent.append(kwargs["json"])
        usage = {"input_tokens_details": {"text_tokens": 10, "image_tokens": 0}, "output_tokens": 0}
        image = base64.b64encode(b"png").decode()
        return httpx.Response(200, json={"data": [{"b64_json": image}], "usage": usage})

    monkeypatch.setattr(httpx, "post", fake_post)

    item = list(images.make("apple", "A red apple", api_key="k", out_dir=tmp_path))
    assert [path.name for path, _ in item] == ["apple.png"]
    assert sent[0]["background"] == "transparent"
    assert images.ITEM_RULE in sent[0]["prompt"] and images.STYLE in sent[0]["prompt"]
    assert (tmp_path / "apple.png").read_bytes() == b"png"

    sent.clear()
    scene = list(images.make("park", "A park", api_key="k", background=True, out_dir=tmp_path))
    assert [path.name for path, _ in scene] == ["park-16x9.png"]
    assert [body["size"] for body in sent] == ["2048x1152"]
    assert all(body["background"] == "opaque" for body in sent)
    assert all(images.BACKGROUND_RULE in body["prompt"] for body in sent)


def ffmpeg(*args: str, data: bytes) -> bytes:
    command = ["ffmpeg", "-v", "error", *args, "-"]
    return subprocess.run(command, input=data, capture_output=True, check=True).stdout


def test_make_adds_to_base_picture(tmp_path: Path, monkeypatch) -> None:
    sent = {}

    def fake_post(url: str, **kwargs) -> httpx.Response:
        sent.update(kwargs["json"], url=url)
        usage = {"input_tokens_details": {"text_tokens": 0, "image_tokens": 0}, "output_tokens": 0}
        return httpx.Response(200, json={"data": [{"b64_json": ""}], "usage": usage})

    monkeypatch.setattr(httpx, "post", fake_post)
    base = tmp_path / "puppy.png"
    pixels = bytes([10, 20, 30, 0, 10, 20, 30, 255])  # 투명한 점과 불투명한 점
    raw = ("-f", "rawvideo", "-pix_fmt", "rgba")
    png = ffmpeg(*raw, "-s", "2x1", "-i", "-", "-f", "image2pipe", "-c:v", "png", data=pixels)
    base.write_bytes(png)

    list(images.make("puppy-cap", "Add a cap", api_key="k", base=base, out_dir=tmp_path))
    assert sent["url"].endswith("/v1/images/edits")
    head, encoded = sent["images"][0]["image_url"].split(",")
    assert head == "data:image/png;base64"
    # 투명한 점에 숨은 색만 흰색이 된다
    decoded = ffmpeg("-i", "-", *raw, data=base64.b64decode(encoded))
    assert decoded == bytes([255, 255, 255, 0, 10, 20, 30, 255])
    assert images.EDIT_RULE in sent["prompt"] and sent["background"] == "transparent"
    assert base.read_bytes() == png


def test_make_raises_on_api_error(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(httpx, "post", lambda url, **kwargs: httpx.Response(400, text="bad size"))
    with pytest.raises(images.ImageError, match="bad size"):
        list(images.make("apple", "A red apple", api_key="k", out_dir=tmp_path))
