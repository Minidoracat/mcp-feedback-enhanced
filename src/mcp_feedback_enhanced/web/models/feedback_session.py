#!/usr/bin/env python3
"""
Web 回饋會話模型
===============

管理 Web 回饋會話的資料和邏輯。
"""

import asyncio
import base64
import os
import threading
import time
from collections.abc import Callable
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

import psutil
from fastapi import WebSocket

from ...debug import web_debug_log as debug_log
from ...utils.error_handler import ErrorHandler, ErrorType
from ...utils.resource_manager import get_resource_manager
from ..constants import get_message_code


class SessionStatus(Enum):
    """會話狀態枚舉 - 單向流轉設計"""

    WAITING = "waiting"  # 等待中
    ACTIVE = "active"  # 活躍狀態
    FEEDBACK_SUBMITTED = "feedback_submitted"  # 已提交反饋
    COMPLETED = "completed"  # 已完成
    ERROR = "error"  # 錯誤（終態）
    TIMEOUT = "timeout"  # 超時（終態）
    EXPIRED = "expired"  # 已過期（終態）


class CleanupReason(Enum):
    """清理原因枚舉"""

    TIMEOUT = "timeout"  # 超時清理
    EXPIRED = "expired"  # 過期清理
    MEMORY_PRESSURE = "memory_pressure"  # 內存壓力清理
    MANUAL = "manual"  # 手動清理
    ERROR = "error"  # 錯誤清理
    SHUTDOWN = "shutdown"  # 系統關閉清理


# 常數定義
MAX_IMAGE_SIZE = 1 * 1024 * 1024  # 用戶端沒送 image_size_limit 時的圖片大小上限
# 單張圖片的伺服器上限，用戶端的 image_size_limit 只能比它小。uvicorn 預設的
# WebSocket 單則訊息上限是 16MB，扣掉 base64 膨脹（4/3）約可裝 12MB 的圖片，
# 所以前端選「無限制」時送得到的圖片都不受影響
MAX_IMAGE_SIZE_HARD_LIMIT = 12 * 1024 * 1024
SUPPORTED_IMAGE_TYPES = {
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/gif",
    "image/bmp",
    "image/webp",
}
TEMP_DIR = Path.home() / ".cache" / "interactive-feedback-mcp-web"

# 最後一條登記的前端連線斷開後，等多久才把會話視為「使用者已關閉介面」（#162）。
# 後端只登記最新的一條 WebSocket：舊分頁的連線要等它下一次應用層心跳
# （websocket-manager.js，60 秒）才會被判定失效並重連，寬限必須大於「一次心跳
# 週期 + 首次重連」，否則「開兩個分頁、關掉後開的那個」會把還在的使用者判成離開。
# 75 秒只保證正常網路下的這條路徑；首次重連就失敗而走完整個退避序列
# （1+2+4+8+16 秒 + jitter，再 31-36 秒）會超過寬限，那種情況視同斷線收尾。
CLIENT_DISCONNECT_GRACE_SECONDS = 75


class FeedbackWaitExpiredError(TimeoutError):
    """等滿本輪等待視窗仍沒有回饋（自然到期）

    與其他 TimeoutError 區分：使用者關閉介面（#162）、使用者設定的會話逾時，
    wait_for_feedback() 也會丟 TimeoutError，但那些不是「還在等」，
    MCP_FEEDBACK_RENEW_ON_EXPIRY 只能對自然到期請 AI 續期。
    """

    def __init__(self, message: str, *, session_id: str):
        super().__init__(message)
        self.session_id = session_id


# 訊息代碼現在從統一的常量文件導入
# 使用 get_message_code 函數來獲取訊息代碼


class WebFeedbackSession:
    """Web 回饋會話管理"""

    def __init__(
        self,
        session_id: str,
        project_directory: str,
        summary: str,
        auto_cleanup_delay: int = 3600,
        max_idle_time: int = 1800,
    ):
        self.session_id = session_id
        self.renew_on_expiry = False
        self.renewed_from = ""
        self.project_directory = project_directory
        self.summary = summary
        self.websocket: WebSocket | None = None
        self.feedback_result: str | None = None
        self.images: list[dict] = []
        self.settings: dict[str, Any] = {}  # 圖片設定
        self.feedback_completed = threading.Event()
        self.user_messages: list[dict] = []  # 用戶消息記錄
        self._cleanup_done = False  # 防止重複清理
        # 移除語言設定，改由前端處理

        # 新增：會話狀態管理
        self.status = SessionStatus.WAITING
        self.status_message = "等待使用者回饋"
        # 統一使用 time.time() 以避免時間基準不一致
        self.created_at = time.time()
        self.last_activity = self.created_at
        self.last_heartbeat = None  # 記錄最後一次心跳時間

        # 新增：自動清理配置
        self.auto_cleanup_delay = auto_cleanup_delay  # 自動清理延遲時間（秒）
        self.max_idle_time = max_idle_time  # 最大空閒時間（秒）
        self.cleanup_timer: threading.Timer | None = None
        self.cleanup_callbacks: list[Callable[..., None]] = []  # 清理回調函數列表

        # 新增：清理統計
        self.cleanup_stats: dict[str, Any] = {
            "cleanup_count": 0,
            "last_cleanup_time": None,
            "cleanup_reason": None,
            "cleanup_duration": 0.0,
            "memory_freed": 0,
            "resources_cleaned": 0,
        }

        # 新增：用戶設定的會話超時
        self.user_timeout_enabled = False
        self.user_timeout_seconds = 3600  # 預設 1 小時
        self.user_timeout_timer: threading.Timer | None = None

        # 前端斷線後的寬限計時器；期間若重新連上就取消（#162）
        self.disconnect_timer: threading.Timer | None = None
        # 序列化「回饋提交」與「放棄等待」兩種結果的決定：submit_feedback 的寫入、
        # 計時器回呼的放棄、wait_for_feedback 的讀取都在此 lock 內，避免回呼
        # 在提交寫到一半時插入，讓等待端拿到文字有了、圖片還沒的半套回饋。
        self._outcome_lock = threading.Lock()

        # 確保臨時目錄存在
        TEMP_DIR.mkdir(parents=True, exist_ok=True)

        # 獲取資源管理器實例
        self.resource_manager = get_resource_manager()

        # 啟動自動清理定時器
        self._schedule_auto_cleanup()

        debug_log(
            f"會話 {self.session_id} 初始化完成，自動清理延遲: {auto_cleanup_delay}秒，最大空閒: {max_idle_time}秒"
        )

    def get_message_code(self, key: str) -> str:
        """
        獲取訊息代碼

        Args:
            key: 訊息 key

        Returns:
            訊息代碼（用於前端 i18n）
        """
        return get_message_code(key)

    def next_step(self, message: str | None = None) -> bool:
        """進入下一個狀態 - 單向流轉，不可倒退"""
        old_status = self.status

        # 定義狀態流轉路徑
        next_status_map = {
            SessionStatus.WAITING: SessionStatus.ACTIVE,
            SessionStatus.ACTIVE: SessionStatus.FEEDBACK_SUBMITTED,
            SessionStatus.FEEDBACK_SUBMITTED: SessionStatus.COMPLETED,
            SessionStatus.COMPLETED: None,  # 終態
            SessionStatus.ERROR: None,  # 終態
            SessionStatus.TIMEOUT: None,  # 終態
            SessionStatus.EXPIRED: None,  # 終態
        }

        next_status = next_status_map.get(self.status)

        if next_status is None:
            debug_log(
                f"⚠️ 會話 {self.session_id} 已處於終態 {self.status.value}，無法進入下一步"
            )
            return False

        # 執行狀態轉換
        self.status = next_status
        if message:
            self.status_message = message
        else:
            # 默認消息
            default_messages = {
                SessionStatus.ACTIVE: "會話已啟動",
                SessionStatus.FEEDBACK_SUBMITTED: "使用者已提交回饋",
                SessionStatus.COMPLETED: "會話已完成",
            }
            self.status_message = default_messages.get(next_status, "狀態已更新")

        self.last_activity = time.time()

        # 如果會話變為已提交狀態，重置清理定時器
        if next_status == SessionStatus.FEEDBACK_SUBMITTED:
            self._schedule_auto_cleanup()

        debug_log(
            f"✅ 會話 {self.session_id} 狀態流轉: {old_status.value} → {next_status.value} - {self.status_message}"
        )
        return True

    def can_proceed(self) -> bool:
        """檢查是否可以進入下一步"""
        return self.status in [SessionStatus.WAITING, SessionStatus.FEEDBACK_SUBMITTED]

    def is_terminal(self) -> bool:
        """檢查是否處於終態"""
        return self.status in [
            SessionStatus.COMPLETED,
            SessionStatus.ERROR,
            SessionStatus.TIMEOUT,
            SessionStatus.EXPIRED,
        ]

    def get_status_info(self) -> dict[str, Any]:
        """獲取會話狀態信息"""
        return {
            "status": self.status.value,
            "message": self.status_message,
            "feedback_completed": self.feedback_completed.is_set(),
            "has_websocket": self.websocket is not None,
            "created_at": self.created_at,
            "last_activity": self.last_activity,
            "project_directory": self.project_directory,
            "summary": self.summary,
            "session_id": self.session_id,
        }

    def is_active(self) -> bool:
        """檢查會話是否活躍"""
        return self.status in [
            SessionStatus.WAITING,
            SessionStatus.ACTIVE,
            SessionStatus.FEEDBACK_SUBMITTED,
        ]

    def is_expired(self) -> bool:
        """檢查會話是否已過期"""
        # 統一使用 time.time()
        current_time = time.time()

        # 檢查是否超過最大空閒時間
        idle_time = current_time - self.last_activity
        if idle_time > self.max_idle_time:
            debug_log(
                f"會話 {self.session_id} 空閒時間過長: {idle_time:.1f}秒 > {self.max_idle_time}秒"
            )
            return True

        # 檢查是否處於已過期狀態
        if self.status == SessionStatus.EXPIRED:
            return True

        # 檢查是否處於錯誤或超時狀態且超過一定時間
        if self.status in [SessionStatus.ERROR, SessionStatus.TIMEOUT]:
            error_time = current_time - self.last_activity
            if error_time > 300:  # 錯誤狀態超過5分鐘視為過期
                debug_log(
                    f"會話 {self.session_id} 錯誤狀態時間過長: {error_time:.1f}秒"
                )
                return True

        return False

    def get_age(self) -> float:
        """獲取會話年齡（秒）"""
        current_time = time.time()
        return current_time - self.created_at

    def get_idle_time(self) -> float:
        """獲取會話空閒時間（秒）"""
        current_time = time.time()
        return current_time - self.last_activity

    def _schedule_auto_cleanup(self):
        """安排自動清理定時器"""
        if self.cleanup_timer:
            self.cleanup_timer.cancel()

        def auto_cleanup():
            """自動清理回調"""
            try:
                if not self._cleanup_done and self.is_expired():
                    debug_log(f"會話 {self.session_id} 觸發自動清理（過期）")
                    # 使用異步方式執行清理
                    try:
                        loop = asyncio.get_event_loop()
                        loop.create_task(
                            self._cleanup_resources_enhanced(CleanupReason.EXPIRED)
                        )
                    except RuntimeError:
                        # 如果沒有事件循環，使用同步清理
                        self._cleanup_sync_enhanced(CleanupReason.EXPIRED)
                else:
                    # 如果還沒過期，重新安排定時器
                    self._schedule_auto_cleanup()
            except Exception as e:
                error_id = ErrorHandler.log_error_with_context(
                    e,
                    context={"session_id": self.session_id, "operation": "自動清理"},
                    error_type=ErrorType.SYSTEM,
                )
                debug_log(f"自動清理失敗 [錯誤ID: {error_id}]: {e}")

        self.cleanup_timer = threading.Timer(self.auto_cleanup_delay, auto_cleanup)
        self.cleanup_timer.daemon = True
        self.cleanup_timer.start()
        debug_log(
            f"會話 {self.session_id} 自動清理定時器已設置，{self.auto_cleanup_delay}秒後觸發"
        )

    def extend_cleanup_timer(self, additional_time: int | None = None):
        """延長清理定時器"""
        if additional_time is None:
            additional_time = self.auto_cleanup_delay

        if self.cleanup_timer:
            self.cleanup_timer.cancel()

        self.cleanup_timer = threading.Timer(additional_time, lambda: None)
        self.cleanup_timer.daemon = True
        self.cleanup_timer.start()

        debug_log(f"會話 {self.session_id} 清理定時器已延長 {additional_time} 秒")

    def add_cleanup_callback(self, callback: Callable[..., None]):
        """添加清理回調函數"""
        if callback not in self.cleanup_callbacks:
            self.cleanup_callbacks.append(callback)
            debug_log(f"會話 {self.session_id} 添加清理回調函數")

    def remove_cleanup_callback(self, callback: Callable[..., None]):
        """移除清理回調函數"""
        if callback in self.cleanup_callbacks:
            self.cleanup_callbacks.remove(callback)
            debug_log(f"會話 {self.session_id} 移除清理回調函數")

    def get_cleanup_stats(self) -> dict[str, Any]:
        """獲取清理統計信息"""
        stats = self.cleanup_stats.copy()
        stats.update(
            {
                "session_id": self.session_id,
                "age": self.get_age(),
                "idle_time": self.get_idle_time(),
                "is_expired": self.is_expired(),
                "is_active": self.is_active(),
                "status": self.status.value,
                "has_websocket": self.websocket is not None,
                "images_count": len(self.images),
            }
        )
        return stats

    def update_timeout_settings(self, enabled: bool, timeout_seconds: int = 3600):
        """
        更新用戶設定的會話超時

        Args:
            enabled: 是否啟用超時
            timeout_seconds: 超時秒數
        """
        debug_log(f"更新會話超時設定: enabled={enabled}, seconds={timeout_seconds}")

        # 先停止現有的計時器
        if self.user_timeout_timer:
            self.user_timeout_timer.cancel()
            self.user_timeout_timer = None

        self.user_timeout_enabled = enabled
        self.user_timeout_seconds = timeout_seconds

        # 如果啟用且會話還在等待中，啟動計時器
        if enabled and self.status == SessionStatus.WAITING:

            def timeout_handler():
                with self._outcome_lock:
                    if self.feedback_completed.is_set():
                        return
                    debug_log(f"用戶設定的超時已到: {self.session_id}")
                    self.status = SessionStatus.TIMEOUT
                    self.status_message = "使用者設定的會話逾時"
                    # 設置完成事件，讓 wait_for_feedback 結束等待
                    self.feedback_completed.set()

            self.user_timeout_timer = threading.Timer(timeout_seconds, timeout_handler)
            self.user_timeout_timer.start()
            debug_log(f"已啟動用戶超時計時器: {timeout_seconds}秒")

    def _cancel_disconnect_timer(self) -> None:
        with self._outcome_lock:
            if self.disconnect_timer:
                self.disconnect_timer.cancel()
                self.disconnect_timer = None

    def on_client_connected(self) -> None:
        """前端建立連線：取消斷線寬限計時器"""
        if self.disconnect_timer:
            self._cancel_disconnect_timer()
            debug_log(f"會話 {self.session_id} 前端已重新連線，取消斷線寬限")

    def on_client_disconnected(self) -> None:
        """前端斷線：啟動寬限計時器，到期仍無連線則視為使用者關閉了介面

        舊版在使用者關掉分頁／視窗後，會一直等到 timeout（預設 600 秒）
        才回應 AI，期間整個對話卡住（#162）。
        """
        if self.feedback_completed.is_set():
            return

        def give_up():
            # Timer.cancel() 攔不住已開始執行的回呼：在 lock 內以身分比對確認
            # 這個計時器仍是現役的；被重連或清理取消過的就直接作廢。
            with self._outcome_lock:
                if (
                    self.disconnect_timer is not timer
                    or self.feedback_completed.is_set()
                ):
                    return
                self.disconnect_timer = None
                debug_log(
                    f"會話 {self.session_id} 前端斷線超過 {CLIENT_DISCONNECT_GRACE_SECONDS} 秒，視為使用者關閉介面"
                )
                self.status = SessionStatus.TIMEOUT
                self.status_message = "使用者已關閉回饋介面"
                self.feedback_completed.set()

        timer = threading.Timer(CLIENT_DISCONNECT_GRACE_SECONDS, give_up)
        timer.daemon = True
        with self._outcome_lock:
            if self.disconnect_timer:
                self.disconnect_timer.cancel()
            self.disconnect_timer = timer
            timer.start()
        debug_log(
            f"會話 {self.session_id} 前端斷線，{CLIENT_DISCONNECT_GRACE_SECONDS} 秒內未重連將結束等待"
        )

    async def wait_for_feedback(self, timeout: int = 600) -> dict[str, Any]:
        """
        等待用戶回饋，包含圖片，支援超時自動清理

        Args:
            timeout: 超時時間（秒）

        Returns:
            dict: 回饋結果
        """
        try:
            # 比呼叫端的超時稍早結束，避免與 MCP 層的超時競爭。
            # 短超時只讓 1 秒，長超時讓 5 秒；下限為 1 秒 ——
            # 舊版對 timeout<=30 用 max(timeout-1, 5)，在 timeout=1 時反而「延長」到 5 秒，
            # 與提前結束的本意相反（見 #212）。
            margin = 5 if timeout > 30 else 1
            actual_timeout = max(timeout - margin, 1)
            debug_log(
                f"會話 {self.session_id} 開始等待回饋，超時時間: {actual_timeout} 秒（原始: {timeout} 秒）"
            )

            loop = asyncio.get_event_loop()

            def wait_in_thread():
                return self.feedback_completed.wait(actual_timeout)

            completed = await loop.run_in_executor(None, wait_in_thread)

            if completed:
                # 未收到回饋就被叫醒：使用者設定的超時、或使用者關閉了介面。
                # 在 lock 內讀：提交是原子寫入，讀到 feedback_result 就是完整回饋；
                # 回呼即使在提交後才把狀態寫成 TIMEOUT，也以回饋為準。
                with self._outcome_lock:
                    gave_up = (
                        self.status == SessionStatus.TIMEOUT
                        and self.feedback_result is None
                    )
                if gave_up:
                    debug_log(
                        f"會話 {self.session_id} 未取得回饋即結束: {self.status_message}"
                    )
                    await self._cleanup_resources_on_timeout()
                    raise TimeoutError(self.status_message)

                debug_log(f"會話 {self.session_id} 收到用戶回饋")
                return {
                    "interactive_feedback": self.feedback_result or "",
                    "images": self.images,
                    "settings": self.settings,
                }
            # 超時了，立即清理資源
            debug_log(
                f"會話 {self.session_id} 在 {actual_timeout} 秒後超時，開始清理資源..."
            )
            await self._cleanup_resources_enhanced(
                CleanupReason.TIMEOUT, preserve_websocket=self.renew_on_expiry
            )
            raise FeedbackWaitExpiredError(
                f"等待使用者回饋逾時（{actual_timeout}秒）", session_id=self.session_id
            )

        except Exception as e:
            # 任何異常都要確保清理資源
            debug_log(f"會話 {self.session_id} 發生異常: {e}")
            await self._cleanup_resources_on_timeout()
            raise

    async def submit_feedback(
        self,
        feedback: str,
        images: list[dict[str, Any]],
        settings: dict[str, Any] | None = None,
    ):
        """
        提交回饋和圖片

        Args:
            feedback: 文字回饋
            images: 圖片列表
            settings: 圖片設定（可選）
        """
        # 整段寫入在 outcome lock 內原子完成：等待端要嘛看到完整回饋，
        # 要嘛什麼都沒看到，不會拿到文字有了、圖片還沒處理完的半套。
        with self._outcome_lock:
            # 已收過回饋（重新整理後再送、快捷鍵重送）：等待端只會讀第一次，
            # 再寫只會讓伺服器端的回饋與 AI 拿到的不一致，所以整筆忽略。
            # TIMEOUT 不在此列：寬限回呼寫成 TIMEOUT 後才送達的回饋仍以回饋為準（#162）
            already_submitted = (
                self.feedback_result is not None
                or self.status == SessionStatus.COMPLETED
            )
            if not already_submitted:
                # 先設置設定，再處理圖片（因為處理圖片時需要用到設定）
                self.settings = settings or {}
                self.images = self._process_images(images)
                self.feedback_result = feedback

                # 等待中 →（進行中）→ 已提交反饋：沒有程式把會話推到 ACTIVE，
                # 所以從 WAITING 提交時先走一步 ACTIVE，照單向流轉進入 FEEDBACK_SUBMITTED
                if self.status == SessionStatus.WAITING:
                    self.next_step()
                self.next_step("已送出回饋，等待下次 MCP 呼叫")

                self.feedback_completed.set()

        if already_submitted:
            debug_log(f"會話 {self.session_id} 已收過回饋，忽略重複提交")
            if self.websocket:
                try:
                    await self.websocket.send_json(
                        {
                            "type": "notification",
                            "code": self.get_message_code(
                                "SESSION_FEEDBACK_ALREADY_SUBMITTED"
                            ),
                            "severity": "warning",
                            "status": self.status.value,
                        }
                    )
                except Exception as e:
                    debug_log(f"發送重複提交通知失敗: {e}")
            return

        # 發送反饋已收到的消息給前端
        if self.websocket:
            try:
                await self.websocket.send_json(
                    {
                        "type": "notification",
                        "code": self.get_message_code("FEEDBACK_SUBMITTED"),
                        "severity": "success",
                        "status": self.status.value,
                    }
                )

                # 檢查是否為桌面模式，如果是則立即關閉桌面應用程式
                if os.environ.get("MCP_DESKTOP_MODE", "").lower() == "true":
                    debug_log("桌面模式：反饋提交後立即關閉桌面應用程式")

                    # 立即關閉桌面應用程式，無延遲
                    try:
                        # 延遲匯入：web/main.py 匯入本模組，頂層匯入會循環
                        from ..main import get_web_ui_manager  # noqa: PLC0415

                        manager = get_web_ui_manager()
                        manager.close_desktop_app()
                        debug_log("桌面應用程式立即關閉成功")
                    except Exception as close_error:
                        debug_log(f"立即關閉桌面應用程式失敗: {close_error}")

            except Exception as e:
                debug_log(f"發送反饋確認失敗: {e}")

        # 重構：不再自動關閉 WebSocket，保持連接以支援頁面持久性

    def add_user_message(self, message_data: dict[str, Any]) -> None:
        """添加用戶消息記錄"""
        # 創建用戶消息記錄
        user_message = {
            "timestamp": int(time.time() * 1000),  # 毫秒時間戳
            "content": message_data.get("content", ""),
            "images": message_data.get("images", []),
            "submission_method": message_data.get("submission_method", "manual"),
            "type": "feedback",
        }

        self.user_messages.append(user_message)
        debug_log(
            f"會話 {self.session_id} 添加用戶消息，總數: {len(self.user_messages)}"
        )

    def _process_images(self, images: list[dict]) -> list[dict]:
        """
        處理圖片數據，轉換為統一格式

        Args:
            images: 原始圖片數據列表

        Returns:
            List[dict]: 處理後的圖片數據
        """
        processed_images = []

        # image_size_limit 由用戶端送來，只能調低伺服器上限（#269）：
        # 0（無限制）、非整數或超過上限的值一律改用 MAX_IMAGE_SIZE_HARD_LIMIT
        requested_limit = self.settings.get("image_size_limit", MAX_IMAGE_SIZE)
        size_limit = (
            requested_limit
            if isinstance(requested_limit, int)
            and 0 < requested_limit <= MAX_IMAGE_SIZE_HARD_LIMIT
            else MAX_IMAGE_SIZE_HARD_LIMIT
        )

        for img in images:
            try:
                if not all(key in img for key in ["name", "data", "size"]):
                    continue

                # 解碼 base64 數據
                if isinstance(img["data"], str):
                    try:
                        image_bytes = base64.b64decode(img["data"])
                    except Exception as e:
                        debug_log(f"圖片 {img['name']} base64 解碼失敗: {e}")
                        continue
                else:
                    image_bytes = img["data"]

                if len(image_bytes) == 0:
                    debug_log(f"圖片 {img['name']} 數據為空，跳過")
                    continue

                # 以解碼後的實際大小判斷，不採用用戶端宣稱的 size
                if len(image_bytes) > size_limit:
                    debug_log(
                        f"圖片 {img['name']} 超過大小限制 ({size_limit} bytes)，跳過"
                    )
                    continue

                processed_images.append(
                    {
                        "name": img["name"],
                        "data": image_bytes,  # 保存原始 bytes 數據
                        "size": len(image_bytes),
                    }
                )

                debug_log(
                    f"圖片 {img['name']} 處理成功，大小: {len(image_bytes)} bytes"
                )

            except Exception as e:
                debug_log(f"圖片處理錯誤: {e}")
                continue

        return processed_images

    async def _cleanup_resources_on_timeout(self):
        """超時時清理所有資源（保持向後兼容）"""
        await self._cleanup_resources_enhanced(CleanupReason.TIMEOUT)

    async def _cleanup_resources_enhanced(
        self, reason: CleanupReason, *, preserve_websocket: bool = False
    ):
        """增強的資源清理方法"""
        if self._cleanup_done:
            return  # 避免重複清理

        cleanup_start_time = time.time()
        self._cleanup_done = True

        debug_log(f"開始清理會話 {self.session_id} 的資源，原因: {reason.value}")

        # 更新清理統計
        self.cleanup_stats["cleanup_count"] += 1
        self.cleanup_stats["cleanup_reason"] = reason.value
        self.cleanup_stats["last_cleanup_time"] = datetime.now().isoformat()

        resources_cleaned = 0
        memory_before = 0

        try:
            # 記錄清理前的內存使用（如果可能）
            try:
                process = psutil.Process()
                memory_before = process.memory_info().rss
            except:
                pass

            # 1. 取消自動清理定時器
            if self.cleanup_timer:
                self.cleanup_timer.cancel()
                self.cleanup_timer = None
                resources_cleaned += 1

            # 1.5. 取消用戶超時計時器
            if self.user_timeout_timer:
                self.user_timeout_timer.cancel()
                self.user_timeout_timer = None
                resources_cleaned += 1

            # 1.6. 取消斷線寬限計時器
            if self.disconnect_timer:
                self._cancel_disconnect_timer()
                resources_cleaned += 1

            # 續期時把連線留給下一輪，否則新分頁拿不到原分頁的草稿。
            if self.websocket and not preserve_websocket:
                try:
                    # 根據清理原因獲取訊息代碼
                    code_key_map = {
                        CleanupReason.TIMEOUT: "TIMEOUT_CLEANUP",
                        CleanupReason.EXPIRED: "EXPIRED_CLEANUP",
                        CleanupReason.MEMORY_PRESSURE: "MEMORY_PRESSURE_CLEANUP",
                        CleanupReason.MANUAL: "MANUAL_CLEANUP",
                        CleanupReason.ERROR: "ERROR_CLEANUP",
                        CleanupReason.SHUTDOWN: "SHUTDOWN_CLEANUP",
                    }

                    code_key = code_key_map.get(reason, "SESSION_CLEANUP")

                    await self.websocket.send_json(
                        {
                            "type": "notification",
                            "code": self.get_message_code(code_key),
                            "severity": "warning",
                            "reason": reason.value,
                        }
                    )
                    await asyncio.sleep(0.1)  # 給前端一點時間處理消息

                    # 安全關閉 WebSocket
                    await self._safe_close_websocket()
                    debug_log(f"會話 {self.session_id} WebSocket 已關閉")
                    resources_cleaned += 1
                except Exception as e:
                    debug_log(f"關閉 WebSocket 時發生錯誤: {e}")
                finally:
                    self.websocket = None

            # 3. 設置完成事件（防止其他地方還在等待）
            self.feedback_completed.set()

            # 4. 清理臨時數據
            images_count = len(self.images)

            self.images.clear()
            self.settings.clear()

            if images_count > 0:
                resources_cleaned += images_count
                debug_log(f"清理了 {images_count} 張圖片")

            # 5. 更新會話狀態
            if reason == CleanupReason.EXPIRED:
                self.status = SessionStatus.EXPIRED
            elif reason == CleanupReason.TIMEOUT:
                self.status = SessionStatus.TIMEOUT
            elif reason == CleanupReason.ERROR:
                self.status = SessionStatus.ERROR
            else:
                self.status = SessionStatus.COMPLETED

            # 6. 調用清理回調函數
            for callback in self.cleanup_callbacks:
                try:
                    if asyncio.iscoroutinefunction(callback):
                        await callback(self, reason)
                    else:
                        callback(self, reason)
                except Exception as e:
                    debug_log(f"清理回調執行失敗: {e}")

            # 7. 計算清理效果
            cleanup_duration = time.time() - cleanup_start_time
            memory_after = 0
            try:
                process = psutil.Process()
                memory_after = process.memory_info().rss
            except:
                pass

            memory_freed = max(0, memory_before - memory_after)

            # 更新清理統計
            self.cleanup_stats.update(
                {
                    "cleanup_duration": cleanup_duration,
                    "memory_freed": memory_freed,
                    "resources_cleaned": resources_cleaned,
                }
            )

            debug_log(
                f"會話 {self.session_id} 資源清理完成，耗時: {cleanup_duration:.2f}秒，"
                f"清理資源: {resources_cleaned}個，釋放內存: {memory_freed}字節"
            )

        except Exception as e:
            error_id = ErrorHandler.log_error_with_context(
                e,
                context={
                    "session_id": self.session_id,
                    "cleanup_reason": reason.value,
                    "operation": "增強資源清理",
                },
                error_type=ErrorType.SYSTEM,
            )
            debug_log(
                f"清理會話 {self.session_id} 資源時發生錯誤 [錯誤ID: {error_id}]: {e}"
            )

            # 即使發生錯誤也要更新統計
            self.cleanup_stats["cleanup_duration"] = time.time() - cleanup_start_time

    def _cleanup_sync(self):
        """同步清理會話資源（但保留 WebSocket 連接）- 保持向後兼容"""
        self._cleanup_sync_enhanced(CleanupReason.MANUAL, preserve_websocket=True)

    def _cleanup_sync_enhanced(
        self, reason: CleanupReason, preserve_websocket: bool = False
    ):
        """增強的同步清理會話資源"""
        if self._cleanup_done and not preserve_websocket:
            return

        cleanup_start_time = time.time()
        debug_log(
            f"同步清理會話 {self.session_id} 資源，原因: {reason.value}，保留WebSocket: {preserve_websocket}"
        )

        # 更新清理統計
        self.cleanup_stats["cleanup_count"] += 1
        self.cleanup_stats["cleanup_reason"] = reason.value
        self.cleanup_stats["last_cleanup_time"] = datetime.now().isoformat()

        resources_cleaned = 0
        memory_before = 0

        try:
            # 記錄清理前的內存使用
            try:
                process = psutil.Process()
                memory_before = process.memory_info().rss
            except:
                pass

            # 1. 取消自動清理定時器
            if self.cleanup_timer:
                self.cleanup_timer.cancel()
                self.cleanup_timer = None
                resources_cleaned += 1

            if self.disconnect_timer:
                self._cancel_disconnect_timer()
                resources_cleaned += 1

            # 2. 清理臨時數據
            images_count = len(self.images)

            if not preserve_websocket:
                self.images.clear()
                self.settings.clear()
                resources_cleaned += images_count

            # 3. 設置完成事件
            if not preserve_websocket:
                self.feedback_completed.set()

            # 4. 更新狀態
            if not preserve_websocket:
                if reason == CleanupReason.EXPIRED:
                    self.status = SessionStatus.EXPIRED
                elif reason == CleanupReason.TIMEOUT:
                    self.status = SessionStatus.TIMEOUT
                elif reason == CleanupReason.ERROR:
                    self.status = SessionStatus.ERROR
                else:
                    self.status = SessionStatus.COMPLETED

                self._cleanup_done = True

            # 5. 調用清理回調函數（同步版本）
            for callback in self.cleanup_callbacks:
                try:
                    if not asyncio.iscoroutinefunction(callback):
                        callback(self, reason)
                except Exception as e:
                    debug_log(f"同步清理回調執行失敗: {e}")

            # 6. 計算清理效果
            cleanup_duration = time.time() - cleanup_start_time
            memory_after = 0
            try:
                process = psutil.Process()
                memory_after = process.memory_info().rss
            except:
                pass

            memory_freed = max(0, memory_before - memory_after)

            # 更新清理統計
            self.cleanup_stats.update(
                {
                    "cleanup_duration": cleanup_duration,
                    "memory_freed": memory_freed,
                    "resources_cleaned": resources_cleaned,
                }
            )

            debug_log(
                f"會話 {self.session_id} 同步清理完成，耗時: {cleanup_duration:.2f}秒，"
                f"清理資源: {resources_cleaned}個，釋放內存: {memory_freed}字節"
            )

        except Exception as e:
            error_id = ErrorHandler.log_error_with_context(
                e,
                context={
                    "session_id": self.session_id,
                    "cleanup_reason": reason.value,
                    "preserve_websocket": preserve_websocket,
                    "operation": "同步資源清理",
                },
                error_type=ErrorType.SYSTEM,
            )
            debug_log(
                f"同步清理會話 {self.session_id} 資源時發生錯誤 [錯誤ID: {error_id}]: {e}"
            )

            # 即使發生錯誤也要更新統計
            self.cleanup_stats["cleanup_duration"] = time.time() - cleanup_start_time

    def cleanup(self):
        """同步清理會話資源（保持向後兼容）"""
        self._cleanup_sync_enhanced(CleanupReason.MANUAL)

    async def _safe_close_websocket(self):
        """安全關閉 WebSocket 連接，避免事件循環衝突"""
        if not self.websocket:
            return

        try:
            # 檢查連接狀態
            if (
                hasattr(self.websocket, "client_state")
                and self.websocket.client_state.DISCONNECTED
            ):
                debug_log("WebSocket 已斷開，跳過關閉操作")
                return

            # 嘗試正常關閉
            await asyncio.wait_for(
                self.websocket.close(code=1000, reason="會話清理"), timeout=2.0
            )
            debug_log(f"會話 {self.session_id} WebSocket 已正常關閉")

        except TimeoutError:
            debug_log(f"會話 {self.session_id} WebSocket 關閉超時")
        except RuntimeError as e:
            if "attached to a different loop" in str(e):
                debug_log(
                    f"會話 {self.session_id} WebSocket 事件循環衝突，忽略關閉錯誤: {e}"
                )
            else:
                debug_log(f"會話 {self.session_id} WebSocket 關閉時發生運行時錯誤: {e}")
        except Exception as e:
            debug_log(f"會話 {self.session_id} 關閉 WebSocket 時發生未知錯誤: {e}")
