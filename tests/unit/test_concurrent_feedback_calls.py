#!/usr/bin/env python3
"""同一個 MCP 伺服器同時收到多個回饋請求（#142）

舊版第二個呼叫一進來就取代還在等回饋的第一個會話：同一個頁面之後送出的回饋
全進到第二個，第一個只能等到逾時。現在後到的呼叫排隊，前一個送出、逾時或
關閉介面後才建立自己的會話。
"""

import asyncio
import time
import webbrowser

import pytest

from mcp_feedback_enhanced import server
from mcp_feedback_enhanced.web import main as web_main
from mcp_feedback_enhanced.web.models import (
    SessionStatus,
    WebFeedbackSession,
    feedback_session,
)
from mcp_feedback_enhanced.web.utils import browser


async def wait_until(predicate, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "等待條件逾時"
        await asyncio.sleep(0.02)


@pytest.fixture
async def env(monkeypatch, web_ui_manager, test_project_dir):
    """Web 模式、不啟動真實伺服器、只攔最底層的 webbrowser.open

    寫成 async fixture：收尾要在 event loop 關閉前執行，否則關 loop 時會等還在
    等回饋的執行緒到逾時（測試失敗時就是這樣卡住）。
    """
    monkeypatch.delenv("MCP_DESKTOP_MODE", raising=False)
    monkeypatch.setattr(web_main, "get_web_ui_manager", lambda: web_ui_manager)
    monkeypatch.setattr(web_ui_manager, "start_server", lambda: None)
    monkeypatch.setattr(browser, "is_wsl_environment", lambda: False)
    # 「介面被關閉」的測試不必等 75 秒寬限
    monkeypatch.setattr(feedback_session, "CLIENT_DISCONNECT_GRACE_SECONDS", 0.2)

    opened: list[str] = []

    def fake_open(url, *_args, **_kwargs):
        opened.append(url)
        return True

    monkeypatch.setattr(webbrowser, "open", fake_open)
    yield web_ui_manager, str(test_project_dir), opened
    # 叫醒還在等回饋的執行緒
    for session in web_ui_manager.sessions.values():
        session.feedback_completed.set()


def launch(project_dir: str, summary: str, timeout: int = 600) -> asyncio.Task:
    return asyncio.create_task(
        web_main.launch_web_feedback_ui(project_dir, summary, timeout)
    )


class TestSecondCallQueues:
    @pytest.mark.asyncio
    async def test_second_call_waits_instead_of_taking_over(self, env, web_client):
        manager, project_dir, opened = env
        base = f"{manager.host}:{manager.port}"

        call_a = launch(project_dir, "摘要 A")
        await wait_until(lambda: manager.get_current_session() is not None)
        session_a = manager.get_current_session()

        with web_client.websocket_connect(
            f"ws://{base}/ws", headers={"origin": f"http://{base}"}
        ) as ws:
            ws.receive_json()  # connection_established

            call_b = launch(project_dir, "摘要 B")
            await asyncio.sleep(0.3)
            assert manager.get_current_session() is session_a, "B 不得搶走 A"
            assert len(manager.sessions) == 1

            ws.send_json({"type": "submit_feedback", "feedback": "回 A"})
            result_a = await asyncio.wait_for(call_a, 5)
            assert result_a["interactive_feedback"] == "回 A"

            await wait_until(lambda: manager.get_current_session() is not session_a)
            session_b = manager.get_current_session()
            assert session_b.summary == "摘要 B"
            assert session_b.status is SessionStatus.WAITING
            assert session_a.status is SessionStatus.COMPLETED

            ws.send_json({"type": "submit_feedback", "feedback": "回 B"})
            result_b = await asyncio.wait_for(call_b, 5)
            assert result_b["interactive_feedback"] == "回 B"

        assert len(opened) == 1, "B 要沿用已開的分頁，不另開瀏覽器"

    @pytest.mark.asyncio
    async def test_queue_timeout_raises_busy_and_leaves_first_alone(
        self, env, monkeypatch
    ):
        manager, project_dir, _opened = env
        monkeypatch.setattr(web_main, "QUEUE_RESERVE_SECONDS", 59)

        call_a = launch(project_dir, "摘要 A")
        await wait_until(lambda: manager.get_current_session() is not None)
        session_a = manager.get_current_session()

        # timeout 60 扣掉保留的 59 秒，只能排 1 秒
        with pytest.raises(web_main.FeedbackUIBusyError):
            await web_main.launch_web_feedback_ui(project_dir, "摘要 B", 60)

        assert manager.get_current_session() is session_a
        assert len(manager.sessions) == 1
        assert session_a.status is SessionStatus.WAITING

        await session_a.submit_feedback("回 A", [])
        assert (await asyncio.wait_for(call_a, 5))["interactive_feedback"] == "回 A"

    @pytest.mark.asyncio
    async def test_cancelled_waiter_leaves_queue_and_wait_time_is_deducted(
        self, env, monkeypatch
    ):
        manager, project_dir, _opened = env
        given: dict[str, int] = {}
        original_wait = WebFeedbackSession.wait_for_feedback

        async def recording_wait(self, timeout=600):
            given[self.summary] = timeout
            return await original_wait(self, timeout)

        monkeypatch.setattr(WebFeedbackSession, "wait_for_feedback", recording_wait)

        call_a = launch(project_dir, "A")
        await wait_until(lambda: manager.get_current_session() is not None)
        session_a = manager.get_current_session()
        call_c = launch(project_dir, "C")
        call_d = launch(project_dir, "D")
        await asyncio.sleep(0.1)
        call_c.cancel()  # 例如客戶端送了 notifications/cancelled
        await asyncio.sleep(1.1)

        await session_a.submit_feedback("回 A", [])
        await asyncio.wait_for(call_a, 5)
        await wait_until(lambda: manager.get_current_session() is not session_a)
        session_d = manager.get_current_session()

        assert session_d.summary == "D", "取消的 C 不得建立會話"
        assert sorted(s.summary for s in manager.sessions.values()) == ["A", "D"]
        assert given["D"] <= 599, "排隊的時間要從 D 的 timeout 扣掉"

        await session_d.submit_feedback("回 D", [])
        assert (await asyncio.wait_for(call_d, 5))["interactive_feedback"] == "回 D"
        with pytest.raises(asyncio.CancelledError):
            await call_c

    @pytest.mark.asyncio
    async def test_next_call_gets_its_turn_after_first_ui_is_closed(
        self, env, web_client
    ):
        manager, project_dir, opened = env
        base = f"{manager.host}:{manager.port}"

        call_a = launch(project_dir, "A")
        await wait_until(lambda: manager.get_current_session() is not None)
        with web_client.websocket_connect(
            f"ws://{base}/ws", headers={"origin": f"http://{base}"}
        ) as ws:
            ws.receive_json()  # connection_established
            call_b = launch(project_dir, "B")
            await asyncio.sleep(0.1)

        # 分頁關掉、寬限到期：A 以「沒有回饋」結束，介面要讓給 B
        with pytest.raises(TimeoutError, match="關閉"):
            await asyncio.wait_for(call_a, 5)
        await wait_until(lambda: manager.get_current_session().summary == "B")
        assert len(opened) == 2, "A 的分頁已關，B 要另開"

        await manager.get_current_session().submit_feedback("回 B", [])
        assert (await asyncio.wait_for(call_b, 5))["interactive_feedback"] == "回 B"

    @pytest.mark.asyncio
    async def test_cancelled_holder_hands_ui_to_next_call(self, env):
        manager, project_dir, _opened = env

        call_a = launch(project_dir, "A")
        await wait_until(lambda: manager.get_current_session() is not None)
        call_b = launch(project_dir, "B")
        await asyncio.sleep(0.1)
        call_a.cancel()  # 客戶端取消了正在顯示的那個呼叫

        await wait_until(lambda: manager.get_current_session().summary == "B")
        await manager.get_current_session().submit_feedback("回 B", [])
        assert (await asyncio.wait_for(call_b, 5))["interactive_feedback"] == "回 B"


class TestRenewal:
    @pytest.mark.asyncio
    async def test_expired_call_can_resume_after_another_conversation(
        self, env, web_client, monkeypatch
    ):
        manager, project_dir, opened = env
        monkeypatch.setattr(web_main, "QUEUE_RESERVE_SECONDS", 0)
        base = f"{manager.host}:{manager.port}"

        def start(renewal_id="", timeout=60):
            return asyncio.create_task(
                web_main.launch_web_feedback_ui(
                    project_dir, "同一個摘要", timeout, renewal_id=renewal_id
                )
            )

        a = start(timeout=2)
        await wait_until(lambda: manager.get_current_session() is not None)
        with web_client.websocket_connect(
            f"ws://{base}/ws", headers={"origin": f"http://{base}"}
        ) as ws:

            async def next_round():
                # TestClient 的 receive_json 是同步的，不能阻塞發送換輪通知的事件迴圈。
                async with asyncio.timeout(5):
                    while True:
                        message = await asyncio.to_thread(ws.receive_json)
                        if message["type"] == "session_updated":
                            return message["session_info"]

            first = (await next_round())["session_id"]
            b = start()
            with pytest.raises(web_main.FeedbackWaitExpiredError) as expired:
                await a
            assert expired.value.session_id == first
            other = await next_round()
            assert not other["renewed_from"]
            assert other["pending_renewals"] == [first]

            resumed = start(first)
            ws.send_json(
                {"type": "submit_feedback", "session_id": first, "feedback": "遲到的 A"}
            )
            assert (await next_round())["session_id"] == other["session_id"]
            ws.send_json(
                {
                    "type": "submit_feedback",
                    "session_id": other["session_id"],
                    "feedback": "回 B",
                }
            )
            assert (await asyncio.wait_for(b, 5))["interactive_feedback"] == "回 B"

            renewed = await next_round()
            assert renewed["renewed_from"] == first
            assert renewed["pending_renewals"] == []
            ws.send_json({"type": "submit_feedback", "feedback": "回 A"})
            result = await asyncio.wait_for(resumed, 5)
            assert result["interactive_feedback"] == "回 A"

        assert len(opened) == 1
        manager.create_session(project_dir, "同一個摘要", first)
        assert not manager.get_current_session().renewed_from, "同一個 ID 不能再用"

    @pytest.mark.asyncio
    async def test_renewal_cannot_move_to_another_project(self, env, monkeypatch):
        manager, project_dir, _ = env
        monkeypatch.setattr(web_main, "QUEUE_RESERVE_SECONDS", 0)
        with pytest.raises(web_main.FeedbackWaitExpiredError) as expired:
            await web_main.launch_web_feedback_ui(
                project_dir, "原摘要", 2, renewal_id=""
            )
        first = expired.value.session_id
        manager.create_session(project_dir + "/other", "原摘要", first)
        assert not manager.get_current_session().renewed_from
        manager.create_session(project_dir, "原摘要", first)
        assert manager.get_current_session().renewed_from == first


class TestBusyResult:
    @pytest.mark.asyncio
    async def test_busy_result_tells_ai_to_stop_without_claiming_user_left(
        self, monkeypatch
    ):
        async def fake_launch(*_args):
            raise web_main.FeedbackUIBusyError("排隊 570 秒仍未輪到")

        monkeypatch.setattr(server, "launch_web_feedback_ui", fake_launch)
        tool_fn = getattr(
            server.interactive_feedback, "fn", server.interactive_feedback
        )

        result = await tool_fn(project_directory=".", summary="摘要", timeout=600)

        text = result[0].text
        assert "do NOT call interactive_feedback again" in text
        assert "570" in text
        assert "Treat the user as away" not in text, "使用者根本沒看到這次的摘要"


class TestUserMessageSession:
    def test_user_message_goes_to_named_session(
        self, web_ui_manager, web_client, test_project_dir
    ):
        session_a = web_ui_manager.create_session(str(test_project_dir), "A")
        session_b = web_ui_manager.create_session(str(test_project_dir), "B")
        origin = {"origin": f"http://127.0.0.1:{web_ui_manager.port}"}

        named = web_client.post(
            "/api/add-user-message",
            json={"session_id": session_a, "content": "回 A"},
            headers=origin,
        )
        unnamed = web_client.post(
            "/api/add-user-message", json={"content": "沒帶 ID"}, headers=origin
        )

        assert named.status_code == unnamed.status_code == 200
        messages = {
            sid: [m["content"] for m in web_ui_manager.get_session(sid).user_messages]
            for sid in (session_a, session_b)
        }
        assert messages == {session_a: ["回 A"], session_b: ["沒帶 ID"]}
