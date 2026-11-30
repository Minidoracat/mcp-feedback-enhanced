#!/usr/bin/env python3
"""
WebSocket Origin 驗證的回歸測試

對應四份私下回報的 advisory：
- GHSA-cmr5-gpm3-79vf (critical) — Unauthenticated WebSocket Command Execution via CSWSH
- GHSA-2wx7-r4rh-f663 (high)     — CSWSH to RCE via missing Origin validation
- GHSA-x999-258q-h9mh           — 綁 0.0.0.0 時只比埠，同埠外站可通過
- GHSA-r627-jm6x-pj5r           — DNS rebinding 後 Origin 等於 Host，Origin 檢查失效

瀏覽器開啟 WebSocket 不受 same-origin policy 限制，因此惡意網頁可以讓使用者的
瀏覽器連上 ws://127.0.0.1:<port>/ws。v2.6.1 已移除命令執行，切斷了 RCE 路徑，
但連線本身仍需擋下 —— 否則攻擊者仍可讀取會話內容、替使用者提交回饋、
或覆蓋合法前端的連線。

Origin 必須與瀏覽器連上的 host:port（Host header）同源。擋 DNS rebinding 的是
Host 檢查與 token（tests/unit/test_host_and_token.py），不是這裡。
這些測試守住 Origin 驗證。若有人移除檢查，測試必須失敗。
"""

import pytest

from mcp_feedback_enhanced.web.routes.main_routes import is_allowed_origin


PORT = 8765
HOST_HEADER = f"127.0.0.1:{PORT}"
LAN_HOST_HEADER = f"192.168.1.50:{PORT}"


class TestRejectsCrossOrigin:
    """跨站來源必須被拒絕"""

    @pytest.mark.parametrize(
        "origin",
        [
            "http://evil.example",  # GHSA-2wx7 PoC 使用的來源
            "https://evil-attacker.com",  # GHSA-2wx7 PoC 使用的來源
            "http://evil.example:8765",  # 埠相符但主機不符
            "https://attacker.com",
            "http://127.0.0.1.evil.com:8765",  # 前綴混淆
            "http://localhost.evil.com:8765",
        ],
    )
    def test_foreign_origin_rejected(self, origin):
        assert is_allowed_origin(origin, HOST_HEADER) is False, (
            f"{origin} 必須被拒絕，否則惡意網頁可劫持本機 WebSocket"
        )

    def test_different_port_rejected(self):
        """同主機但不同埠也應拒絕（可能是另一個本機服務的網頁）"""
        assert is_allowed_origin("http://127.0.0.1:9999", HOST_HEADER) is False

    def test_other_loopback_name_is_cross_origin(self):
        """localhost 與 127.0.0.1 在瀏覽器眼中是不同來源"""
        assert is_allowed_origin("http://localhost:8765", HOST_HEADER) is False

    @pytest.mark.parametrize("origin", ["ws://127.0.0.1:8765", "file://", "null"])
    def test_non_http_scheme_rejected(self, origin):
        assert is_allowed_origin(origin, HOST_HEADER) is False


class TestAllowsLegitimateOrigin:
    """正常使用情境必須放行"""

    @pytest.mark.parametrize(
        ("origin", "host_header"),
        [
            ("http://127.0.0.1:8765", HOST_HEADER),
            ("https://127.0.0.1:8765", HOST_HEADER),
            ("http://localhost:8765", "localhost:8765"),
            ("http://[::1]:8765", "[::1]:8765"),
            ("http://192.168.1.50:8765", LAN_HOST_HEADER),
            ("http://[fe80::1]:8765", "[fe80::1]:8765"),
            # SSH 轉送到不同的本機埠：v2.6.1～v2.8.6 比伺服器埠，這裡會被擋
            ("http://localhost:9799", "localhost:9799"),
        ],
    )
    def test_same_origin_allowed(self, origin, host_header):
        assert is_allowed_origin(origin, host_header) is True

    def test_missing_origin_allowed(self):
        """非瀏覽器客戶端（桌面應用、CLI）不會帶 Origin"""
        assert is_allowed_origin("", HOST_HEADER) is True

    @pytest.mark.parametrize(
        "origin",
        ["tauri://localhost", "https://tauri.localhost", "http://tauri.localhost"],
    )
    def test_desktop_webview_origin_allowed(self, origin):
        """Tauri WebView 依平台使用不同的自訂 scheme"""
        assert is_allowed_origin(origin, HOST_HEADER) is True


class TestHostHeaderComparison:
    """綁萬用位址時無法預知對外位址，所以一律拿 Origin 比對請求的 Host header

    GHSA-x999-258q-h9mh：舊版只比埠，任何同埠的外站都會通過。
    """

    def test_foreign_host_same_port_rejected(self):
        assert is_allowed_origin("http://evil.example:8765", LAN_HOST_HEADER) is False

    def test_host_header_port_mismatch_rejected(self):
        """Host header 主機相符但埠不同也要拒絕"""
        assert (
            is_allowed_origin("http://192.168.1.50:8765", "192.168.1.50:9999") is False
        )

    @pytest.mark.parametrize(
        "host_header", ["", "192.168.1.50:notaport", "192.168.1.50:8765/x"]
    )
    def test_missing_or_malformed_host_header_rejected(self, host_header):
        assert is_allowed_origin("http://192.168.1.50:8765", host_header) is False


class TestEndpointEnforcesCheck:
    """端點本身必須實際執行檢查，而非只有 helper 存在"""

    def test_endpoint_validates_before_accept(self):
        """Host、token、Origin 檢查都必須在 websocket.accept() 之前

        若順序顛倒，連線已被接受才拒絕，攻擊者仍可能取得一次訊息往返。
        """
        import inspect

        from mcp_feedback_enhanced.web.routes import main_routes

        source = inspect.getsource(main_routes.setup_routes)
        ws_section = source.split('@manager.app.websocket("/ws")')[1]
        accept_pos = ws_section.find("websocket.accept()")
        assert accept_pos != -1, "找不到 websocket.accept()"

        for check in ("is_allowed_host", "_token_matches", "is_allowed_origin"):
            check_pos = ws_section.find(check)
            assert check_pos != -1, f"WebSocket 端點必須呼叫 {check}"
            assert check_pos < accept_pos, f"{check} 必須在 accept() 之前"
