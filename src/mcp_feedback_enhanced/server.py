#!/usr/bin/env python3
"""
MCP Feedback Enhanced 伺服器主要模組

此模組提供 MCP (Model Context Protocol) 的增強回饋收集功能，
支援智能環境檢測，自動使用 Web UI 介面。

主要功能：
- MCP 工具實現
- 介面選擇（Web UI）
- 環境檢測 (SSH Remote, WSL, Local)
- 國際化支援
- 圖片處理與上傳
- 專案目錄管理

主要 MCP 工具：
- interactive_feedback: 收集用戶互動回饋
- get_system_info: 獲取系統環境資訊

作者: Fábio Ferreira (原作者)
增強: Minidoracat (Web UI, 圖片支援, 環境檢測)
重構: 模塊化設計
"""

import asyncio
import base64
import contextlib
import io
import json
import os
import sys
import time
import traceback
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated, Any

from fastmcp import Context, FastMCP
from mcp.types import ImageContent, TextContent
from pydantic import Field

# 導入統一的調試功能
from .debug import server_debug_log as debug_log

# 導入多語系支援
# 導入錯誤處理框架
from .utils.error_handler import ErrorHandler, ErrorType

# 導入資源管理器
from .utils.resource_manager import create_temp_file
from .web import launch_web_feedback_ui as web_launch
from .web.main import FeedbackUIBusyError
from .web.models import FeedbackWaitExpiredError
from .web.utils.browser import is_wsl_environment


# ===== 編碼初始化 =====
def init_encoding():
    """初始化編碼設置，確保正確處理中文字符"""
    try:
        # Windows 特殊處理
        if sys.platform == "win32":
            import msvcrt  # noqa: PLC0415  # 只有 Windows 有這個模組

            # 設置為二進制模式
            msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
            msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)

            # 重新包裝為 UTF-8 文本流，並禁用緩衝
            # 修復 union-attr 錯誤 - 安全獲取 buffer 或 detach
            stdin_buffer = getattr(sys.stdin, "buffer", None)
            if stdin_buffer is None and hasattr(sys.stdin, "detach"):
                stdin_buffer = sys.stdin.detach()

            stdout_buffer = getattr(sys.stdout, "buffer", None)
            if stdout_buffer is None and hasattr(sys.stdout, "detach"):
                stdout_buffer = sys.stdout.detach()

            sys.stdin = io.TextIOWrapper(
                stdin_buffer, encoding="utf-8", errors="replace", newline=None
            )
            sys.stdout = io.TextIOWrapper(
                stdout_buffer,
                encoding="utf-8",
                errors="replace",
                newline="",
                write_through=True,  # 關鍵：禁用寫入緩衝
            )
        else:
            # 非 Windows 系統的標準設置
            if hasattr(sys.stdout, "reconfigure"):
                sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            if hasattr(sys.stdin, "reconfigure"):
                sys.stdin.reconfigure(encoding="utf-8", errors="replace")

        # 設置 stderr 編碼（用於調試訊息）
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")

        return True
    except Exception:
        # 如果編碼設置失敗，嘗試基本設置
        try:
            if hasattr(sys.stdout, "reconfigure"):
                sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            if hasattr(sys.stdin, "reconfigure"):
                sys.stdin.reconfigure(encoding="utf-8", errors="replace")
            if hasattr(sys.stderr, "reconfigure"):
                sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except:
            pass
        return False


# 初始化編碼（在導入時就執行）
_encoding_initialized = init_encoding()

# ===== 常數定義 =====
SERVER_NAME = "互動式回饋收集 MCP"
SSH_ENV_VARS = ["SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY"]
REMOTE_ENV_VARS = ["REMOTE_CONTAINERS", "CODESPACES"]

# interactive_feedback 的 timeout 邊界（秒）
# 某些客戶端會傳入不合理的小值（見 #212：Cursor 傳過 timeout=1），
# 導致互動介面還沒來得及使用就超時。這裡在伺服器端鉗制，確保人類有實際可用的時間。
DEFAULT_FEEDBACK_TIMEOUT = 600
MIN_FEEDBACK_TIMEOUT = 60
DEFAULT_MAX_FEEDBACK_TIMEOUT = 86400


def _env_int(name: str, default: int, minimum: int = 0) -> int:
    """讀取整數環境變數；未設定、無法解析或小於 minimum 時使用預設值"""
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= minimum else default


# 單次等待的上限（秒），可用 MCP_MAX_FEEDBACK_TIMEOUT 調低。
# Cursor 對單次工具呼叫有 3600 秒的硬上限（"Maximum total timeout exceeded"），
# 使用 Cursor 的人可設為 3300，讓每次等待在上限之前自行結束。
MAX_FEEDBACK_TIMEOUT = _env_int(
    "MCP_MAX_FEEDBACK_TIMEOUT", DEFAULT_MAX_FEEDBACK_TIMEOUT, MIN_FEEDBACK_TIMEOUT
)

# 等待回饋期間定時送出 MCP 進度通知，避免客戶端的 idle timeout（Cursor 約 120 秒）。
# MCP_HEARTBEAT_INTERVAL 單位為秒，設為 0 關閉。
HEARTBEAT_INTERVAL_SECONDS = _env_int("MCP_HEARTBEAT_INTERVAL", 30)
# 心跳最多送到這個時間為止。客戶端放棄呼叫後（例如 Cursor 的 3600 秒上限），
# 若伺服器還對已作廢的 progressToken 送通知，Cursor 會把整個 MCP 連線標成 error。
HEARTBEAT_MAX_SECONDS = 3300

# 等待視窗到期時，不叫 AI 結束，而是請它再次呼叫以續期（預設關閉，見 #125）。
# 搭配 MCP_MAX_FEEDBACK_TIMEOUT 使用：單次呼叫會短於客戶端上限，由 AI 接力等待。
RENEW_ON_EXPIRY = os.getenv("MCP_FEEDBACK_RENEW_ON_EXPIRY", "").lower() in (
    "true",
    "1",
    "yes",
    "on",
)


# 初始化 MCP 服務器
from . import __version__


mcp: Any = FastMCP(SERVER_NAME)


# ===== 工具函數 =====
def is_remote_environment() -> bool:
    """
    檢測是否在遠端環境中運行

    Returns:
        bool: True 表示遠端環境，False 表示本地環境
    """
    # WSL 不應被視為遠端環境，因為它可以訪問 Windows 瀏覽器
    if is_wsl_environment():
        debug_log("WSL 環境不被視為遠端環境")
        return False

    # 檢查 SSH 連線指標
    for env_var in SSH_ENV_VARS:
        if os.getenv(env_var):
            debug_log(f"偵測到 SSH 環境變數: {env_var}")
            return True

    # 檢查遠端開發環境
    for env_var in REMOTE_ENV_VARS:
        if os.getenv(env_var):
            debug_log(f"偵測到遠端開發環境: {env_var}")
            return True

    # 檢查 Docker 容器
    if os.path.exists("/.dockerenv"):
        debug_log("偵測到 Docker 容器環境")
        return True

    # Windows 遠端桌面檢查
    if sys.platform == "win32":
        session_name = os.getenv("SESSIONNAME", "")
        if session_name and "RDP" in session_name:
            debug_log(f"偵測到 Windows 遠端桌面: {session_name}")
            return True

    # Linux 無顯示環境檢查（但排除 WSL）
    if (
        sys.platform.startswith("linux")
        and not os.getenv("DISPLAY")
        and not is_wsl_environment()
    ):
        debug_log("偵測到 Linux 無顯示環境")
        return True

    return False


def save_feedback_to_file(feedback_data: dict, file_path: str | None = None) -> str:
    """
    將回饋資料儲存到 JSON 文件

    Args:
        feedback_data: 回饋資料字典
        file_path: 儲存路徑，若為 None 則自動產生臨時文件

    Returns:
        str: 儲存的文件路徑
    """
    if file_path is None:
        # 使用資源管理器創建臨時文件
        file_path = create_temp_file(suffix=".json", prefix="feedback_")

    # 確保目錄存在
    directory = os.path.dirname(file_path)
    if directory and not os.path.exists(directory):
        os.makedirs(directory, exist_ok=True)

    # 複製數據以避免修改原始數據
    json_data = feedback_data.copy()

    # 處理圖片數據：將 bytes 轉換為 base64 字符串以便 JSON 序列化
    if "images" in json_data and isinstance(json_data["images"], list):
        processed_images = []
        for img in json_data["images"]:
            if isinstance(img, dict) and "data" in img:
                processed_img = img.copy()
                # 如果 data 是 bytes，轉換為 base64 字符串
                if isinstance(img["data"], bytes):
                    processed_img["data"] = base64.b64encode(img["data"]).decode(
                        "utf-8"
                    )
                    processed_img["data_type"] = "base64"
                processed_images.append(processed_img)
            else:
                processed_images.append(img)
        json_data["images"] = processed_images

    # 儲存資料
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(json_data, f, ensure_ascii=False, indent=2)

    debug_log(f"回饋資料已儲存至: {file_path}")
    return file_path


def create_feedback_text(feedback_data: dict) -> str:
    """
    建立格式化的回饋文字

    Args:
        feedback_data: 回饋資料字典

    Returns:
        str: 格式化後的回饋文字
    """
    text_parts = []

    # 基本回饋內容
    if feedback_data.get("interactive_feedback"):
        text_parts.append(
            f"=== 使用者回饋 ===\n{feedback_data['interactive_feedback']}"
        )

    # 圖片附件概要
    if feedback_data.get("images"):
        images = feedback_data["images"]
        text_parts.append(f"=== 圖片附件概要 ===\n使用者提供了 {len(images)} 張圖片：")

        for i, img in enumerate(images, 1):
            size = img.get("size", 0)
            name = img.get("name", "unknown")

            # 智能單位顯示
            if size < 1024:
                size_str = f"{size} B"
            elif size < 1024 * 1024:
                size_kb = size / 1024
                size_str = f"{size_kb:.1f} KB"
            else:
                size_mb = size / (1024 * 1024)
                size_str = f"{size_mb:.1f} MB"

            img_info = f"  {i}. {name} ({size_str})"

            # 為提高兼容性，添加 base64 預覽信息
            if img.get("data"):
                try:
                    if isinstance(img["data"], bytes):
                        img_base64 = base64.b64encode(img["data"]).decode("utf-8")
                    elif isinstance(img["data"], str):
                        img_base64 = img["data"]
                    else:
                        img_base64 = None

                    if img_base64:
                        # 只顯示前50個字符的預覽
                        preview = (
                            img_base64[:50] + "..."
                            if len(img_base64) > 50
                            else img_base64
                        )
                        img_info += f"\n     Base64 預覽: {preview}"
                        img_info += f"\n     完整 Base64 長度: {len(img_base64)} 字元"

                        # 如果 AI 助手不支援 MCP 圖片，可以提供完整 base64
                        debug_log(f"圖片 {i} Base64 已準備，長度: {len(img_base64)}")

                        # 檢查是否啟用 Base64 詳細模式（從 UI 設定中獲取）
                        include_full_base64 = feedback_data.get("settings", {}).get(
                            "enable_base64_detail", False
                        )

                        if include_full_base64:
                            # 根據檔案名推斷 MIME 類型
                            file_name = img.get("name", "image.png")
                            if file_name.lower().endswith((".jpg", ".jpeg")):
                                mime_type = "image/jpeg"
                            elif file_name.lower().endswith(".gif"):
                                mime_type = "image/gif"
                            elif file_name.lower().endswith(".webp"):
                                mime_type = "image/webp"
                            else:
                                mime_type = "image/png"

                            img_info += f"\n     完整 Base64: data:{mime_type};base64,{img_base64}"

                except Exception as e:
                    debug_log(f"圖片 {i} Base64 處理失敗: {e}")

            text_parts.append(img_info)

        # 添加兼容性說明
        text_parts.append(
            "\n💡 注意：如果 AI 助手無法顯示圖片，圖片資料已包含在上述 Base64 資訊中。"
        )

    return "\n\n".join(text_parts) if text_parts else "使用者未提供任何回饋內容。"


def process_images(images_data: list[dict]) -> list[ImageContent]:
    """
    處理圖片資料，轉換為標準 MCP ImageContent 物件

    Args:
        images_data: 圖片資料列表

    Returns:
        list[ImageContent]: 標準 MCP ImageContent 物件列表
    """
    mime_types = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
        ".webp": "image/webp",
    }
    image_contents = []

    for i, img in enumerate(images_data, 1):
        try:
            if not img.get("data"):
                debug_log(f"圖片 {i} 沒有資料，跳過")
                continue

            # 統一解碼為 bytes，同時驗證來自 Web UI 的資料
            if isinstance(img["data"], bytes):
                image_bytes = img["data"]
            elif isinstance(img["data"], str):
                image_bytes = base64.b64decode(img["data"], validate=True)
            else:
                debug_log(f"圖片 {i} 數據類型不支援: {type(img['data'])}")
                continue

            if not image_bytes:
                debug_log(f"圖片 {i} 數據為空，跳過")
                continue

            # 依副檔名推斷 MIME 類型，預設 PNG
            file_name = img.get("name", "image.png")
            suffix = Path(file_name).suffix.lower()
            mime_type = mime_types.get(suffix, "image/png")

            # 重新編碼，確保輸出為乾淨的 base64 字串
            image_contents.append(
                ImageContent(
                    type="image",
                    data=base64.b64encode(image_bytes).decode("ascii"),
                    mime_type=mime_type,
                )
            )

            debug_log(
                f"圖片 {i} ({file_name}) 處理成功，"
                f"MIME: {mime_type}，大小: {len(image_bytes)} bytes"
            )

        except Exception as e:
            # 使用統一錯誤處理（不影響 JSON RPC）
            error_id = ErrorHandler.log_error_with_context(
                e,
                context={"operation": "圖片處理", "image_index": i},
                error_type=ErrorType.FILE_IO,
            )
            debug_log(f"圖片 {i} 處理失敗 [錯誤ID: {error_id}]: {e}")

    debug_log(f"共處理 {len(image_contents)} 張圖片")
    return image_contents


def resolve_feedback_timeout(requested: object) -> int:
    """把呼叫端傳入的 timeout 鉗制到可用範圍

    不使用 pydantic 的 ge/le 驗證，因為那會讓整個 tool call 直接失敗；
    對 human-in-the-loop 工具來說，讓流程以安全值繼續比中斷更有用（見 #212）。

    參數型別刻意放寬為 object：這個值來自外部 MCP 客戶端，
    不同客戶端與 FastMCP 版本的轉換行為未必一致，因此在此一併容錯。

    Args:
        requested: 呼叫端傳入的秒數（容忍非數值型別）

    Returns:
        int: 鉗制後的秒數
    """
    try:
        value: int = int(requested)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        # MCP_MAX_FEEDBACK_TIMEOUT 可能調得比預設值還低，預設值同樣不得超過上限
        fallback = min(DEFAULT_FEEDBACK_TIMEOUT, MAX_FEEDBACK_TIMEOUT)
        debug_log(f"timeout 值無法解析（{requested!r}），改用預設 {fallback} 秒")
        return fallback

    if value < MIN_FEEDBACK_TIMEOUT:
        debug_log(
            f"timeout={value} 秒過短，使用者來不及回饋，"
            f"已提升至 {MIN_FEEDBACK_TIMEOUT} 秒（見 issue #212）"
        )
        return MIN_FEEDBACK_TIMEOUT

    if value > MAX_FEEDBACK_TIMEOUT:
        debug_log(f"timeout={value} 秒過長，已限制為 {MAX_FEEDBACK_TIMEOUT} 秒")
        return MAX_FEEDBACK_TIMEOUT

    return value


def no_response_text(reason: str) -> str:
    """使用者沒有回應時回給 AI 的文字（#125）

    舊版走 ErrorHandler，回傳「操作超時／增加超時時間設置」這類一般錯誤，
    客戶端會當成可重試的失敗再次呼叫本工具；使用者不在時就成了無限循環。
    這裡改為明確的結束指令，讓對話能收尾。
    """
    return (
        f"使用者未回應（{reason}）。\n"
        "請視為使用者已離開：直接結束本次任務並輸出最終總結，"
        "不要再次呼叫 interactive_feedback 等待回饋。\n"
        f"(No user response: {reason}. Treat the user as away — "
        "finish the task now and do NOT call interactive_feedback again.)"
    )


def wait_renew_text(waited: int, session_id: str) -> str:
    """單次等待視窗到期、使用者尚未回應時回給 AI 的文字（MCP_FEEDBACK_RENEW_ON_EXPIRY）

    與 no_response_text 不同：這只是為了不超過客戶端單次工具呼叫的上限而分段等待，
    使用者仍可能在處理，因此要求 AI 立刻再次呼叫以續期。
    """
    return (
        f"本輪等待已到期（{waited} 秒），使用者尚未回應；這只是單次工具呼叫的等待上限，"
        "不代表使用者已離開。\n"
        "請立即再次呼叫 interactive_feedback，沿用原本的 project_directory 和 summary，"
        f'帶上 renewal_id="{session_id}" 繼續等待，'
        "不要結束任務，也不要輸出最終總結。\n"
        f"(Wait window expired after {waited}s with no user response. This is only the "
        "per-call wait limit, NOT a sign the user left. Call interactive_feedback again "
        "immediately with the same project_directory and summary and "
        f'renewal_id="{session_id}". Do NOT end the task.)'
    )


@contextlib.asynccontextmanager
async def progress_heartbeat(
    ctx: Context | None, total_seconds: float
) -> AsyncIterator[None]:
    """等待回饋期間定時送出 MCP 進度通知

    有些客戶端（Cursor）對沒有進度的工具呼叫有 idle timeout，收到進度通知才會重置。
    心跳只在本次呼叫的有效期內送出：以 time.monotonic() 算出截止時間
    （min(timeout, HEARTBEAT_MAX_SECONDS)），下一次心跳會超過截止時間就不送；
    間隔大於整個視窗時一次都不送。呼叫結束、被取消或送出失敗時立即停止，
    避免對已作廢的 progressToken 送通知（Cursor 會因此把整個 MCP 連線標成 error）。
    沒有 progressToken 的客戶端，report_progress 不會送出任何東西。
    """
    interval = HEARTBEAT_INTERVAL_SECONDS
    if ctx is None or interval <= 0:
        yield
        return

    window = min(total_seconds, HEARTBEAT_MAX_SECONDS)
    deadline = time.monotonic() + window
    total_ticks = int(window // interval)

    async def _beat() -> None:
        tick = 0
        try:
            # 以截止時間為準，而不是只數次數：送出本身的延遲也會被算進去
            while time.monotonic() + interval <= deadline:
                await asyncio.sleep(interval)
                if time.monotonic() > deadline:
                    break
                tick += 1
                await ctx.report_progress(progress=tick, total=max(total_ticks, tick))
                debug_log(f"心跳進度通知已送出 ({tick}/{total_ticks})")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            debug_log(f"心跳送出失敗，停止心跳: {e}")

    task = asyncio.create_task(_beat())
    debug_log(f"心跳任務已啟動（間隔 {interval} 秒，最多 {total_ticks} 次）")
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        debug_log("心跳任務已停止")


def ui_busy_text(reason: str) -> str:
    """排隊等不到回饋介面時回給 AI 的文字（#142）

    這次的摘要沒有顯示給使用者，不能說使用者已離開；也不能叫 AI 重試：
    前一個請求最長能等 MAX_FEEDBACK_TIMEOUT 秒，重試只會一再排隊。
    """
    return (
        f"回饋介面忙碌（{reason}），這次的摘要沒有顯示給使用者。\n"
        "請直接結束本次任務並輸出最終總結，告訴使用者回饋介面當時在處理另一個對話；"
        "不要再次呼叫 interactive_feedback，等使用者在對話中回覆再繼續。\n"
        f"(Feedback UI busy: {reason}. This request was never shown to the user. "
        "Finish the task now, tell the user the feedback UI was busy with another "
        "conversation, and do NOT call interactive_feedback again; wait for the user "
        "to reply in chat.)"
    )


# ===== MCP 工具定義 =====
@mcp.tool()
async def interactive_feedback(
    project_directory: Annotated[str, Field(description="專案目錄路徑")] = ".",
    summary: Annotated[
        str, Field(description="AI 工作完成的摘要說明")
    ] = "我已完成了您請求的任務。",
    timeout: Annotated[
        int,
        Field(
            description=(
                "等待使用者回饋的逾時時間（秒）。"
                f"有效範圍 {MIN_FEEDBACK_TIMEOUT}–{MAX_FEEDBACK_TIMEOUT}；"
                "超出範圍會由伺服器端鉗制，因為使用者需要實際可用的回饋時間。"
            )
        ),
    ] = DEFAULT_FEEDBACK_TIMEOUT,
    ctx: Context | None = None,
    *,
    renewal_id: str = "",
) -> list[TextContent | ImageContent]:
    """Interactive feedback collection tool for LLM agents.

    USAGE RULES:
    1. During any process, task, or conversation, whether asking, replying, or completing phased tasks, you must call this tool to ask for feedback.
    2. Unless receiving termination instructions, or this tool returns a "no user response" or "feedback UI busy" result, all steps must repeatedly call this tool. If it returns "wait window expired" (本輪等待已到期), the user has NOT left: call this tool again immediately with the same project_directory and summary and the renewal_id from that result.
    3. Whenever user feedback is received, if the feedback content is not empty, you must call this tool again and adjust behavior based on the feedback content.
    4. You can stop calling this tool, and the process is considered complete, when the user explicitly indicates "end" or "no more interaction needed", or when this tool returns a "no user response" result (the wait timed out or the user closed the feedback UI) or a "feedback UI busy" result (another conversation held the feedback UI the whole time) — in that case finish the task and do NOT call this tool again.
    5. You should summarize what have done, and provide project directory through args to let user know what you have done to provide feedback for next step.

    Args:
        project_directory: Project directory path for context
        summary: Summary of AI work completed for user review
        renewal_id: Only for a wait window expiry. Copy the ID from the most recent expiry result; omit for a new request.
        timeout: Timeout in seconds for waiting user feedback.
            Clamped server-side to a usable range; see resolve_feedback_timeout.

    Returns:
        list: List containing TextContent and ImageContent objects representing user feedback
    """
    # 環境偵測
    is_remote = is_remote_environment()
    is_wsl = is_wsl_environment()

    debug_log(f"環境偵測結果 - 遠端: {is_remote}, WSL: {is_wsl}")
    debug_log("使用介面: Web UI")

    try:
        # 確保專案目錄存在
        if not os.path.exists(project_directory):
            project_directory = os.getcwd()
        project_directory = os.path.abspath(project_directory)

        # 使用 Web 模式
        debug_log("回饋模式: web")

        effective_timeout = resolve_feedback_timeout(timeout)
        started_at = time.monotonic()
        try:
            async with progress_heartbeat(ctx, effective_timeout):
                result = await launch_web_feedback_ui(
                    project_directory,
                    summary,
                    effective_timeout,
                    renewal_id if RENEW_ON_EXPIRY else None,
                )
        except FeedbackUIBusyError as e:
            # 必須排在 TimeoutError 前面：它是子類別，而這次使用者根本沒看到摘要
            debug_log(f"回饋介面忙碌: {e}")
            return [TextContent(type="text", text=ui_busy_text(str(e)))]
        except TimeoutError as e:
            # 等待逾時或使用者關閉了介面：不是錯誤，是「沒有回饋」的正常結果。
            # 只包住等待本身——之後的存檔／圖片處理若拋 TimeoutError（OSError
            # ETIMEDOUT 亦屬此類），是真的錯誤，不能把已取得的回饋說成沒回應。
            waited = int(time.monotonic() - started_at)
            debug_log(f"未取得使用者回饋（已等待 {waited} 秒）: {e}")
            # 啟用 MCP_FEEDBACK_RENEW_ON_EXPIRY 時，只有「自然到期」才請 AI 續期；
            # 使用者關閉介面（#162）、使用者設定的會話逾時等其他 TimeoutError
            # 不論落在視窗的哪個時間點，都仍是「使用者已離開」。
            if RENEW_ON_EXPIRY and isinstance(e, FeedbackWaitExpiredError):
                text = wait_renew_text(waited, e.session_id)
                return [TextContent(type="text", text=text)]
            return [TextContent(type="text", text=no_response_text(str(e)))]

        # 處理取消情況
        if not result:
            return [TextContent(type="text", text="使用者取消了回饋。")]

        # 儲存詳細結果
        save_feedback_to_file(result)

        # 建立回饋項目列表
        feedback_items = []

        # 添加文字回饋
        if result.get("interactive_feedback") or result.get("images"):
            feedback_text = create_feedback_text(result)
            feedback_items.append(TextContent(type="text", text=feedback_text))
            debug_log("文字回饋已添加")

        # 添加圖片回饋
        if result.get("images"):
            image_contents = process_images(result["images"])
            feedback_items.extend(image_contents)
            debug_log(f"已添加 {len(image_contents)} 張圖片")

        # 確保至少有一個回饋項目
        if not feedback_items:
            feedback_items.append(
                TextContent(type="text", text="使用者未提供任何回饋內容。")
            )

        debug_log(f"回饋收集完成，共 {len(feedback_items)} 個項目")
        return feedback_items

    except Exception as e:
        # 使用統一錯誤處理，但不影響 JSON RPC 響應
        error_id = ErrorHandler.log_error_with_context(
            e,
            context={"operation": "回饋收集", "project_dir": project_directory},
            error_type=ErrorType.SYSTEM,
        )

        # 生成用戶友好的錯誤信息
        user_error_msg = ErrorHandler.format_user_error(e, include_technical=False)
        debug_log(f"回饋收集錯誤 [錯誤ID: {error_id}]: {e!s}")

        return [TextContent(type="text", text=user_error_msg)]


async def launch_web_feedback_ui(
    project_dir: str, summary: str, timeout: int, renewal_id: str | None = None
) -> dict:
    """
    啟動 Web UI 收集回饋，支援自訂超時時間

    Args:
        project_dir: 專案目錄路徑
        summary: AI 工作摘要
        timeout: 超時時間（秒）
        renewal_id: None 表示未啟用續期，空字串表示啟用後的首次呼叫

    Returns:
        dict: 收集到的回饋資料
    """
    debug_log(f"啟動 Web UI 介面，超時時間: {timeout} 秒")

    return await web_launch(project_dir, summary, timeout, renewal_id=renewal_id)


@mcp.tool()
def get_system_info() -> str:
    """
    獲取系統環境資訊

    Returns:
        str: JSON 格式的系統資訊
    """
    is_remote = is_remote_environment()
    is_wsl = is_wsl_environment()

    system_info = {
        "平台": sys.platform,
        "Python 版本": sys.version.split()[0],
        "WSL 環境": is_wsl,
        "遠端環境": is_remote,
        "介面類型": "Web UI",
        "環境變數": {
            "SSH_CONNECTION": os.getenv("SSH_CONNECTION"),
            "SSH_CLIENT": os.getenv("SSH_CLIENT"),
            "DISPLAY": os.getenv("DISPLAY"),
            "VSCODE_INJECTION": os.getenv("VSCODE_INJECTION"),
            "SESSIONNAME": os.getenv("SESSIONNAME"),
            "WSL_DISTRO_NAME": os.getenv("WSL_DISTRO_NAME"),
            "WSL_INTEROP": os.getenv("WSL_INTEROP"),
            "WSLENV": os.getenv("WSLENV"),
        },
    }

    return json.dumps(system_info, ensure_ascii=False, indent=2)


# ===== 主程式入口 =====
def main():
    """主要入口點，用於套件執行
    收集用戶的互動回饋，支援文字和圖片
    此工具使用 Web UI 介面收集用戶回饋，支援智能環境檢測。

    用戶可以：
    1. 提供文字回饋
    2. 上傳圖片作為回饋
    3. 查看 AI 的工作摘要

    調試模式：
    - 設置環境變數 MCP_DEBUG=true 可啟用詳細調試輸出
    - 生產環境建議關閉調試模式以避免輸出干擾


    """
    # 檢查是否啟用調試模式
    debug_enabled = os.getenv("MCP_DEBUG", "").lower() in ("true", "1", "yes", "on")

    # 檢查是否啟用桌面模式
    desktop_mode = os.getenv("MCP_DESKTOP_MODE", "").lower() in (
        "true",
        "1",
        "yes",
        "on",
    )

    if debug_enabled:
        debug_log("🚀 啟動互動式回饋收集 MCP 服務器")
        debug_log(f"   服務器名稱: {SERVER_NAME}")
        debug_log(f"   版本: {__version__}")
        debug_log(f"   平台: {sys.platform}")
        debug_log(f"   編碼初始化: {'成功' if _encoding_initialized else '失敗'}")
        debug_log(f"   遠端環境: {is_remote_environment()}")
        debug_log(f"   WSL 環境: {is_wsl_environment()}")
        debug_log(f"   桌面模式: {'啟用' if desktop_mode else '禁用'}")
        debug_log("   介面類型: Web UI")
        debug_log("   等待來自 AI 助手的調用...")
        debug_log("準備啟動 MCP 伺服器...")
        debug_log("調用 mcp.run()...")

    try:
        # 使用正確的 FastMCP API
        mcp.run()
    except KeyboardInterrupt:
        if debug_enabled:
            debug_log("收到中斷信號，正常退出")
        sys.exit(0)
    except Exception as e:
        if debug_enabled:
            debug_log(f"MCP 服務器啟動失敗: {e}")
            debug_log(f"詳細錯誤: {traceback.format_exc()}")
        sys.exit(1)


if __name__ == "__main__":
    main()
