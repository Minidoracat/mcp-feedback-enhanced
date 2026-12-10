# MCP Feedback Enhanced（互動回饋 MCP）

**🌐 語言切換 / Language:** [English](README.md) | **繁體中文** | [简体中文](README.zh-CN.md)

**原作者：** [Fábio Ferreira](https://x.com/fabiomlferreira) | [原始專案](https://github.com/noopstudios/interactive-feedback-mcp) ⭐
**分支版本：** [Minidoracat](https://github.com/Minidoracat)
**UI 設計參考：** [sanshao85/mcp-feedback-collector](https://github.com/sanshao85/mcp-feedback-collector)

> ## 📢 維護狀態（2026-08）
>
> 專案已恢復維護。**請升級到 v2.9.0 以上** — 更早的版本有已知的安全問題：
>
> ```bash
> uvx mcp-feedback-enhanced@latest
> ```
>
> **v2.9.0 的重要變更：**
> - 🔒 **修復 DNS rebinding**（私下回報的 `GHSA-r627-jm6x-pj5r`）：惡意網頁可以把自己的網域指向 `127.0.0.1`，讀取你的會話；綁 `0.0.0.0` 時還能改設定、代替你送出回饋。伺服器現在會檢查 Host header，並要求每次啟動時產生的 token。**用法改變：** 請從伺服器開啟、或印在 MCP log 裡的網址開 Web UI（網址帶有 token）；用主機名稱連線時，要把名稱列進 `MCP_WEB_ALLOWED_HOSTS`。詳見 [SECURITY.md](SECURITY.md)。
>
> **v2.6.1 的重要變更：**
> - 🔒 **移除命令執行功能**：修復 [#219](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/219)（未認證 WebSocket 可執行任意程式）。原本的 blocklist 只擋 shell metacharacter，但因為使用 `shell=False`，metacharacter 本來就不是風險點——`cat`、`curl`、`wget`、`python` 等可直接執行；且自動執行命令**預設為啟用**。此功能已完全移除，不會再提供。詳見 [SECURITY.md](SECURITY.md)。
> - 🔒 **修復 Cross-Site WebSocket Hijacking**（私下回報的 `GHSA-cmr5-gpm3-79vf`、`GHSA-2wx7-r4rh-f663`）：瀏覽器開啟 WebSocket 不受 same-origin policy 限制，惡意網頁可讓你的瀏覽器連上本機 `/ws`。現已在 `accept()` 前驗證 Origin，跨站連線一律以 403 拒絕。
> - 🐛 修復新版 Starlette 造成 Web UI 直接 500 的問題（[#213](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/213)、[#217](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/217)、[#221](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/221)、[#228](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/228)）。
> - 🐛 修復圖片序列化錯誤（[#154](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/154) 等），改用標準 `mcp.types.ImageContent`。
>
> **目前維護範圍：** 安全問題、以及「裝了就壞」的相容性問題（依賴更新、上游破壞性變更）。
> 其餘範圍會依社群回饋調整，詳見置頂 discussion。
>
> **一個必須講清楚的事：** 本專案原始賣點是「在 Cursor 按次計費制下合併多輪互動以節省額度」。
> Cursor 已於 2025 年 6 月改為依 token 用量計費，**這個前提已不成立**
> （見 [#115](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/115)、[#200](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/200)）。
> 現在的定位是「在長任務中插入人工檢查點」，不再是省額度工具。
>
> 另外，MCP 協定與各用戶端現已原生支援 **Elicitation**（伺服器主動請求使用者輸入）
> 與 **MCP Apps**（工具回傳互動式 UI）。如果原生能力已滿足你的需求，直接用原生的即可 —
> 若有原生做不到的情境，歡迎到 discussion 告訴我，那會決定接下來修什麼。

## 🎯 核心概念

這是一個 [MCP 伺服器](https://modelcontextprotocol.io/)，建立**回饋導向的開發工作流程**，提供**Web UI 和桌面應用程式**雙重選擇，完美支援本機、**SSH 遠端開發環境**與 **WSL (Windows Subsystem for Linux) 環境**。透過引導 AI 與使用者確認而非進行推測性操作，在長任務中插入人工檢查點，降低 AI 跑偏與返工。

**🌐 雙重介面架構優勢：**
- 🌐 **Web UI 介面**：無需 GUI 依賴，適合本機、遠端和 WSL 環境（主要維護的介面）
- 🖥️ **桌面應用程式**：載入同一個 Web UI 的 Tauri 殼，支援 Windows、macOS、Linux（**v2.8.0 起僅維護、不再新增功能，預計 v3 移除**，見下方「桌面應用程式維護狀態」）
- 📦 **統一功能**：兩種介面提供完全相同的功能體驗

**支援平台：** [Cursor](https://www.cursor.com) | [Cline](https://cline.bot) | [Windsurf](https://windsurf.com) | [Augment](https://www.augmentcode.com) | [Trae](https://www.trae.ai)

### 🔄 工作流程
1. **AI 呼叫** → `mcp-feedback-enhanced` 工具
2. **介面啟動** → 自動開啟桌面應用程式或瀏覽器介面（根據設定）
3. **智慧互動** → 提示詞選擇、文字輸入、圖片上傳、自動提交
4. **即時回饋** → WebSocket 連線即時傳遞資訊給 AI
5. **會話追蹤** → 自動記錄會話歷史與統計
6. **流程繼續** → AI 根據回饋調整行為或結束任務

## 🌟 主要功能

### 🖥️ 雙重介面支援
- **桌面應用程式**：基於 Tauri 的跨平台原生應用，支援 Windows、macOS、Linux
- **Web UI 介面**：輕量級瀏覽器介面，適合遠端和 WSL 環境
- **環境適應**：WSL 中自動改用 Windows 瀏覽器開啟介面；SSH Remote 需設定連接埠轉送（見常見問題）
- **統一功能體驗**：兩種介面提供完全相同的功能

### 📝 智慧工作流程
- **提示詞管理**：常用提示詞的 CRUD 操作、使用統計、智慧排序
- **自動定時提交**：1-86400 秒彈性計時器，支援暫停、恢復、取消，新增暫停/開始按鈕控制
- **會話管理追蹤**：本機檔案儲存、隱私控制、歷史匯出（支援 JSON、CSV、Markdown 格式）、即時統計、彈性逾時設定
- **連線監控**：WebSocket 狀態監控、自動重連、品質指示
- **AI 工作摘要 Markdown 顯示**：支援豐富的 Markdown 語法渲染，包含標題、粗體、程式碼區塊、列表、連結等格式，提升內容可讀性

### 🎨 現代化體驗
- **響應式設計**：適應不同螢幕尺寸，模組化 JavaScript 架構
- **音效通知**：內建多種音效、支援自訂音效上傳、音量控制
- **系統通知**（v2.6.0）：重要事件（如自動提交、會話逾時等）的系統級即時提醒
- **智慧記憶**：輸入框高度記憶、一鍵複製、設定持久化
- **多語言支援**：繁體中文、英文、簡體中文，即時切換

### 🖼️ 圖片與媒體
- **全格式支援**：PNG、JPG、JPEG、GIF、BMP、WebP
- **便捷上傳**：拖放檔案、剪貼簿貼上（Ctrl+V）
- **無限制處理**：支援任意大小圖片，自動智慧處理

## 🌐 介面預覽

### Web UI 介面（v2.5.0 - 支援桌面應用程式）

<div align="center">
  <img src="docs/zh-TW/images/web1.png" width="400" alt="Web UI 主介面 - 提示詞管理與自動提交" />
</div>

<details>
<summary>📱 點選查看完整介面截圖</summary>

<div align="center">
  <img src="docs/zh-TW/images/web2.jpeg" width="800" alt="Web UI 完整介面 - 會話管理與設定" />
</div>

</details>

*Web UI 介面 - 支援桌面應用程式和 Web 介面，提供提示詞管理、自動提交、會話追蹤等智慧功能*

### 桌面應用程式介面（v2.5.0 新功能）

<div align="center">
  <img src="docs/zh-TW/images/desktop1.png" width="600" alt="桌面應用程式 - 原生跨平台桌面體驗" />
</div>

*桌面應用程式 - 基於 Tauri 框架的原生跨平台桌面應用，支援 Windows、macOS、Linux，提供與 Web UI 完全相同的功能*

**快捷鍵支援**
- `Ctrl+Enter`（Windows/Linux）/ `Cmd+Enter`（macOS）：提交回饋（主鍵盤與數字鍵盤皆支援）
- `Ctrl+V`（Windows/Linux）/ `Cmd+V`（macOS）：直接貼上剪貼簿圖片
- `Ctrl+I`（Windows/Linux）/ `Cmd+I`（macOS）：快速聚焦輸入框 (感謝 @penn201500)

## 🚀 快速開始

### 1. 安裝與測試
```bash
# 安裝 uv（如果尚未安裝）
pip install uv
```

### 2. 設定 MCP
**基本設定**（適合大多數使用者）：
```json
{
  "mcpServers": {
    "mcp-feedback-enhanced": {
      "command": "uvx",
      "args": ["mcp-feedback-enhanced@latest"],
      "timeout": 600,
      "autoApprove": ["interactive_feedback"]
    }
  }
}
```

**進階設定**（需要自訂環境）：
```json
{
  "mcpServers": {
    "mcp-feedback-enhanced": {
      "command": "uvx",
      "args": ["mcp-feedback-enhanced@latest"],
      "timeout": 600,
      "env": {
        "MCP_DEBUG": "false",
        "MCP_WEB_HOST": "127.0.0.1",
        "MCP_WEB_PORT": "8765",
        "MCP_LANGUAGE": "zh-TW"
      },
      "autoApprove": ["interactive_feedback"]
    }
  }
}
```

**桌面應用程式設定**（v2.5.0 新功能 - 使用原生桌面應用程式）：
```json
{
  "mcpServers": {
    "mcp-feedback-enhanced": {
      "command": "uvx",
      "args": ["mcp-feedback-enhanced@latest"],
      "timeout": 600,
      "env": {
        "MCP_DESKTOP_MODE": "true",
        "MCP_WEB_HOST": "127.0.0.1",
        "MCP_WEB_PORT": "8765",
        "MCP_DEBUG": "false"
      },
      "autoApprove": ["interactive_feedback"]
    }
  }
}
```

> **⚠️ 桌面應用程式維護狀態（v2.8.0 起）**
>
> 桌面應用程式進入 **maintenance-only**：不再新增功能（例如視窗置頂、常駐、提交後保留視窗），只修安全問題與「完全無法啟動」的相容性問題；預計於 v3 移除，屆時會在發布說明標明最後一個含桌面 binary 的版本。理由：它只是載入 Web UI 的一層 Tauri 殼，卻佔了套件八成體積、需要三平台 CI 與簽章，而回報的問題多是無法在 CI 重現的平台相容性（防毒誤判、glibc、Gatekeeper、高 DPI、多螢幕）。
>
> - **想繼續用桌面模式**：把 IDE 的 MCP 設定 `args` 從 `mcp-feedback-enhanced@latest` 改成固定版本（例如 `mcp-feedback-enhanced@2.8.0`），並保留 `MCP_DESKTOP_MODE=true`。2.8.0 起若桌面殼無法啟動（被防毒隔離、glibc 太舊、Gatekeeper 擋下、啟動後隨即出錯退出），該次會自動改開瀏覽器並在 stderr 印出網址，不再空等到逾時；重啟 MCP 伺服器後會再嘗試桌面。不要釘到 2.6.0 或更早（含未認證命令執行漏洞，見 [SECURITY.md](SECURITY.md)）。
> - **改用 Web 模式**：移除 `MCP_DESKTOP_MODE` 即可，功能完全相同，提交後分頁會保留、下次呼叫自動更新內容。想要獨立視窗，可在 Chrome／Edge 開啟回饋頁後選「安裝為應用程式」——但這只是瀏覽器功能，不是桌面版的等價替代：後端仍由 MCP 呼叫啟動、關掉應用程式視窗後下次呼叫會開在一般瀏覽器分頁而非該視窗、連接埠改變時要重新安裝、通知權限需重新授權；視窗置頂請用作業系統工具。

**設定檔範例**：
- 桌面模式：[examples/mcp-config-desktop.json](examples/mcp-config-desktop.json)
- Web 模式：[examples/mcp-config-web.json](examples/mcp-config-web.json)

### 3. 設定提示工程
為了取得最佳效果，請在 AI 助手中加入以下規則：

```
# MCP Interactive Feedback 規則

注意在任務完成前根據mcp-feedback-enhanced工具的要求進行工具呼叫
```

## ⚙️ 進階設定

### 環境變數
| 變數 | 用途 | 值 | 預設 |
|------|------|-----|------|
| `MCP_DEBUG` | 除錯模式 | `true`/`false` | `false` |
| `MCP_WEB_HOST` | Web UI 主機綁定 | IP 位址或主機名稱 | `127.0.0.1` |
| `MCP_WEB_ALLOWED_HOSTS` | 請求的 Host header 額外允許的主機名稱；`localhost`、任何 IP 位址與 `MCP_WEB_HOST` 的值一律允許，其他名稱回 400 | 逗號分隔的主機名稱，不含連接埠、不分大小寫、不支援萬用字元 | 未設定 |
| `MCP_WEB_PORT` | Web UI 連接埠（`0` 表示由系統分配可用連接埠，每次啟動可能不同） | `0`、`1024-65535` | `8765` |
| `MCP_DESKTOP_MODE` | 桌面應用程式模式 | `true`/`false` | `false` |
| `MCP_LANGUAGE` | 強制指定網頁介面語言（也用於回給 AI 的錯誤訊息） | `zh-TW`/`zh-CN`/`en` | 未設定 |
| `MCP_MAX_FEEDBACK_TIMEOUT` | 單次 `interactive_feedback` 等待的上限（秒），較大的 `timeout` 會被限制到這個值。Cursor 對單次工具呼叫有 3600 秒的硬上限，使用 Cursor 可設為 `3300` | `60` 以上 | `86400` |
| `MCP_HEARTBEAT_INTERVAL` | 等待期間送出 MCP 進度通知的間隔（秒），避免 Cursor 等客戶端觸發 idle timeout；呼叫結束或超過 3300 秒後停止。`0` 表示關閉 | `0` 或正整數 | `30` |
| `MCP_FEEDBACK_RENEW_ON_EXPIRY` | 等滿一輪等待視窗仍無回應時，請 AI 再次呼叫工具，而不是結束任務；搭配 `MCP_MAX_FEEDBACK_TIMEOUT` 使用 | `true`/`false` | `false` |

**`MCP_WEB_HOST` 說明**：
- `127.0.0.1`（預設）：僅本機存取，**建議維持此設定**
- `0.0.0.0`：綁定所有網路介面。⚠️ **不建議**：v2.9.0 起 Web UI 需要伺服器開啟的網址裡的 token，但 token 與整個會話都走明文 HTTP，能監看網路的人都截得到。遠端開發請改用 SSH 連接埠轉送（見常見問題）。

**`MCP_LANGUAGE` 說明**：
- 只接受 `zh-TW`（繁體中文）、`zh-CN`（簡體中文）、`en`（英文）這三個值，前後空白會忽略；其他值（例如 `ja`、`EN`、`zh_TW` 或空字串）一律忽略，視同未設定
- 網頁介面語言（回饋頁與等待頁相同）：
  1. `MCP_LANGUAGE`：開頁就是指定的語言。語言選單仍可切換，但只在目前頁面有效，不會存檔，重新整理或重開頁面就回到 `MCP_LANGUAGE`；設定期間不讀也不改 `ui_settings.json` 裡存的語言
  2. 在介面中儲存的語言（`~/.config/mcp-feedback-enhanced/ui_settings.json` 的 `language`）
  3. 瀏覽器語言
  4. 繁體中文（`zh-TW`）

  沒有設定 `MCP_LANGUAGE` 時，在介面切換語言會存進 `ui_settings.json`。
- 回給 AI 的錯誤訊息語言：
  1. `MCP_LANGUAGE`
  2. 系統環境變數（`LANG`、`LC_ALL`、`LC_MESSAGES`、`LANGUAGE`）
  3. 系統 locale
  4. 繁體中文（`zh-TW`）

  在網頁介面選的語言不影響錯誤訊息。

### 測試選項
```bash
# 版本查詢
uvx mcp-feedback-enhanced@latest version       # 檢查版本

# 介面測試
uvx mcp-feedback-enhanced@latest test --web    # 測試 Web UI (自動持續執行)
uvx mcp-feedback-enhanced@latest test --desktop # 測試桌面應用程式 (v2.5.0 新功能)

# 除錯模式（test 子命令會自動設定 MCP_DEBUG=true，除錯日誌寫到 stderr）
uvx mcp-feedback-enhanced@latest test --web

# 指定語言測試（語言選單切換只在目前頁面有效，不會存檔）
MCP_LANGUAGE=en uvx mcp-feedback-enhanced@latest test --web    # 強制使用英文介面
MCP_LANGUAGE=zh-TW uvx mcp-feedback-enhanced@latest test --web  # 強制使用繁體中文
MCP_LANGUAGE=zh-CN uvx mcp-feedback-enhanced@latest test --web  # 強制使用簡體中文
```

### 開發者安裝
```bash
git clone https://github.com/Minidoracat/mcp-feedback-enhanced.git
cd mcp-feedback-enhanced
uv sync
```

**本機測試方式**
```bash
# 功能測試
make test-web                                            # Web UI 測試 (持續執行)
make test-desktop-func                                   # 桌面應用功能測試

# 或直接使用指令
uv run python -m mcp_feedback_enhanced test --web       # 使用專案 .venv 測試 Web UI (持續執行)
uvx --no-cache --with-editable . mcp-feedback-enhanced test --web   # Web UI 測試 (持續執行)
uvx --no-cache --with-editable . mcp-feedback-enhanced test --desktop # 桌面應用測試

# 桌面應用建置 (v2.5.0 新功能)
make build-desktop                                       # 建置桌面應用 (debug 模式)
make build-desktop-release                               # 建置桌面應用 (release 模式)
make test-desktop                                        # 測試桌面應用
make clean-desktop                                       # 清理桌面建置產物

# 單元測試
make test                                                # 執行所有單元測試
make test-fast                                          # 快速測試 (跳過慢速測試)
make test-cov                                           # 測試並產生覆蓋率報告

# 程式碼品質檢查
make check                                              # 完整程式碼品質檢查
make quick-check                                        # 快速檢查並自動修復
```

**測試說明**
- **功能測試**：測試 MCP 工具的完整功能流程
- **單元測試**：測試各個模組的獨立功能
- **覆蓋率測試**：生成 HTML 覆蓋率報告到 `htmlcov/` 目錄
- **品質檢查**：包含 linting、格式化、型別檢查


## 🆕 版本更新記錄

📋 **完整版本更新記錄：** [RELEASE_NOTES/CHANGELOG.zh-TW.md](RELEASE_NOTES/CHANGELOG.zh-TW.md)

### 最新版本亮點（v2.6.0）
- 📊 **會話匯出功能**: 支援將會話記錄匯出為多種格式，方便分享和存檔
- ⏸️ **自動提交控制**: 新增暫停和開始按鈕，讓使用者更好控制自動提交時機
- 🔔 **系統通知**: 新增系統級通知功能，重要事件即時提醒
- ⏱️ **會話逾時機制優化**: 重新設計會話管理，提供更彈性的設定選項
- 🌏 **多語系強化**: 重構多語系架構，通知系統也完整支援多語言
- 🎨 **介面簡化**: 大幅簡化使用者介面，提升使用體驗

## 🐛 常見問題

### 🌐 SSH Remote 環境問題
**Q: SSH Remote 環境下瀏覽器無法啟動或無法存取**
A: **建議使用 SSH 連接埠轉送**（安全，不暴露服務）：

1. 使用預設設定（`MCP_WEB_HOST`: `127.0.0.1`）
2. 設定 SSH 連接埠轉送（本機連接埠不必和遠端相同）：
   - **VS Code Remote SSH**: 按 `Ctrl+Shift+P` → "Forward a Port" → 輸入 `8765`
   - **Cursor SSH Remote**: 手動加入連接埠轉送規則（連接埠 8765）
3. 等 AI 呼叫 `interactive_feedback`。每次開啟瀏覽器，MCP log 都會印出含 token 的網址（不需要 `MCP_DEBUG`）：`http://127.0.0.1:8765/?token=…`
4. 複製整段網址，把 `127.0.0.1:8765` 換成你轉送後的本機位址（例如 `localhost:8765`；用 `ssh -L 9999:localhost:8765` 時是 `localhost:9999`），在本機瀏覽器開啟。網址一定要帶 token：只開 `http://localhost:8765` 會看到「這個網址需要 token」的說明頁。

> ⚠️ 舊版 README 曾建議設定 `MCP_WEB_HOST=0.0.0.0` 直接對外開放。**仍然不建議**：
> token 與會話內容都走明文 HTTP，網路路徑上的人截到 token 後就能讀取你的會話並提交回饋。

詳細解決方案請參考：[SSH Remote 環境使用指南](docs/zh-TW/ssh-remote/browser-launch-issues.md)

**Q: 為什麼沒有接收到 MCP 新的回饋？**
A: 可能是 WebSocket 連線問題。**解決方法**：直接重新整理瀏覽器頁面。

**Q: 為什麼沒有呼叫出 MCP？**
A: 請確認 MCP 工具狀態為綠燈。**解決方法**：反覆開關 MCP 工具，等待幾秒讓系統重新連線。

**Q: Augment 無法啟動 MCP**
A: **解決方法**：完全關閉並重新啟動 VS Code 或 Cursor，重新開啟專案。

### 🔧 一般問題
**Q: 如何使用桌面應用程式？**
A: v2.5.0 新增跨平台桌面應用程式支援。在 MCP 設定中加入 `"MCP_DESKTOP_MODE": "true"` 即可啟用：
```json
{
  "mcpServers": {
    "mcp-feedback-enhanced": {
      "command": "uvx",
      "args": ["mcp-feedback-enhanced@latest"],
      "timeout": 600,
      "env": {
        "MCP_DESKTOP_MODE": "true",
        "MCP_WEB_PORT": "8765"
      },
      "autoApprove": ["interactive_feedback"]
    }
  }
}
```
**設定檔範例**：[examples/mcp-config-desktop.json](examples/mcp-config-desktop.json)

**Q: 如何使用舊版 PyQt6 GUI 介面？**
A: v2.4.0 版本已完全移除 PyQt6 GUI 依賴。如需使用舊版 GUI，請指定 v2.3.0 或更早版本：`uvx mcp-feedback-enhanced@2.3.0`
**注意**：舊版本不包含新功能（提示詞管理、自動提交、會話管理、桌面應用程式等）。

**Q: 出現 "Unexpected token 'D'" 錯誤**
A: 除錯輸出干擾。設定 `MCP_DEBUG=false` 或移除該環境變數。

**Q: 中文字元亂碼**
A: 已在 v2.0.3 修復。更新到最新版本：`uvx mcp-feedback-enhanced@latest`

**Q: 圖片上傳失敗**
A: 檢查檔案格式（PNG/JPG/JPEG/GIF/BMP/WebP）。系統支援任意大小的圖片檔案。

**Q: Web UI 無法啟動**
A: 檢查防火牆設定或嘗試使用不同的連接埠。

**Q: UV Cache 佔用過多磁碟空間**
A: 由於頻繁使用 `uvx` 命令，cache 可能會累積到數十 GB。建議定期清理：
```bash
# 查看 cache 大小和詳細資訊
python scripts/cleanup_cache.py --size

# 預覽清理內容（不實際清理）
python scripts/cleanup_cache.py --dry-run

# 執行標準清理
python scripts/cleanup_cache.py --clean

# 強制清理（會嘗試關閉相關處理程序，解決 Windows 檔案佔用問題）
python scripts/cleanup_cache.py --force

# 或直接使用 uv 命令
uv cache clean
```
詳細說明請參考：[Cache 管理指南](docs/zh-TW/cache-management.md)

**Q: AI 模型無法解析圖片**
A: 各種 AI 模型（包括 Gemini Pro 2.5、Claude 等）在圖片解析上可能存在不穩定性，表現為有時能正確識別、有時無法解析上傳的圖片內容。這是 AI 視覺理解技術的已知限制。建議：
1. 確保圖片品質良好（高對比度、清晰文字）
2. 多嘗試幾次上傳，通常重試可以成功
3. 如持續無法解析，可嘗試調整圖片大小或格式

## 🙏 致謝

### 🌟 支持原作者
**Fábio Ferreira** - [X @fabiomlferreira](https://x.com/fabiomlferreira)
**原始專案：** [noopstudios/interactive-feedback-mcp](https://github.com/noopstudios/interactive-feedback-mcp)

如果您覺得有用，請：
- ⭐ [為原專案按星星](https://github.com/noopstudios/interactive-feedback-mcp)
- 📱 [關注原作者](https://x.com/fabiomlferreira)

### 設計靈感
**sanshao85** - [mcp-feedback-collector](https://github.com/sanshao85/mcp-feedback-collector)

### 貢獻者
**penn201500** - [GitHub @penn201500](https://github.com/penn201500)
- 🎯 自動聚焦輸入框功能 ([PR #39](https://github.com/Minidoracat/mcp-feedback-enhanced/pull/39))

**leo108** - [GitHub @leo108](https://github.com/leo108)
- 🌐 SSH 遠端開發支援 (`MCP_WEB_HOST` 環境變數) ([PR #113](https://github.com/Minidoracat/mcp-feedback-enhanced/pull/113))

**Alsan** - [GitHub @Alsan](https://github.com/Alsan)
- 🍎 macOS PyO3 編譯設定支援 ([PR #93](https://github.com/Minidoracat/mcp-feedback-enhanced/pull/93))

**fireinice** - [GitHub @fireinice](https://github.com/fireinice)
- 📝 工具文件優化 (LLM 指令移至 docstring) ([PR #105](https://github.com/Minidoracat/mcp-feedback-enhanced/pull/105))

### 社群支援
- **Discord：** [https://discord.gg/Gur2V67](https://discord.gg/Gur2V67)
- **Issues：** [GitHub Issues](https://github.com/Minidoracat/mcp-feedback-enhanced/issues)

## ☕ 支持開發

MCP Feedback Enhanced 免費且開源。如果它幫你省下時間，歡迎到 Ko-fi 支持開發：

[![在 Ko-fi 支持我](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/minidoracat)

## 📄 授權

MIT 授權條款 - 詳見 [LICENSE](LICENSE) 檔案。本專案以 Fábio Ferreira 的 [interactive-feedback-mcp](https://github.com/noopstudios/interactive-feedback-mcp) 為基礎，部分內容為 Minidoracat 的修改與增強。

## 📈 Star History

[![Star History Chart](https://api.star-history.com/svg?repos=Minidoracat/mcp-feedback-enhanced&type=Date)](https://star-history.com/#Minidoracat/mcp-feedback-enhanced&Date)

---
**🌟 歡迎 Star 並分享給更多開發者！**
