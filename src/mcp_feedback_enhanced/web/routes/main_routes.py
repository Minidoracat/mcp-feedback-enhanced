#!/usr/bin/env python3
"""
主要路由處理
============

設置 Web UI 的主要路由和處理邏輯。
"""

import ipaddress
import json
import secrets
import time
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from fastapi import Request, WebSocket, WebSocketDisconnect
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
)

from ... import __version__
from ...debug import web_debug_log as debug_log
from ...i18n import get_forced_language
from ..constants import get_message_code as get_msg_code


if TYPE_CHECKING:
    from ..main import WebUIManager


def load_user_layout_settings() -> str:
    """載入用戶的佈局模式設定"""
    try:
        # 使用統一的設定檔案路徑
        config_dir = Path.home() / ".config" / "mcp-feedback-enhanced"
        settings_file = config_dir / "ui_settings.json"

        if settings_file.exists():
            with open(settings_file, encoding="utf-8") as f:
                settings = json.load(f)
                layout_mode = settings.get("layoutMode", "combined-vertical")
                debug_log(f"從設定檔案載入佈局模式: {layout_mode}")
                # 修復 no-any-return 錯誤 - 確保返回 str 類型
                return str(layout_mode)
        else:
            debug_log("設定檔案不存在，使用預設佈局模式: combined-vertical")
            return "combined-vertical"
    except Exception as e:
        debug_log(f"載入佈局設定失敗: {e}，使用預設佈局模式: combined-vertical")
        return "combined-vertical"


# 本服務只給本機（或 SSH 轉送後）的瀏覽器用。每個 HTTP 請求與 /ws 依序過三道檢查：
# 1. Host（GHSA-r627-jm6x-pj5r）：DNS rebinding 把攻擊者的網域改指向 127.0.0.1 後，
#    瀏覽器把它當同源，但 Host 一定是攻擊者的網域名稱。
# 2. token：每次啟動產生一個，只放在開給瀏覽器的網址，換成 HttpOnly cookie 後才驗證。
# 3. Origin 與 Content-Type：只查會改狀態的請求與 /ws。瀏覽器開 WebSocket、送 simple
#    request 都不受 same-origin policy 限制（CSWSH、GHSA-x999-258q-h9mh）。
# 非瀏覽器客戶端不會送 Origin，這種情況放行。桌面殼在視窗頂層直接載入
# http://127.0.0.1:<port>，Origin 本來就等於 Host，不需要另外放行。
_AUTH_COOKIE_PREFIX = "mcp_feedback_token_"
_NO_STORE = {"Cache-Control": "no-store"}
# 不回顯 Host 值，只說怎麼改
_INVALID_HOST_MESSAGE = (
    "Invalid Host header. Open the Web UI by IP address or localhost,"
    " or list this host name in MCP_WEB_ALLOWED_HOSTS."
)


def _split_host(host_header: str) -> tuple[str, int | None]:
    """拆出 Host header 的主機名稱（小寫）與埠；不是 host[:port] 格式時丟 ValueError"""
    parts = urlsplit(f"//{host_header}")
    # netloc 必須是整個值：連空的 ?、# 或 / 都不收；也不收 userinfo
    if parts.netloc != host_header or parts.username is not None:
        raise ValueError(f"not a host[:port]: {host_header!r}")
    return (parts.hostname or "").lower(), parts.port


def is_allowed_host(
    host_header: str, bound_host: str, extra_hosts: frozenset[str]
) -> bool:
    """判斷請求的 Host header 是否可信（擋 DNS rebinding）

    放行 localhost、任何 IP 位址、綁定的主機，以及 MCP_WEB_ALLOWED_HOSTS 列的名稱。
    rebinding 的 Host 一定是攻擊者的網域名稱，IP 位址不可能是 rebinding。
    不比埠：SSH 轉送的本機埠可以和伺服器埠不同。
    """
    try:
        hostname, _ = _split_host(host_header)
    except ValueError:
        return False
    if not hostname:
        return False
    if hostname in ("localhost", bound_host.lower()) or hostname in extra_hosts:
        return True
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        return False
    return True


def token_cookie_name(host_header: str) -> str:
    """token cookie 的名稱；host_header 必須已通過 is_allowed_host

    cookie 不分埠，用瀏覽器看到的埠命名，同一主機上的多個伺服器與 SSH 轉送才不會互蓋。
    """
    _, port = _split_host(host_header)
    return f"{_AUTH_COOKIE_PREFIX}{port or ''}"


def _token_matches(candidate: str | None, token: str) -> bool:
    # 先編碼：compare_digest 遇到非 ASCII 的 str 會丟 TypeError
    return candidate is not None and secrets.compare_digest(
        candidate.encode(), token.encode()
    )


def is_allowed_origin(origin: str, host_header: str) -> bool:
    """判斷瀏覽器請求的 Origin 是否可信（/ws 與會改狀態的 HTTP 請求共用）

    Origin 必須與瀏覽器連上的 host:port（Host header）同源。
    host_header 必須已通過 is_allowed_host，否則 rebinding 後 Origin 一樣等於 Host。

    Args:
        origin: 請求的 Origin header（空字串代表未提供）
        host_header: 請求的 Host header

    Returns:
        bool: True 表示允許
    """
    # 非瀏覽器客戶端（CLI 工具等）不會帶 Origin
    if not origin:
        return True

    parts = urlsplit(origin)
    if parts.scheme not in ("http", "https"):
        return False
    try:
        origin_port = parts.port
        target = _split_host(host_header)
    except ValueError:
        return False
    hostname = (parts.hostname or "").lower()
    return bool(hostname) and (hostname, origin_port) == target


# 沒有有效 token 時的說明頁。只有 /?token= 正確才轉址，所以不會轉址迴圈
_AUTH_REQUIRED_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MCP Feedback Enhanced</title>
</head>
<body style="font-family: system-ui, sans-serif; max-width: 44rem; margin: 3rem auto;
 padding: 0 1rem; line-height: 1.6">
<h1>This address needs a token</h1>
<p>MCP Feedback Enhanced makes a new token each time it starts.</p>
<ol>
<li>Ask the AI to call <code>interactive_feedback</code> again.
 The browser opens the correct address.</li>
<li>Remote (SSH) work: copy the address with <code>?token=</code> from the MCP log,
 then change the host and port to the ones you forward.</li>
<li>Allow cookies for this site.</li>
</ol>
<hr>
<h2>這個網址需要 token</h2>
<p>MCP Feedback Enhanced 每次啟動都會產生新的 token。</p>
<ol>
<li>讓 AI 再呼叫一次 <code>interactive_feedback</code>，瀏覽器會自動開啟正確的網址。</li>
<li>遠端（SSH）開發：從 MCP log 複製含 <code>?token=</code> 的網址，
把主機與埠換成你轉送的位址。</li>
<li>瀏覽器要允許這個網站的 cookie。</li>
</ol>
<hr>
<h2>这个网址需要 token</h2>
<p>MCP Feedback Enhanced 每次启动都会生成新的 token。</p>
<ol>
<li>让 AI 再调用一次 <code>interactive_feedback</code>，浏览器会自动打开正确的网址。</li>
<li>远程（SSH）开发：从 MCP log 复制含 <code>?token=</code> 的网址，
把主机与端口换成你转发的地址。</li>
<li>浏览器要允许这个网站的 cookie。</li>
</ol>
</body>
</html>
"""


# 不會改狀態的方法；其餘方法打 /api/* 都要通過 guard_requests 的 Origin 與 Content-Type 檢查
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


# 使用統一的訊息代碼系統
# 從 ..constants 導入的 get_msg_code 函數會處理所有訊息代碼
# 舊的 key 會自動映射到新的常量


def setup_routes(manager: "WebUIManager"):
    """設置路由"""

    @manager.app.middleware("http")
    async def guard_requests(request: Request, call_next):
        """每個 HTTP 請求依序查 Host、token、Origin 與 Content-Type

        最後註冊，所以在最外層；之後新增的路由也自動受保護，不必各自檢查。
        跨站網頁不需 preflight 就能送出 text/plain 等 simple request；
        要求 application/json 會逼它先 preflight，而本服務不核准任何 CORS。
        """
        path = request.scope["path"]  # 與路由比對用的值相同，不經 Host 重組的 URL
        host_header = request.headers.get("host", "")
        if not is_allowed_host(host_header, manager.host, manager.allowed_hosts):
            debug_log(f"拒絕 Host 不受信任的 {request.method} {path}")
            return PlainTextResponse(_INVALID_HOST_MESSAGE, status_code=400)

        # 通知圖示等靜態檔不保證帶 cookie，也沒有會話資料
        if not path.startswith("/static/"):
            cookie_name = token_cookie_name(host_header)
            if request.method == "GET" and path == "/":
                query_token = request.query_params.get("token")
                if _token_matches(query_token, manager.auth_token):
                    # 換成 cookie 再轉回 /，token 不留在網址列與 Referer
                    response = RedirectResponse("/", status_code=303, headers=_NO_STORE)
                    response.set_cookie(
                        cookie_name, manager.auth_token, httponly=True, samesite="lax"
                    )
                    return response
            if not _token_matches(request.cookies.get(cookie_name), manager.auth_token):
                debug_log(f"拒絕沒有有效 token 的 {request.method} {path}")
                if path.startswith("/api/"):
                    return JSONResponse(
                        status_code=401,
                        content={"error": "Invalid or missing token"},
                        headers=_NO_STORE,
                    )
                return HTMLResponse(
                    _AUTH_REQUIRED_PAGE, status_code=401, headers=_NO_STORE
                )

        if request.method not in _SAFE_METHODS and path.startswith("/api/"):
            origin = request.headers.get("origin", "")
            if not is_allowed_origin(origin, host_header):
                debug_log(f"拒絕來源不受信任的 {request.method} {path}")
                return JSONResponse(
                    status_code=403, content={"error": "Origin not allowed"}
                )
            content_type = request.headers.get("content-type", "")
            if content_type.split(";")[0].strip().lower() != "application/json":
                return JSONResponse(
                    status_code=415,
                    content={"error": "Content-Type must be application/json"},
                )
        response = await call_next(request)
        # 同主機其他埠的網頁與本服務同站，iframe 會帶著 cookie 載入；一律不給嵌入（#270）
        response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
        return response

    @manager.app.get("/", response_class=HTMLResponse)
    async def index(request: Request):
        """統一回饋頁面 - 重構後的主頁面"""
        # 獲取當前活躍會話
        current_session = manager.get_current_session()

        if not current_session:
            # 沒有活躍會話時顯示等待頁面
            return manager.templates.TemplateResponse(
                request,
                "index.html",
                context={
                    "title": "MCP Feedback Enhanced",
                    "has_session": False,
                    "version": __version__,
                    "forced_language": get_forced_language(),
                },
            )

        # 有活躍會話時顯示回饋頁面
        # 載入用戶的佈局模式設定
        layout_mode = load_user_layout_settings()

        return manager.templates.TemplateResponse(
            request,
            "feedback.html",
            context={
                "session_id": current_session.session_id,
                "project_directory": current_session.project_directory,
                "summary": current_session.summary,
                "title": "Interactive Feedback - 回饋收集",
                "version": __version__,
                "has_session": True,
                "layout_mode": layout_mode,
                "forced_language": get_forced_language(),
            },
        )

    @manager.app.get("/api/translations")
    async def get_translations():
        """獲取翻譯數據 - 從 Web 專用翻譯檔案載入"""
        translations = {}

        # 獲取 Web 翻譯檔案目錄
        web_locales_dir = Path(__file__).parent.parent / "locales"
        supported_languages = ["zh-TW", "zh-CN", "en"]

        for lang_code in supported_languages:
            lang_dir = web_locales_dir / lang_code
            translation_file = lang_dir / "translation.json"

            try:
                if translation_file.exists():
                    with open(translation_file, encoding="utf-8") as f:
                        lang_data = json.load(f)
                        translations[lang_code] = lang_data
                        debug_log(f"成功載入 Web 翻譯: {lang_code}")
                else:
                    debug_log(f"Web 翻譯檔案不存在: {translation_file}")
                    translations[lang_code] = {}
            except Exception as e:
                debug_log(f"載入 Web 翻譯檔案失敗 {lang_code}: {e}")
                translations[lang_code] = {}

        debug_log(f"Web 翻譯 API 返回 {len(translations)} 種語言的數據")
        return JSONResponse(content=translations)

    @manager.app.get("/api/session-status")
    async def get_session_status(request: Request):
        """獲取當前會話狀態"""
        current_session = manager.get_current_session()

        # 從請求頭獲取客戶端語言
        lang = (
            request.headers.get("Accept-Language", "zh-TW").split(",")[0].split("-")[0]
        )
        if lang == "zh":
            lang = "zh-TW"

        if not current_session:
            return JSONResponse(
                content={
                    "has_session": False,
                    "status": "no_session",
                    "messageCode": get_msg_code("no_active_session"),
                }
            )

        return JSONResponse(
            content={
                "has_session": True,
                "status": "active",
                "session_info": {
                    "project_directory": current_session.project_directory,
                    "summary": current_session.summary,
                    "feedback_completed": current_session.feedback_completed.is_set(),
                },
            }
        )

    @manager.app.get("/api/current-session")
    async def get_current_session(request: Request):
        """獲取當前會話詳細信息"""
        current_session = manager.get_current_session()

        # 從查詢參數獲取語言，如果沒有則從會話獲取，最後使用默認值

        if not current_session:
            return JSONResponse(
                status_code=404,
                content={
                    "error": "No active session",
                    "messageCode": get_msg_code("no_active_session"),
                },
            )

        return JSONResponse(
            content={
                "session_id": current_session.session_id,
                "project_directory": current_session.project_directory,
                "summary": current_session.summary,
                "feedback_completed": current_session.feedback_completed.is_set(),
                "images_count": len(current_session.images),
            }
        )

    @manager.app.get("/api/all-sessions")
    async def get_all_sessions(request: Request):
        """獲取所有會話的實時狀態"""

        try:
            sessions_data = []

            # 獲取所有會話的實時狀態
            for session_id, session in manager.sessions.items():
                session_info = {
                    "session_id": session.session_id,
                    "project_directory": session.project_directory,
                    "summary": session.summary,
                    "status": session.status.value,
                    "status_message": session.status_message,
                    "created_at": int(session.created_at * 1000),  # 轉換為毫秒
                    "last_activity": int(session.last_activity * 1000),
                    "feedback_completed": session.feedback_completed.is_set(),
                    "has_websocket": session.websocket is not None,
                    "is_current": session == manager.current_session,
                    "user_messages": session.user_messages,  # 包含用戶消息記錄
                }
                sessions_data.append(session_info)

            # 按創建時間排序（最新的在前）
            sessions_data.sort(key=lambda x: x["created_at"], reverse=True)

            debug_log(f"返回 {len(sessions_data)} 個會話的實時狀態")
            return JSONResponse(content={"sessions": sessions_data})

        except Exception as e:
            debug_log(f"獲取所有會話狀態失敗: {e}")
            return JSONResponse(
                status_code=500,
                content={
                    "error": f"Failed to get sessions: {e!s}",
                    "messageCode": get_msg_code("get_sessions_failed"),
                },
            )

    @manager.app.post("/api/add-user-message")
    async def add_user_message(request: Request):
        """添加用戶消息到前端指定的會話，沒指定時用當前會話"""

        try:
            data = await request.json()
            # 前一個會話送出後，排隊的下一個會話馬上變成當前會話；這則訊息若晚到，
            # 要記回前端當時顯示的那個會話（#142）
            current_session = (
                manager.get_session(data.get("session_id"))
                or manager.get_current_session()
            )

            if not current_session:
                return JSONResponse(
                    status_code=404,
                    content={
                        "error": "No active session",
                        "messageCode": get_msg_code("no_active_session"),
                    },
                )

            # 添加用戶消息到會話
            current_session.add_user_message(data)

            debug_log(f"用戶消息已添加到會話 {current_session.session_id}")
            return JSONResponse(
                content={
                    "status": "success",
                    "messageCode": get_msg_code("user_message_recorded"),
                }
            )

        except Exception as e:
            debug_log(f"添加用戶消息失敗: {e}")
            return JSONResponse(
                status_code=500,
                content={
                    "error": f"Failed to add user message: {e!s}",
                    "messageCode": get_msg_code("add_user_message_failed"),
                },
            )

    @manager.app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket, lang: str = "zh-TW"):
        """WebSocket 端點 - 重構後移除 session_id 依賴"""
        # accept() 之前依序驗證 Host、token、Origin，避免 DNS rebinding 與
        # 惡意網頁從使用者瀏覽器劫持此連線（CSWSH）
        host_header = websocket.headers.get("host", "")
        if not is_allowed_host(host_header, manager.host, manager.allowed_hosts):
            debug_log("拒絕 Host 不受信任的 WebSocket 連線")
            await websocket.close(code=4000, reason="Host not allowed")
            return
        if not _token_matches(
            websocket.cookies.get(token_cookie_name(host_header)), manager.auth_token
        ):
            debug_log("拒絕沒有有效 token 的 WebSocket 連線")
            await websocket.close(code=4001, reason="Invalid or missing token")
            return
        origin = websocket.headers.get("origin", "")
        if not is_allowed_origin(origin, host_header):
            debug_log(f"拒絕來源不受信任的 WebSocket 連線: {origin!r}")
            await websocket.close(code=4003, reason="Origin not allowed")
            return

        # 獲取當前活躍會話
        session = manager.get_current_session()
        if not session:
            await websocket.close(code=4004, reason="No active session")
            return

        await websocket.accept()

        # 語言由前端處理，不需要在後端設置
        debug_log(f"WebSocket 連接建立，語言由前端處理: {lang}")

        # 檢查會話是否已有 WebSocket 連接
        if session.websocket and session.websocket != websocket:
            debug_log("會話已有 WebSocket 連接，替換為新連接")

        session.websocket = websocket
        session.on_client_connected()
        debug_log(f"WebSocket 連接建立: 當前活躍會話 {session.session_id}")

        # 發送連接成功消息
        try:
            await websocket.send_json(
                {
                    "type": "connection_established",
                    "messageCode": get_msg_code("websocket_connected"),
                }
            )

            # 檢查是否有待發送的會話更新
            if getattr(manager, "_pending_session_update", False):
                debug_log("檢測到待發送的會話更新，準備發送通知")
                await websocket.send_json(manager.session_update(session))
                manager._pending_session_update = False
                debug_log("✅ 已發送會話更新通知到前端")
            else:
                # 發送當前會話狀態
                await websocket.send_json(
                    {"type": "status_update", "status_info": session.get_status_info()}
                )
                debug_log("已發送當前會話狀態到前端")

        except Exception as e:
            debug_log(f"發送連接確認失敗: {e}")

        try:
            while True:
                data = await websocket.receive_text()
                message = json.loads(data)

                # 重新獲取當前會話，以防會話已切換
                current_session = manager.get_current_session()
                if current_session and current_session.websocket == websocket:
                    await handle_websocket_message(manager, current_session, message)
                else:
                    debug_log("會話已切換或 WebSocket 連接不匹配，忽略消息")
                    break

        except WebSocketDisconnect:
            debug_log("WebSocket 連接正常斷開")
        except ConnectionResetError:
            debug_log("WebSocket 連接被重置")
        except Exception as e:
            debug_log(f"WebSocket 錯誤: {e}")
        finally:
            # 安全清理 WebSocket 連接；若這是會話目前登記的連線，
            # 啟動斷線寬限，逾期未重連即視為使用者關閉介面（#162）
            current_session = manager.get_current_session()
            if current_session and current_session.websocket == websocket:
                current_session.websocket = None
                current_session.on_client_disconnected()
                debug_log("已清理會話中的 WebSocket 連接")

    @manager.app.post("/api/save-settings")
    async def save_settings(request: Request):
        """保存設定到檔案"""

        try:
            data = await request.json()

            # 使用統一的設定檔案路徑
            config_dir = Path.home() / ".config" / "mcp-feedback-enhanced"
            config_dir.mkdir(parents=True, exist_ok=True)
            settings_file = config_dir / "ui_settings.json"

            # 保存設定到檔案
            with open(settings_file, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            debug_log(f"設定已保存到: {settings_file}")

            return JSONResponse(
                content={
                    "status": "success",
                    "messageCode": get_msg_code("settings_saved"),
                }
            )

        except Exception as e:
            debug_log(f"保存設定失敗: {e}")
            return JSONResponse(
                status_code=500,
                content={
                    "status": "error",
                    "message": f"Save failed: {e!s}",
                    "messageCode": get_msg_code("save_failed"),
                },
            )

    @manager.app.get("/api/load-settings")
    async def load_settings(request: Request):
        """從檔案載入設定"""

        try:
            # 使用統一的設定檔案路徑
            config_dir = Path.home() / ".config" / "mcp-feedback-enhanced"
            settings_file = config_dir / "ui_settings.json"

            if settings_file.exists():
                with open(settings_file, encoding="utf-8") as f:
                    settings = json.load(f)

                debug_log(f"設定已從檔案載入: {settings_file}")
                return JSONResponse(content=settings)
            debug_log("設定檔案不存在，返回空設定")
            return JSONResponse(content={})

        except Exception as e:
            debug_log(f"載入設定失敗: {e}")
            return JSONResponse(
                status_code=500,
                content={
                    "status": "error",
                    "message": f"Load failed: {e!s}",
                    "messageCode": get_msg_code("load_failed"),
                },
            )

    @manager.app.post("/api/clear-settings")
    async def clear_settings(request: Request):
        """清除設定檔案"""

        try:
            # 使用統一的設定檔案路徑
            config_dir = Path.home() / ".config" / "mcp-feedback-enhanced"
            settings_file = config_dir / "ui_settings.json"

            if settings_file.exists():
                settings_file.unlink()
                debug_log(f"設定檔案已刪除: {settings_file}")
            else:
                debug_log("設定檔案不存在，無需刪除")

            return JSONResponse(
                content={
                    "status": "success",
                    "messageCode": get_msg_code("settings_cleared"),
                }
            )

        except Exception as e:
            debug_log(f"清除設定失敗: {e}")
            return JSONResponse(
                status_code=500,
                content={
                    "status": "error",
                    "message": f"Clear failed: {e!s}",
                    "messageCode": get_msg_code("clear_failed"),
                },
            )

    @manager.app.get("/api/load-session-history")
    async def load_session_history(request: Request):
        """從檔案載入會話歷史"""

        try:
            # 使用統一的設定檔案路徑
            config_dir = Path.home() / ".config" / "mcp-feedback-enhanced"
            history_file = config_dir / "session_history.json"

            if history_file.exists():
                with open(history_file, encoding="utf-8") as f:
                    history_data = json.load(f)

                debug_log(f"會話歷史已從檔案載入: {history_file}")

                # 確保資料格式相容性
                if isinstance(history_data, dict):
                    # 新格式：包含版本資訊和其他元資料
                    sessions = history_data.get("sessions", [])
                    last_cleanup = history_data.get("lastCleanup", 0)
                else:
                    # 舊格式：直接是會話陣列（向後相容）
                    sessions = history_data if isinstance(history_data, list) else []
                    last_cleanup = 0

                # 回傳會話歷史資料
                return JSONResponse(
                    content={"sessions": sessions, "lastCleanup": last_cleanup}
                )

            debug_log("會話歷史檔案不存在，返回空歷史")
            return JSONResponse(content={"sessions": [], "lastCleanup": 0})

        except Exception as e:
            debug_log(f"載入會話歷史失敗: {e}")
            return JSONResponse(
                status_code=500,
                content={
                    "status": "error",
                    "message": f"Load failed: {e!s}",
                    "messageCode": get_msg_code("load_failed"),
                },
            )

    @manager.app.post("/api/save-session-history")
    async def save_session_history(request: Request):
        """保存會話歷史到檔案"""

        try:
            data = await request.json()

            # 使用統一的設定檔案路徑
            config_dir = Path.home() / ".config" / "mcp-feedback-enhanced"
            config_dir.mkdir(parents=True, exist_ok=True)
            history_file = config_dir / "session_history.json"

            # 建立新格式的資料結構
            history_data = {
                "version": "1.0",
                "sessions": data.get("sessions", []),
                "lastCleanup": data.get("lastCleanup", 0),
                "savedAt": int(time.time() * 1000),  # 當前時間戳
            }

            # 保存會話歷史到檔案
            with open(history_file, "w", encoding="utf-8") as f:
                json.dump(history_data, f, ensure_ascii=False, indent=2)

            debug_log(f"會話歷史已保存到: {history_file}")
            session_count = len(history_data["sessions"])
            debug_log(f"保存了 {session_count} 個會話記錄")

            return JSONResponse(
                content={
                    "status": "success",
                    "messageCode": get_msg_code("session_history_saved"),
                    "params": {"count": session_count},
                }
            )

        except Exception as e:
            debug_log(f"保存會話歷史失敗: {e}")
            return JSONResponse(
                status_code=500,
                content={
                    "status": "error",
                    "message": f"Save failed: {e!s}",
                    "messageCode": get_msg_code("save_failed"),
                },
            )

    @manager.app.get("/api/log-level")
    async def get_log_level(request: Request):
        """獲取日誌等級設定"""

        try:
            # 使用統一的設定檔案路徑
            config_dir = Path.home() / ".config" / "mcp-feedback-enhanced"
            settings_file = config_dir / "ui_settings.json"

            if settings_file.exists():
                with open(settings_file, encoding="utf-8") as f:
                    settings_data = json.load(f)
                    log_level = settings_data.get("logLevel", "INFO")
                    debug_log(f"從設定檔案載入日誌等級: {log_level}")
                    return JSONResponse(content={"logLevel": log_level})
            else:
                # 預設日誌等級
                default_log_level = "INFO"
                debug_log(f"使用預設日誌等級: {default_log_level}")
                return JSONResponse(content={"logLevel": default_log_level})

        except Exception as e:
            debug_log(f"獲取日誌等級失敗: {e}")
            return JSONResponse(
                status_code=500,
                content={
                    "error": f"Failed to get log level: {e!s}",
                    "messageCode": get_msg_code("get_log_level_failed"),
                },
            )

    @manager.app.post("/api/log-level")
    async def set_log_level(request: Request):
        """設定日誌等級"""

        try:
            data = await request.json()
            log_level = data.get("logLevel")

            if not log_level or log_level not in ["DEBUG", "INFO", "WARN", "ERROR"]:
                return JSONResponse(
                    status_code=400,
                    content={
                        "error": "Invalid log level",
                        "messageCode": get_msg_code("invalid_log_level"),
                    },
                )

            # 使用統一的設定檔案路徑
            config_dir = Path.home() / ".config" / "mcp-feedback-enhanced"
            config_dir.mkdir(parents=True, exist_ok=True)
            settings_file = config_dir / "ui_settings.json"

            # 載入現有設定或創建新設定
            settings_data = {}
            if settings_file.exists():
                with open(settings_file, encoding="utf-8") as f:
                    settings_data = json.load(f)

            # 更新日誌等級
            settings_data["logLevel"] = log_level

            # 保存設定到檔案
            with open(settings_file, "w", encoding="utf-8") as f:
                json.dump(settings_data, f, ensure_ascii=False, indent=2)

            debug_log(f"日誌等級已設定為: {log_level}")

            return JSONResponse(
                content={
                    "status": "success",
                    "logLevel": log_level,
                    "messageCode": get_msg_code("log_level_updated"),
                }
            )

        except Exception as e:
            debug_log(f"設定日誌等級失敗: {e}")
            return JSONResponse(
                status_code=500,
                content={
                    "status": "error",
                    "message": f"Set failed: {e!s}",
                    "messageCode": get_msg_code("set_failed"),
                },
            )


async def handle_websocket_message(manager: "WebUIManager", session, data: dict):
    """處理 WebSocket 消息"""
    message_type = data.get("type")

    if message_type == "submit_feedback":
        # 換輪通知與提交可能交錯，不得把舊表單送給排隊中的另一個對話。
        if data.get("session_id", session.session_id) != session.session_id:
            # 重連時可能錯過換輪通知，讓舊表單同步並離開「處理中」。
            if session.websocket:
                await session.websocket.send_json(manager.session_update(session))
            return
        if (
            session.renew_on_expiry
            and session.feedback_completed.is_set()
            and session.feedback_result is None
        ):
            # 到期後、下一輪開始前送出的內容仍是草稿，不能回覆「已送出」。
            if session.websocket:
                await session.websocket.send_json(
                    {
                        "type": "notification",
                        "code": session.get_message_code("TIMEOUT_CLEANUP"),
                        "severity": "warning",
                        "session_id": session.session_id,
                    }
                )
            return
        feedback = data.get("feedback", "")
        images = data.get("images", [])
        settings = data.get("settings", {})
        await session.submit_feedback(feedback, images, settings)

    elif message_type == "get_status":
        # 獲取會話狀態
        if session.websocket:
            try:
                await session.websocket.send_json(
                    {"type": "status_update", "status_info": session.get_status_info()}
                )
            except Exception as e:
                debug_log(f"發送狀態更新失敗: {e}")

    elif message_type == "heartbeat":
        # WebSocket 心跳處理（簡化版）
        # 更新心跳時間
        session.last_heartbeat = time.time()
        session.last_activity = time.time()

        # 發送心跳回應
        if session.websocket:
            try:
                await session.websocket.send_json(
                    {
                        "type": "heartbeat_response",
                        "timestamp": data.get("timestamp", 0),
                    }
                )
            except Exception as e:
                debug_log(f"發送心跳回應失敗: {e}")

    elif message_type == "user_timeout":
        # 用戶設置的超時已到。先寫明原因：wait_for_feedback 會把它原樣回給 AI
        debug_log(f"收到用戶超時通知: {session.session_id}")
        session.status_message = "使用者設定的會話逾時"
        # 清理會話資源
        await session._cleanup_resources_on_timeout()
        # 重構：不再自動停止服務器，保持服務器運行以支援持久性

    elif message_type == "pong":
        # 處理來自前端的 pong 回應（用於連接檢測）
        debug_log(f"收到 pong 回應，時間戳: {data.get('timestamp', 'N/A')}")
        # 可以在這裡記錄延遲或更新連接狀態

    elif message_type == "update_timeout_settings":
        # 處理超時設定更新
        settings = data.get("settings", {})
        debug_log(f"收到超時設定更新: {settings}")
        if settings.get("enabled"):
            session.update_timeout_settings(
                enabled=True, timeout_seconds=settings.get("seconds", 3600)
            )
        else:
            session.update_timeout_settings(enabled=False)

    else:
        debug_log(f"未知的消息類型: {message_type}")
