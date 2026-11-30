#!/usr/bin/env python3
"""
圖片大小上限回歸測試（#269）

舊實作拿用戶端宣稱的 size 和同一則訊息帶來的 image_size_limit 比對，
解碼後的實際大小從沒檢查，上限設成 0 還會關掉檢查。現在以解碼後的大小
判斷，用戶端送來的上限只能調低伺服器上限 MAX_IMAGE_SIZE_HARD_LIMIT。
"""

import base64

import pytest

from mcp_feedback_enhanced.web.models import feedback_session
from mcp_feedback_enhanced.web.models.feedback_session import WebFeedbackSession


def _image(size: int) -> dict:
    """解碼後是 size bytes、卻宣稱只有 1 byte 的圖片"""
    return {
        "name": "shot.png",
        "data": base64.b64encode(b"x" * size).decode("ascii"),
        "size": 1,
    }


async def _kept_sizes(project_dir, images, settings) -> list[int]:
    session = WebFeedbackSession("img-limit", str(project_dir), "測試摘要")
    try:
        await session.submit_feedback("回饋", images, settings)
        return [img["size"] for img in session.images]
    finally:
        session._cleanup_sync()


@pytest.mark.asyncio
async def test_configured_limit_checks_decoded_size(test_project_dir):
    kept = await _kept_sizes(
        test_project_dir, [_image(1025), _image(1024)], {"image_size_limit": 1024}
    )
    assert kept == [1024]


@pytest.mark.asyncio
@pytest.mark.parametrize("requested", [0, -1, 10**12, "0", None])
async def test_client_cannot_disable_or_raise_server_cap(
    test_project_dir, monkeypatch, requested
):
    monkeypatch.setattr(feedback_session, "MAX_IMAGE_SIZE_HARD_LIMIT", 2048)
    kept = await _kept_sizes(
        test_project_dir, [_image(2049), _image(2048)], {"image_size_limit": requested}
    )
    assert kept == [2048]
