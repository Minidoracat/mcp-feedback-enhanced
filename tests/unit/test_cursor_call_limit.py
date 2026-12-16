#!/usr/bin/env python3
"""Cursor 單次工具呼叫 3600 秒上限的因應：進度心跳、可調上限、到期續期

背景：Cursor 對單次工具呼叫有 3600 秒的硬上限（"Maximum total timeout exceeded"）。
等待超過上限後 Cursor 會放棄該呼叫並讓該 progressToken 作廢；伺服器若仍持續送進度
通知，Cursor 收到「unknown token」的通知，會把整個 MCP 連線標成 error。
"""

import asyncio
from types import SimpleNamespace

import pytest

from mcp_feedback_enhanced import server
from mcp_feedback_enhanced.server import (
    DEFAULT_FEEDBACK_TIMEOUT,
    DEFAULT_MAX_FEEDBACK_TIMEOUT,
    MAX_FEEDBACK_TIMEOUT,
    _env_int,
    progress_heartbeat,
    resolve_feedback_timeout,
)
from mcp_feedback_enhanced.web.models import (
    FeedbackWaitExpiredError,
    WebFeedbackSession,
    feedback_session,
)


CURSOR_TOOL_CALL_HARD_LIMIT = 3600


class FakeCtx:
    """記錄進度通知的假 Context"""

    def __init__(self, fail_after: int | None = None):
        self.calls: list[tuple[float, float | None]] = []
        self.fail_after = fail_after

    async def report_progress(self, progress, total=None, message=None):
        if self.fail_after is not None and len(self.calls) >= self.fail_after:
            raise RuntimeError("connection closed")
        self.calls.append((progress, total))


@pytest.fixture
def fast_heartbeat(monkeypatch):
    monkeypatch.setattr(server, "HEARTBEAT_INTERVAL_SECONDS", 0.01)


def _tool_fn():
    return getattr(server.interactive_feedback, "fn", server.interactive_feedback)


class TestDefaultsUnchanged:
    def test_default_max_timeout_is_unchanged(self):
        """未設定環境變數時，上限維持 86400"""
        assert DEFAULT_MAX_FEEDBACK_TIMEOUT == 86400

    def test_heartbeat_never_outlives_cursor_limit(self):
        assert server.HEARTBEAT_MAX_SECONDS < CURSOR_TOOL_CALL_HARD_LIMIT


class TestEnvInt:
    def test_unset_returns_default(self, monkeypatch):
        monkeypatch.delenv("X_TEST", raising=False)
        assert _env_int("X_TEST", 7) == 7

    @pytest.mark.parametrize("raw", ["", "  ", "abc", "1.5", "-5"])
    def test_invalid_returns_default(self, monkeypatch, raw):
        monkeypatch.setenv("X_TEST", raw)
        assert _env_int("X_TEST", 7) == 7

    def test_valid_value_is_used(self, monkeypatch):
        monkeypatch.setenv("X_TEST", " 3300 ")
        assert _env_int("X_TEST", 7) == 3300

    def test_below_minimum_returns_default(self, monkeypatch):
        monkeypatch.setenv("X_TEST", "10")
        assert _env_int("X_TEST", 7, minimum=60) == 7

    def test_zero_is_allowed_by_default(self, monkeypatch):
        """MCP_HEARTBEAT_INTERVAL=0 代表關閉心跳"""
        monkeypatch.setenv("X_TEST", "0")
        assert _env_int("X_TEST", 30) == 0


class TestLoweredMaxTimeout:
    def test_default_fallback_never_exceeds_lowered_max(self, monkeypatch):
        """MCP_MAX_FEEDBACK_TIMEOUT 調得比預設 timeout 還低時，無法解析的值不得超過上限"""
        monkeypatch.setattr(server, "MAX_FEEDBACK_TIMEOUT", 120)
        assert resolve_feedback_timeout("abc") == 120

    def test_requests_above_lowered_max_are_clamped(self, monkeypatch):
        monkeypatch.setattr(server, "MAX_FEEDBACK_TIMEOUT", 3300)
        assert resolve_feedback_timeout(86400) == 3300

    def test_default_is_kept_when_below_max(self):
        assert resolve_feedback_timeout("abc") == min(
            DEFAULT_FEEDBACK_TIMEOUT, MAX_FEEDBACK_TIMEOUT
        )


class TestProgressHeartbeat:
    @pytest.mark.asyncio
    async def test_none_ctx_is_noop(self):
        async with progress_heartbeat(None, 100):
            pass

    @pytest.mark.asyncio
    async def test_interval_zero_disables_heartbeat(self, monkeypatch):
        monkeypatch.setattr(server, "HEARTBEAT_INTERVAL_SECONDS", 0)
        ctx = FakeCtx()
        async with progress_heartbeat(ctx, 100):
            await asyncio.sleep(0.05)

        assert ctx.calls == []

    @pytest.mark.asyncio
    async def test_sends_progress_with_fixed_total(self, fast_heartbeat):
        ctx = FakeCtx()
        async with progress_heartbeat(ctx, 1):
            await asyncio.sleep(0.15)

        assert len(ctx.calls) >= 3
        assert len({total for _, total in ctx.calls}) == 1, "total 必須固定"
        progresses = [p for p, _ in ctx.calls]
        assert progresses == sorted(progresses)

    @pytest.mark.asyncio
    async def test_never_exceeds_total_ticks(self, fast_heartbeat):
        """心跳次數不得超過 timeout / 間隔"""
        ctx = FakeCtx()
        async with progress_heartbeat(ctx, 0.055):  # 最多 5 次
            await asyncio.sleep(0.3)

        assert 3 <= len(ctx.calls) <= 5

    @pytest.mark.asyncio
    async def test_capped_by_heartbeat_max_seconds(self, monkeypatch):
        """timeout 再長，心跳也只送到 HEARTBEAT_MAX_SECONDS"""
        monkeypatch.setattr(server, "HEARTBEAT_INTERVAL_SECONDS", 0.02)
        monkeypatch.setattr(server, "HEARTBEAT_MAX_SECONDS", 0.07)  # 最多 3 次
        ctx = FakeCtx()
        async with progress_heartbeat(ctx, 86400):
            await asyncio.sleep(0.3)

        assert 2 <= len(ctx.calls) <= 3

    @pytest.mark.asyncio
    async def test_interval_larger_than_window_sends_nothing(self, monkeypatch):
        """間隔大於整個視窗時一次都不送（不得強制排一次超過截止時間的心跳）"""
        monkeypatch.setattr(server, "HEARTBEAT_INTERVAL_SECONDS", 0.2)
        monkeypatch.setattr(server, "HEARTBEAT_MAX_SECONDS", 0.05)
        ctx = FakeCtx()
        async with progress_heartbeat(ctx, 86400):
            await asyncio.sleep(0.4)

        assert ctx.calls == []

    @pytest.mark.asyncio
    async def test_interval_larger_than_timeout_sends_nothing(self, monkeypatch):
        """間隔大於 timeout 時同樣一次都不送"""
        monkeypatch.setattr(server, "HEARTBEAT_INTERVAL_SECONDS", 0.2)
        ctx = FakeCtx()
        async with progress_heartbeat(ctx, 0.05):
            await asyncio.sleep(0.4)

        assert ctx.calls == []

    @pytest.mark.asyncio
    async def test_slow_send_does_not_extend_past_deadline(self, monkeypatch):
        """送出本身很慢時，下一次心跳會超過截止時間就不送"""
        monkeypatch.setattr(server, "HEARTBEAT_INTERVAL_SECONDS", 0.02)
        monkeypatch.setattr(server, "HEARTBEAT_MAX_SECONDS", 0.07)

        class SlowCtx(FakeCtx):
            async def report_progress(self, progress, total=None, message=None):
                await asyncio.sleep(0.05)
                await super().report_progress(progress, total, message)

        ctx = SlowCtx()
        async with progress_heartbeat(ctx, 86400):
            await asyncio.sleep(0.4)

        assert len(ctx.calls) == 1, "第一次送出佔掉了視窗，不得再排下一次"

    @pytest.mark.asyncio
    async def test_stops_after_exit(self, fast_heartbeat):
        """呼叫結束後不得再送通知，否則 Cursor 會收到 unknown token"""
        ctx = FakeCtx()
        async with progress_heartbeat(ctx, 10):
            await asyncio.sleep(0.05)
        sent = len(ctx.calls)

        await asyncio.sleep(0.1)

        assert len(ctx.calls) == sent

    @pytest.mark.asyncio
    async def test_stops_when_call_is_cancelled(self, fast_heartbeat):
        ctx = FakeCtx()

        async def call():
            async with progress_heartbeat(ctx, 10):
                await asyncio.sleep(60)

        task = asyncio.create_task(call())
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        sent = len(ctx.calls)

        await asyncio.sleep(0.1)

        assert len(ctx.calls) == sent

    @pytest.mark.asyncio
    async def test_stops_on_send_failure_without_breaking_call(self, fast_heartbeat):
        ctx = FakeCtx(fail_after=2)
        async with progress_heartbeat(ctx, 10):
            await asyncio.sleep(0.2)
            body_finished = True

        assert body_finished
        assert len(ctx.calls) == 2


class TestRenewOnExpiry:
    """只有「自然到期」才續期；關閉介面等其他 TimeoutError 一律是「使用者已離開」"""

    @staticmethod
    def _patch_launch(monkeypatch, exc: BaseException, elapsed: float = 0.0):
        clock = [0.0]
        monkeypatch.setattr(server, "time", SimpleNamespace(monotonic=lambda: clock[0]))

        async def fake_launch(*_args):
            clock[0] += elapsed
            raise exc

        monkeypatch.setattr(server, "launch_web_feedback_ui", fake_launch)

    @pytest.mark.asyncio
    async def test_disabled_by_default_keeps_stop_instruction(self, monkeypatch):
        """預設行為不變（#125）：到期仍叫 AI 結束"""
        monkeypatch.setattr(server, "RENEW_ON_EXPIRY", False)
        self._patch_launch(
            monkeypatch, FeedbackWaitExpiredError("逾時", session_id="A"), elapsed=600
        )

        result = await _tool_fn()(project_directory=".", summary="摘要", timeout=600)

        text = result[0].text
        assert "不要再次呼叫 interactive_feedback" in text
        assert "請立即再次呼叫" not in text

    @pytest.mark.asyncio
    async def test_enabled_natural_expiry_asks_ai_to_call_again(self, monkeypatch):
        monkeypatch.setattr(server, "RENEW_ON_EXPIRY", True)
        self._patch_launch(
            monkeypatch, FeedbackWaitExpiredError("逾時", session_id="A"), elapsed=600
        )

        result = await _tool_fn()(project_directory=".", summary="摘要", timeout=600)

        text = result[0].text
        assert "請立即再次呼叫 interactive_feedback" in text
        assert "Call interactive_feedback again" in text
        assert 'renewal_id="A"' in text
        assert "不要再次呼叫" not in text

    @pytest.mark.asyncio
    @pytest.mark.parametrize("elapsed", [20, 515, 590, 600])
    async def test_enabled_ui_closed_never_renews(self, monkeypatch, elapsed):
        """關閉介面（#162）不論落在視窗的哪個時間點都不續期；

        例：timeout=600、第 515 秒關頁，75 秒斷線計時約第 590 秒記成「已關閉介面」，
        落在最後 15 秒內。這個結果仍必須是 #125 的「使用者已離開」。
        """
        monkeypatch.setattr(server, "RENEW_ON_EXPIRY", True)
        self._patch_launch(
            monkeypatch, TimeoutError("使用者已關閉回饋介面"), elapsed=elapsed
        )

        result = await _tool_fn()(project_directory=".", summary="摘要", timeout=600)

        text = result[0].text
        assert "不要再次呼叫 interactive_feedback" in text
        assert "請立即再次呼叫" not in text


class TestSessionDistinguishesExpiryFromClose:
    """wait_for_feedback：自然到期丟 FeedbackWaitExpiredError，關閉介面丟一般 TimeoutError"""

    @pytest.mark.asyncio
    async def test_natural_timeout_raises_expired_error(self, test_project_dir):
        session = WebFeedbackSession("t-expired", str(test_project_dir), "摘要")
        try:
            with pytest.raises(FeedbackWaitExpiredError):
                await session.wait_for_feedback(timeout=2)
        finally:
            session._cleanup_sync()

    @pytest.mark.asyncio
    async def test_ui_closed_raises_plain_timeout_error(
        self, monkeypatch, test_project_dir
    ):
        monkeypatch.setattr(feedback_session, "CLIENT_DISCONNECT_GRACE_SECONDS", 0.2)
        session = WebFeedbackSession("t-closed", str(test_project_dir), "摘要")
        try:
            session.on_client_disconnected()
            with pytest.raises(TimeoutError, match="使用者已關閉回饋介面") as info:
                await session.wait_for_feedback(timeout=60)
        finally:
            session._cleanup_sync()

        assert not isinstance(info.value, FeedbackWaitExpiredError)
