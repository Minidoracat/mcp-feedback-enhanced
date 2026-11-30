#!/usr/bin/env python3
"""
DNS rebinding 的回歸測試（GHSA-r627-jm6x-pj5r）

攻擊者把自己的網域改指向 127.0.0.1 後，瀏覽器把那個網域的頁面當成同源：
GET 不帶 Origin，綁 0.0.0.0 時 Origin 又等於 Host，舊版的 Origin 檢查全部放行，
網頁可以讀會話內容，萬用綁定下還能寫設定、從 /ws 替使用者提交回饋。

伺服器現在依序檢查：
1. Host 必須是 localhost、IP 位址、綁定的主機或 MCP_WEB_ALLOWED_HOSTS，否則 400
2. 每次啟動的 token：只在 GET /?token= 收一次，換成 HttpOnly cookie，否則 401
3. 寫入與 /ws 的 Origin 必須與 Host 同源
"""

import socket
from pathlib import Path

import pytest
from fastapi import WebSocketDisconnect
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from mcp_feedback_enhanced.web.routes.main_routes import is_allowed_host


REBIND = "rebind.attacker.example"
SUMMARY = "機密摘要 secret-summary"
SETTINGS_FILE = Path.home() / ".config" / "mcp-feedback-enhanced" / "ui_settings.json"


@pytest.fixture
def manager(web_ui_manager, test_project_dir):
    web_ui_manager.create_session(str(test_project_dir), SUMMARY)
    session = web_ui_manager.get_current_session()
    yield web_ui_manager
    session._cleanup_sync()


def _client(manager, host: str = "127.0.0.1", port: int | None = None) -> TestClient:
    """瀏覽器連上 host:port 時的 TestClient，還沒有 token cookie"""
    return TestClient(manager.app, base_url=f"http://{host}:{port or manager.port}")


def _cookie(manager, port: int | None = None) -> dict[str, str]:
    """直接帶上正確的 token cookie（模擬攻擊者已經拿到它，只剩 Host 檢查）"""
    return {"cookie": f"mcp_feedback_token_{port or manager.port}={manager.auth_token}"}


def _routes(manager, method: str) -> list[str]:
    return [
        route.path
        for route in manager.app.routes
        if isinstance(route, APIRoute) and method in route.methods
    ]


def _settings_snapshot() -> bytes | None:
    return SETTINGS_FILE.read_bytes() if SETTINGS_FILE.exists() else None


class TestIsAllowedHost:
    @pytest.mark.parametrize("bound", ["127.0.0.1", "0.0.0.0", "::"])  # noqa: S104
    @pytest.mark.parametrize(
        "host_header",
        [
            f"{REBIND}:8765",
            "127.0.0.1.evil.com:8765",  # 前綴混淆
            "localhost.evil.com",
            "localhost.",
            "",
            "127.0.0.1:notaport",
            "evil.example@127.0.0.1:8765",  # userinfo
            "127.0.0.1:8765/evil",
            "127.0.0.1:8765#",  # 空 fragment 也不收
            "127.0.0.1:8765?",
        ],
    )
    def test_rebinding_and_malformed_hosts_rejected(self, host_header, bound):
        """綁萬用位址時也不得跳過 Host 檢查"""
        assert is_allowed_host(host_header, bound, frozenset()) is False

    @pytest.mark.parametrize(
        "host_header",
        [
            "127.0.0.1:8765",
            "localhost:9799",  # SSH 轉送到不同本機埠，不比埠
            "[::1]:8765",
            "192.168.1.50:8765",
            "LOCALHOST:1",
            "localhost",
        ],
    )
    def test_local_and_ip_hosts_allowed(self, host_header):
        assert is_allowed_host(host_header, "0.0.0.0", frozenset()) is True  # noqa: S104

    def test_bound_hostname_and_allow_list(self):
        assert is_allowed_host("devbox.lan:8765", "devbox.lan", frozenset()) is True
        allowed = frozenset({"dev.example.com"})
        assert is_allowed_host("Dev.Example.com:8765", "127.0.0.1", allowed) is True
        assert is_allowed_host("other.example.com:8765", "127.0.0.1", allowed) is False


class TestRebindingRejected:
    """通報的 PoC：rebinding 後的請求就算帶著有效 cookie，也只會拿到 400"""

    def test_read_endpoints_rejected(self, manager):
        client = _client(manager, host=REBIND)
        paths = [*_routes(manager, "GET"), "/static/css/styles.css"]
        assert "/api/all-sessions" in paths

        for path in paths:
            response = client.get(path, headers=_cookie(manager))
            assert response.status_code == 400, path
            assert SUMMARY not in response.text, path

    def test_write_rejected_on_wildcard_bind(self, manager):
        manager.host = "0.0.0.0"  # noqa: S104
        origin = f"http://{REBIND}:{manager.port}"
        before = _settings_snapshot()

        response = _client(manager, host=REBIND).post(
            "/api/save-settings",
            json={"autoSubmitEnabled": True},
            headers={"Origin": origin, **_cookie(manager)},
        )

        assert response.status_code == 400
        assert _settings_snapshot() == before

    def test_websocket_rejected_on_wildcard_bind(self, manager):
        manager.host = "0.0.0.0"  # noqa: S104
        origin = f"http://{REBIND}:{manager.port}"

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with _client(manager).websocket_connect(
                f"ws://{REBIND}:{manager.port}/ws",
                headers={"Origin": origin, **_cookie(manager)},
            ):
                pass

        assert exc_info.value.code == 4000
        assert manager.get_current_session().websocket is None

    def test_allowed_hosts_env_reaches_middleware(self, monkeypatch):
        """MCP_WEB_ALLOWED_HOSTS 列的名稱才放行，其他網域照樣 400"""
        from mcp_feedback_enhanced.web.main import WebUIManager

        monkeypatch.setenv("MCP_TEST_MODE", "true")
        monkeypatch.setenv("MCP_WEB_HOST", "0.0.0.0")  # noqa: S104
        monkeypatch.setenv("MCP_WEB_PORT", "0")
        monkeypatch.setenv("MCP_WEB_ALLOWED_HOSTS", " Dev.Example.com , ,devbox ")
        custom = WebUIManager()

        client = _client(custom, host="dev.example.com")
        assert client.get(f"/?token={custom.auth_token}").status_code == 200
        assert _client(custom, host="devbox").get("/").status_code == 401
        assert _client(custom, host=REBIND).get("/").status_code == 400


class TestToken:
    def test_token_url_sets_cookie_and_redirects(self, manager):
        client = _client(manager)

        response = client.get(manager.get_server_url(), follow_redirects=False)

        assert response.status_code == 303
        assert response.headers["location"] == "/"
        assert response.headers["cache-control"] == "no-store"
        set_cookie = response.headers["set-cookie"].lower()
        assert set_cookie.startswith(
            f"mcp_feedback_token_{manager.port}={manager.auth_token.lower()};"
        )
        for attribute in ("httponly", "samesite=lax", "path=/"):
            assert attribute in set_cookie, "cookie 必須 HttpOnly，網頁 JS 讀不到"

        page = client.get("/")
        assert page.status_code == 200
        assert SUMMARY in page.text

    def test_missing_token_rejected(self, manager):
        """每個路由都要 token：頁面不得洩漏摘要，寫入不得生效"""
        client = _client(manager)
        same_origin = {"Origin": f"http://127.0.0.1:{manager.port}"}
        before = _settings_snapshot()
        messages = len(manager.get_current_session().user_messages)

        for path in _routes(manager, "GET"):
            response = client.get(path)
            assert response.status_code == 401, path
            assert response.headers["cache-control"] == "no-store", path
            assert SUMMARY not in response.text, path
        for path in _routes(manager, "POST"):
            response = client.post(path, json={"content": "x"}, headers=same_origin)
            assert response.status_code == 401, path

        assert _settings_snapshot() == before
        assert len(manager.get_current_session().user_messages) == messages

    @pytest.mark.parametrize("query", ["?token=wrong", "?token=", "?token=%C3%A9", ""])
    def test_wrong_or_non_ascii_token_rejected(self, manager, query):
        """非 ASCII 的 token 不得讓 compare_digest 丟例外變成 500"""
        response = _client(manager).get(f"/{query}", follow_redirects=False)

        assert response.status_code == 401
        assert "set-cookie" not in response.headers
        assert "token" in response.text

    def test_query_token_only_accepted_on_index(self, manager):
        response = _client(manager).get(f"/api/all-sessions?token={manager.auth_token}")

        assert response.status_code == 401

    def test_static_needs_no_token(self, manager):
        """通知圖示等靜態檔不保證帶 cookie"""
        assert _client(manager).get("/static/css/styles.css").status_code == 200

    @pytest.mark.parametrize("value", [None, "wrong"])
    def test_websocket_without_token_rejected(self, manager, value):
        name = f"mcp_feedback_token_{manager.port}"
        cookie = {} if value is None else {"cookie": f"{name}={value}"}
        ws_url = f"ws://127.0.0.1:{manager.port}/ws"

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with _client(manager).websocket_connect(ws_url, headers=cookie):
                pass

        assert exc_info.value.code == 4001
        assert manager.get_current_session().websocket is None


class TestForwardedPort:
    def test_forwarded_port_works_end_to_end(self, manager):
        """ssh -L 9799:localhost:<port>：瀏覽器看到的 Host 與 Origin 都是 localhost:9799"""
        client = _client(manager, host="localhost", port=9799)
        origin = {"Origin": "http://localhost:9799"}

        assert client.get(f"/?token={manager.auth_token}").status_code == 200
        assert client.cookies.get("mcp_feedback_token_9799") == manager.auth_token

        response = client.post(
            "/api/add-user-message", json={"content": "via ssh"}, headers=origin
        )
        assert response.status_code == 200
        assert manager.get_current_session().user_messages[-1]["content"] == "via ssh"

        with client.websocket_connect("ws://localhost:9799/ws", headers=origin) as ws:
            assert ws.receive_json()["type"] == "connection_established"


class TestServerUrl:
    @pytest.mark.parametrize(
        ("bound", "expected_host"),
        [
            ("127.0.0.1", "127.0.0.1"),
            ("0.0.0.0", "127.0.0.1"),  # noqa: S104
            ("::", "[::1]"),
            ("::1", "[::1]"),
        ],
    )
    def test_server_url(self, web_ui_manager, bound, expected_host):
        """萬用位址改開 loopback：0.0.0.0 在 Windows 連不上，:: 會組出無效網址"""
        web_ui_manager.host = bound

        assert web_ui_manager.get_server_url() == (
            f"http://{expected_host}:{web_ui_manager.port}/"
            f"?token={web_ui_manager.auth_token}"
        )

    def test_token_is_random_per_server(self, web_ui_manager, monkeypatch):
        """每次啟動一個新 token；寫死或可預測就等於沒有"""
        from mcp_feedback_enhanced.web.main import WebUIManager

        monkeypatch.setenv("MCP_TEST_MODE", "true")
        monkeypatch.setenv("MCP_WEB_HOST", "127.0.0.1")
        monkeypatch.setenv("MCP_WEB_PORT", "0")

        assert WebUIManager().auth_token != web_ui_manager.auth_token
        assert len(web_ui_manager.auth_token) >= 43  # token_urlsafe(32)

    def test_port_zero_on_ipv6_wildcard(self, monkeypatch):
        """#271：MCP_WEB_PORT=0 時用 IPv4 socket 綁 :: 選埠，啟動時丟 socket.gaierror"""
        from mcp_feedback_enhanced.web.main import WebUIManager

        try:
            with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
                probe.bind(("::", 0))
        except OSError:
            pytest.skip("這台機器不能綁 IPv6 位址")
        monkeypatch.setenv("MCP_TEST_MODE", "true")
        monkeypatch.setenv("MCP_WEB_HOST", "::")
        monkeypatch.setenv("MCP_WEB_PORT", "0")

        assert WebUIManager().port > 0


class TestHardening:
    """#270：關掉 API 文件頁、不給其他網頁嵌入"""

    @pytest.mark.parametrize(
        "path", ["/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"]
    )
    def test_api_docs_disabled(self, manager, path):
        """要帶 cookie 才看得出差別：沒 cookie 本來就是 401"""
        response = _client(manager).get(path, headers=_cookie(manager))

        assert response.status_code == 404

    def test_pages_cannot_be_framed(self, manager):
        """同主機其他埠的網頁算同站，iframe 會帶 cookie 載入完整 UI"""
        response = _client(manager).get("/", headers=_cookie(manager))

        assert response.status_code == 200
        assert response.headers["content-security-policy"] == "frame-ancestors 'none'"
