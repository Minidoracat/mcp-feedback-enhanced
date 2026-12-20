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


@pytest.fixture
def virtual_time(monkeypatch):
    """假時鐘：sleep 直接把時間往前推，心跳次數與 CI 機器的排程快慢無關"""
    clock = [0.0]
    real_sleep = asyncio.sleep

    async def fake_sleep(delay, result=None):
        clock[0] += delay
        await real_sleep(0)
        return result

    monkeypatch.setattr(server, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(server, "HEARTBEAT_INTERVAL_SECONDS", 30)
    return clock


async def _heartbeat_until_done(ctx, total_seconds):
    """搭配 virtual_time：等心跳自己停下（到截止時間或送出失敗）才離開"""
    before = asyncio.all_tasks()
    async with progress_heartbeat(ctx, total_seconds):
        (beat,) = asyncio.all_tasks() - before
        await beat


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
    async def test_sends_progress_with_fixed_total(self, virtual_time):
        """每 30 秒一次、total 固定，次數不超過 timeout / 間隔"""
        ctx = FakeCtx()
        await _heartbeat_until_done(ctx, 100)  # 第 30、60、90 秒

        assert ctx.calls == [(1, 3), (2, 3), (3, 3)]

    @pytest.mark.asyncio
    async def test_capped_by_heartbeat_max_seconds(self, virtual_time):
        """timeout 再長，心跳也只送到 HEARTBEAT_MAX_SECONDS"""
        ctx = FakeCtx()
        await _heartbeat_until_done(ctx, 86400)

        assert len(ctx.calls) == server.HEARTBEAT_MAX_SECONDS // 30

    @pytest.mark.asyncio
    async def test_interval_larger_than_window_sends_nothing(
        self, virtual_time, monkeypatch
    ):
        """間隔大於整個視窗時一次都不送（不得強制排一次超過截止時間的心跳）"""
        monkeypatch.setattr(
            server, "HEARTBEAT_INTERVAL_SECONDS", server.HEARTBEAT_MAX_SECONDS + 1
        )
        ctx = FakeCtx()
        await _heartbeat_until_done(ctx, 86400)

        assert ctx.calls == []

    @pytest.mark.asyncio
    async def test_interval_larger_than_timeout_sends_nothing(self, virtual_time):
        """間隔大於 timeout 時同樣一次都不送"""
        ctx = FakeCtx()
        await _heartbeat_until_done(ctx, 20)

        assert ctx.calls == []

    @pytest.mark.asyncio
    async def test_slow_send_does_not_extend_past_deadline(
        self, virtual_time, monkeypatch
    ):
        """送出本身很慢時，下一次心跳會超過截止時間就不送"""
        monkeypatch.setattr(server, "HEARTBEAT_INTERVAL_SECONDS", 20)
        monkeypatch.setattr(server, "HEARTBEAT_MAX_SECONDS", 70)

        class SlowCtx(FakeCtx):
            async def report_progress(self, progress, total=None, message=None):
                virtual_time[0] += 50  # 第 20 秒開始送，第 70 秒才送完
                await super().report_progress(progress, total, message)

        ctx = SlowCtx()
        await _heartbeat_until_done(ctx, 86400)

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
    async def test_stops_on_send_failure_without_breaking_call(self, virtual_time):
        ctx = FakeCtx(fail_after=2)
        # 第 3 次送出丟例外；不得往外傳，呼叫本身照常結束
        await _heartbeat_until_done(ctx, 3300)

        assert len(ctx.calls) == 2
        assert virtual_time[0] == 90, "失敗後立即停止，不得繼續排到截止時間"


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
