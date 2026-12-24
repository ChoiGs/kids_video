import base64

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


def test_make_raises_on_api_error(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(httpx, "post", lambda url, **kwargs: httpx.Response(400, text="bad size"))
    with pytest.raises(images.ImageError, match="bad size"):
        list(images.make("apple", "A red apple", api_key="k", out_dir=tmp_path))
