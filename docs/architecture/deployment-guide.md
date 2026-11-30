# 部署指南

## 🚀 部署架構概覽

MCP Feedback Enhanced 支援本機、SSH 遠端、WSL 與桌面應用程式等使用方式；程式只依環境決定怎麼開啟介面，遠端存取需要自行設定埠轉發。

### 部署拓撲圖

```mermaid
graph TB
    subgraph "本機開發環境"
        LOCAL[本機]
        LOCAL_BROWSER[本機瀏覽器]
        LOCAL --> LOCAL_BROWSER
    end

    subgraph "SSH 遠端環境"
        REMOTE[遠端伺服器]
        SSH_TUNNEL[SSH 埠轉發<br/>需手動設定]
        LOCAL_CLIENT[本機用戶端]
        REMOTE --> SSH_TUNNEL
        SSH_TUNNEL --> LOCAL_CLIENT
    end

    subgraph "WSL 環境"
        WSL[WSL 子系統]
        WIN_BROWSER[Windows 瀏覽器]
        WSL --> WIN_BROWSER
    end
```

## 🛠️ 安裝和設定

### 系統要求

#### 最低要求
- **Python**: 3.11 或更高版本
- **記憶體**: 512MB 可用記憶體
- **磁碟**: 100MB 可用空間
- **網路**: 可用的網路連線
- **瀏覽器**: 支援 Web Audio API 的現代瀏覽器（v2.4.3 音效功能）

#### 建議配備
- **Python**: 3.12+
- **記憶體**: 1GB+ 可用記憶體
- **磁碟**: 500MB+ 可用空間（包含音效檔案儲存）
- **CPU**: 2 核心或更多
- **瀏覽器**: Chrome 90+, Firefox 88+, Safari 14+（完整功能支援）

### 安裝方式

套件提供 `mcp-feedback-enhanced` 指令（另有相容別名 `interactive-feedback-mcp`）。不帶子命令時啟動 MCP 伺服器（stdio），通常由 IDE 依 MCP 設定啟動，不需要手動常駐；Web 服務在 AI 第一次呼叫 `interactive_feedback` 時才啟動。

#### 1. 使用 uvx（建議）
```bash
# 啟動 MCP 伺服器（等同 `server` 子命令）
uvx mcp-feedback-enhanced@latest

# 指定版本
uvx mcp-feedback-enhanced@2.8.4

# 不經 MCP 用戶端，單獨測試 Web UI
uvx mcp-feedback-enhanced@latest test --web
```

#### 2. 使用 pip
```bash
# 安裝
pip install mcp-feedback-enhanced

# 執行
mcp-feedback-enhanced
```

#### 3. 從原始碼安裝
```bash
# 複製儲存庫
git clone https://github.com/Minidoracat/mcp-feedback-enhanced.git
cd mcp-feedback-enhanced

# 使用 uv 安裝
uv sync

# 執行
uv run python -m mcp_feedback_enhanced
```

## 🌍 環境設定

### 環境偵測機制

```mermaid
flowchart TD
    START[AI 呼叫 interactive_feedback] --> DESKTOP{MCP_DESKTOP_MODE 為 true?}
    DESKTOP -->|是| APP[啟動桌面應用程式<br/>失敗時改走下方瀏覽器流程]
    DESKTOP -->|否| TABS{已有連線中的回饋分頁?}
    TABS -->|是| NOTIFY[送出 session_updated<br/>不另開分頁]
    TABS -->|否| WSL{WSL 環境?<br/>只在 Linux 上可能成立}
    WSL -->|是| WSL_BROWSER[依序試 cmd.exe、powershell.exe、wslview<br/>開啟 Windows 瀏覽器]
    WSL -->|否| LOCAL_BROWSER[Python webbrowser.open]
    WSL_BROWSER --> RESULT{開啟成功?}
    LOCAL_BROWSER --> RESULT
    RESULT -->|是| SUCCESS[瀏覽器顯示回饋頁面]
    RESULT -->|否| NOTICE[stderr 印出網址<br/>請使用者手動開啟]
```

SSH、Codespaces、Remote Containers、Docker、Windows 遠端桌面、沒有 `DISPLAY` 的 Linux 會被 `is_remote_environment()` 判定為遠端，但這個結果只寫進除錯日誌與 `get_system_info` 的輸出，不影響上面的開啟流程，也不會建立 SSH 隧道。

### 1. 本機環境部署

**特點**:
- 直接在本機執行
- AI 呼叫 `interactive_feedback` 時開啟本機瀏覽器；已有連線中的回饋分頁時改為通知該分頁更新內容，不另開新分頁
- 最簡單的部署方式

**設定**:
```bash
# 由 IDE 依 MCP 設定啟動，或手動執行
uvx mcp-feedback-enhanced@latest

# 自動開啟的網址: http://127.0.0.1:8765/?token=<每次啟動產生的 token>
# 開啟後 token 換成 cookie 並轉回 /；只開 http://127.0.0.1:8765 會看到 401 說明頁
# 可用 MCP_WEB_HOST、MCP_WEB_PORT 調整；埠被佔用時會改用附近的可用埠
```

### 2. SSH 遠端環境部署

**特點**:
- 在遠端伺服器執行 MCP 伺服器與 Web 服務
- 不會自動建立 SSH 隧道，需自行設定埠轉發，再用本機瀏覽器開啟
- 每次自動開啟瀏覽器，伺服器都會在 stderr 印出含 token 的網址（成功印「已開啟瀏覽器：<網址>」，失敗印「無法自動開啟瀏覽器，請手動開啟：<網址>」），不需要 `MCP_DEBUG`，供遠端手動開啟

**設定步驟**:

1. **在遠端伺服器安裝**:
```bash
# SSH 連線到遠端伺服器
ssh user@remote-server

# 安裝服務
pip install mcp-feedback-enhanced
```

2. **固定埠號**（在 MCP 設定的 `env` 中設定）:
```json
{
    "MCP_WEB_PORT": "8765"
}
```

`MCP_WEB_HOST` 請維持預設的 `127.0.0.1`。設成 `0.0.0.0` 時 token 與會話內容都走明文 HTTP，能監看網路的人截到 token 後就能讀取會話內容並提交回饋。

3. **建立 SSH 埠轉發**（本機埠可以和遠端不同）:
```bash
ssh -L 8765:127.0.0.1:8765 user@remote-server
```

4. **開啟網址**：從 MCP log 複製含 `?token=` 的網址，把主機與埠換成轉發後的本機位址（例如 `http://localhost:8765/?token=…`）。

### 3. WSL 環境部署

**特點**:
- 在 WSL 中執行 MCP 伺服器與 Web 服務
- 只在 Linux 上判斷是否為 WSL：`/proc/version` 含 `microsoft` 或 `wsl`、設了 `WSL_DISTRO_NAME`／`WSL_INTEROP`／`WSLENV`，或存在 `/mnt/c`、`/mnt/d`、`/proc/sys/fs/binfmt_misc/WSLInterop`；原生 Windows 即使設了 `WSLENV` 也不算 WSL
- 偵測到 WSL 時依序用 `cmd.exe /c start`、`powershell.exe Start-Process`、`wslview` 開啟 Windows 瀏覽器；三種都失敗時在 stderr 印出網址

**設定**:
```bash
# 在 WSL 中執行（通常由 IDE 依 MCP 設定啟動）
uvx mcp-feedback-enhanced@latest
```

## ⚙️ 設定選項

### 命令列參數

```bash
mcp-feedback-enhanced [server | test (--web | --desktop) | version]
```

| 子命令／參數 | 描述 |
|------|------|
| （無）或 `server` | 啟動 MCP 伺服器（stdio） |
| `test --web` | 啟動 Web UI 測試並持續執行 |
| `test --desktop` | 啟動桌面應用程式 |
| `version` | 顯示版本資訊 |

`test` 不帶 `--web` 或 `--desktop` 時只印出說明並以狀態碼 1 結束。主機、埠、除錯模式沒有命令列參數，一律用下方環境變數設定。

### 環境變數

| 變數 | 用途 | 預設值 |
|------|------|--------|
| `MCP_DEBUG` | `true`/`1`/`yes`/`on` 時把除錯日誌寫到 stderr | 關閉 |
| `MCP_WEB_HOST` | Web 服務綁定的主機 | `127.0.0.1` |
| `MCP_WEB_ALLOWED_HOSTS` | Host header 額外允許的主機名稱，逗號分隔、不含埠、不分大小寫、不支援萬用字元；`localhost`、IP 位址與 `MCP_WEB_HOST` 一律允許 | 未設定 |
| `MCP_WEB_PORT` | Web 服務埠，`1024`-`65535`；`0` 表示由系統分配 | `8765` |
| `MCP_DESKTOP_MODE` | `true` 時改用桌面應用程式 | 關閉 |
| `MCP_LANGUAGE` | 強制指定網頁介面語言與回給 AI 的錯誤訊息語言；只接受 `zh-TW`、`zh-CN`、`en`，其他值視同未設定。設定後介面的語言切換只在目前頁面有效，不寫進 `ui_settings.json` | 未設定 |
| `MCP_GZIP_MIN_SIZE` | 回應超過此位元組數才 Gzip 壓縮 | `1000` |
| `MCP_GZIP_LEVEL` | Gzip 壓縮等級 | `6` |
| `MCP_STATIC_CACHE_AGE` | `/static/` 的快取秒數 | `3600` |
| `MCP_API_CACHE_AGE` | `/api/` 的快取秒數，只讓瀏覽器快取（`Cache-Control: private`）；`0` 表示不快取（`no-cache, no-store, must-revalidate`） | `0` |

```bash
# 範例
export MCP_WEB_PORT=9000
export MCP_DEBUG=true
export MCP_LANGUAGE=en   # 只接受 zh-TW、zh-CN、en
```

### 設定檔

沒有 `config.json`。Web UI 的設定由瀏覽器端 `SettingsManager` 透過 HTTP API 存到 `~/.config/mcp-feedback-enhanced/`：

| 檔案 | 內容 | 讀寫方式 |
|------|------|----------|
| `ui_settings.json` | 介面設定，包含提示詞（`promptSettings`）、音效與自訂音效（`audioNotificationEnabled`、`audioNotificationVolume`、`selectedAudioId`、`customAudios`）、會話歷史儲存期限（`sessionHistoryRetentionHours`）、使用者訊息記錄（`userMessageRecordingEnabled`、`userMessagePrivacyLevel`）、輸入框高度（`combinedFeedbackTextHeight`）、會話逾時（`sessionTimeoutEnabled`、`sessionTimeoutSeconds`）、日誌等級（`logLevel`） | `GET /api/load-settings`、`POST /api/save-settings`、`POST /api/clear-settings`、`POST /api/log-level` |
| `session_history.json` | 會話歷史 | `GET /api/load-session-history`、`POST /api/save-session-history` |

介面語言存在 `ui_settings.json` 的 `language`，只有使用者在介面切換語言時才寫入（第一次開頁不會把瀏覽器語言寫進去）：沒有設定 `MCP_LANGUAGE` 時，切換結果寫進這裡，「重設設定」會把它從檔案移除；設定 `MCP_LANGUAGE` 時，任何操作都不改這個值（改其他設定或重設設定時保留檔案原本的 `language`）。舊版留下的 `language.json` 已不再讀取，不需要手動刪除。

瀏覽器 localStorage 只存瀏覽器通知設定（`notificationsEnabled`、`notificationTriggerMode`，見 `notification-manager.js`），介面語言不在 localStorage。

## 🆕 v2.4.3 版本部署考慮

### 音效通知系統部署

#### 瀏覽器相容性檢查
```javascript
// 檢查 Web Audio API 支援
function checkAudioSupport() {
    if (typeof Audio === 'undefined') {
        console.warn('Web Audio API 不支援，音效功能將被停用');
        return false;
    }
    return true;
}
```

#### 音效檔案儲存
沒有獨立的音效儲存設定。自訂音效轉成 Base64 後存在 `ui_settings.json` 的 `customAudios`，接受 `audio/mp3`、`audio/mpeg`、`audio/wav`、`audio/ogg`。程式沒有檔案大小或數量上限，上傳大檔會讓 `ui_settings.json` 跟著變大。

#### 自動播放政策處理
```bash
# 部署時需要考慮瀏覽器自動播放限制
# Chrome: 需要使用者互動後才能播放音效
# Firefox: 預設允許音效播放
# Safari: 需要使用者手勢觸發
```

### 會話管理重構部署

#### 會話歷史儲存
會話歷史存在伺服器端的 `~/.config/mcp-feedback-enhanced/session_history.json`，由前端經 `POST /api/save-session-history` 寫入、`GET /api/load-session-history` 讀取，不佔用瀏覽器 localStorage。載入時會移除超過儲存期限的會話；儲存期限是設定 `sessionHistoryRetentionHours`，介面可選 24、72、168、720 小時，預設 72。

#### 隱私設定
隱私相關設定都存在 `ui_settings.json`：

| 設定鍵 | 可選值 | 預設值 |
|--------|--------|--------|
| `userMessageRecordingEnabled` | `true`/`false` | `true` |
| `userMessagePrivacyLevel` | `full`、`basic`、`disabled` | `full` |

### 智慧記憶功能部署

#### ResizeObserver 支援檢查
```javascript
// 檢查 ResizeObserver 支援
if (typeof ResizeObserver === 'undefined') {
    console.warn('ResizeObserver 不支援，高度記憶功能將使用 fallback');
    // 使用 window.resize 事件作為 fallback
}
```

#### 設定儲存
輸入框高度在調整後延遲 500 毫秒（debounce）寫入 `ui_settings.json` 的 `combinedFeedbackTextHeight`，預設 150 像素；沒有其他可調整的記憶設定。

## 🔧 維運管理

### 服務監控

#### 服務狀態檢查
沒有 `/health` 端點，除了 `/static/*` 以外的請求都需要瀏覽器的 token cookie。Web 服務啟動後（AI 第一次呼叫 `interactive_feedback` 之後），不帶 cookie 的 `curl` 會收到 401，回 401 就代表服務在跑：

```bash
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8765/api/session-status
# 401：服務在跑；連線失敗：服務沒有啟動
```

在已開啟 Web UI 的瀏覽器中（已帶 cookie），`GET /api/session-status` 回傳目前會話：

```json
{
    "has_session": true,
    "status": "active",
    "session_info": {
        "project_directory": "/path/to/project",
        "summary": "程式碼審查完成",
        "feedback_completed": false
    }
}
```

沒有活躍會話時回傳 `has_session: false`、`status: "no_session"`。

#### 日誌監控
程式沒有寫日誌檔。設定 `MCP_DEBUG=true` 時，除錯訊息寫到 stderr；預設不輸出，避免干擾 MCP 的 stdio 通訊。

### 效能調優

會話清理與 WebSocket 連線沒有可調整的設定；可用環境變數調整的只有 Gzip 門檻、Gzip 壓縮等級與快取時間（`MCP_GZIP_MIN_SIZE`、`MCP_GZIP_LEVEL`、`MCP_STATIC_CACHE_AGE`、`MCP_API_CACHE_AGE`，見上方環境變數表）。

### 故障排除

#### 常見問題

**v2.4.3 新增問題**：

1. **音效無法播放**
```bash
# 檢查瀏覽器自動播放政策
# 解決方案：使用者需要先與頁面互動
console.log('請點選頁面任意位置以啟用音效功能');

# 檢查音效檔案格式
# 支援格式：MP3, WAV, OGG
# 程式沒有限制檔案大小
```

2. **會話歷史丟失**
```bash
# 會話歷史存在伺服器端，不在 localStorage
cat ~/.config/mcp-feedback-enhanced/session_history.json

# 檢查儲存期限：超過 ui_settings.json 的 sessionHistoryRetentionHours（預設 72 小時）的會話會在載入時被移除
# 檢查隱私設定：userMessageRecordingEnabled 為 false 或 userMessagePrivacyLevel 為 disabled 時不記錄使用者訊息
```

3. **輸入框高度不記憶**
```bash
# 檢查 ResizeObserver 支援
if (typeof ResizeObserver === 'undefined') {
    console.warn('瀏覽器不支援 ResizeObserver');
}

# 檢查設定儲存（高度存在 ui_settings.json，不在 localStorage）
grep combinedFeedbackTextHeight ~/.config/mcp-feedback-enhanced/ui_settings.json
```

4. **埠被佔用**
```bash
# 檢查埠使用情況
netstat -tulpn | grep 8765

# 偏好埠被佔用時，若佔用者是本專案或 uvicorn/fastapi 的 Python 行程，會先嘗試結束它；
# 否則自動往上（最多 100 個）再往下尋找可用埠。要固定改用其他埠：
MCP_WEB_PORT=8766 uvx mcp-feedback-enhanced@latest
```

5. **瀏覽器無法開啟**
```bash
# 每次自動開啟，伺服器都會在 stderr 印出網址，不需要 MCP_DEBUG：
# 成功時「已開啟瀏覽器：<網址>」，失敗時「無法自動開啟瀏覽器，請手動開啟：<網址>」
# 依該網址手動開啟即可（例如 http://127.0.0.1:8765/?token=…，網址要包含 token）
```

6. **SSH 埠轉發失敗**
```bash
# 手動建立埠轉發
ssh -L 8765:127.0.0.1:8765 user@remote-server

# 本機 8765 已被佔用時，改用其他本機埠；開啟網址時把埠換成 8766
ssh -L 8766:127.0.0.1:8765 user@remote-server
```

#### 除錯模式
```bash
# 啟用詳細日誌（寫到 stderr）
MCP_DEBUG=true uvx mcp-feedback-enhanced@latest test --web
```

### 安全設定

#### 存取控制
程式沒有 CORS 設定。每個請求依序經過三層檢查：
- **Host header**：主機名稱必須是 `localhost`、任何 IP 位址、`MCP_WEB_HOST` 的值，或 `MCP_WEB_ALLOWED_HOSTS` 列的名稱（不比較埠），否則 HTTP 回 400、`/ws` 以代碼 4000 關閉，用來擋 DNS rebinding
- **token**：每次啟動產生一個 token，只放在伺服器自動開啟的網址裡；`GET /?token=<token>` 換成 HttpOnly cookie 後轉回 `/`。`/static/*` 以外的請求都要這個 cookie，否則 `/api/*` 回 401、其他頁面回 401 說明頁、`/ws` 以代碼 4001 關閉
- **Origin 與 Content-Type**：`/ws` 與 `/api/*` 的非 GET/HEAD/OPTIONS 請求，瀏覽器帶來的 Origin 的 host:port 必須等於 Host header，否則 `/ws` 以代碼 4003 關閉、`/api/*` 回 403；沒有帶 Origin 的請求直接放行（桌面殼直接載入 `http://127.0.0.1:<port>`，Origin 本來就等於 Host）。`/api/*` 的非 GET/HEAD/OPTIONS 請求還要求 `Content-Type: application/json`，不符回 415

通過檢查的回應都帶 `Content-Security-Policy: frame-ancestors 'none'`，其他網頁不能用 iframe 嵌入 Web UI；FastAPI 的 `/docs`、`/redoc`、`/openapi.json` 已關閉。

token 擋的是惡意網頁，擋不了以同一個使用者身分執行的本機程式（它們讀得到 MCP log 與桌面殼的環境變數）。綁 `0.0.0.0` 時 token 走明文 HTTP，因此 `MCP_WEB_HOST` 請維持預設的 `127.0.0.1`。其他已知限制見 [SECURITY.md](../../SECURITY.md)。

#### 防火牆設定
預設只綁定 `127.0.0.1`，不需要也不應該在防火牆開放 Web 服務埠；遠端使用請改用 SSH 埠轉發。

## 📊 監控和指標

程式沒有對外提供指標端點，以下是部署時值得自行觀察的項目，不是程式內建的指標。

### 系統指標
- CPU 使用率
- 記憶體使用量
- 網路連線數
- 活躍會話數

### 業務指標
- 會話建立率
- 回饋提交率
- 平均回應時間
- 錯誤率

### v2.4.3 新增指標
- 音效播放成功率
- 會話歷史儲存使用量
- 自訂音效上傳數量
- 輸入框高度調整頻率
- `session_history.json`、`ui_settings.json` 的檔案大小

### 監控工具整合
程式沒有 Prometheus 或其他監控工具的整合。

---

## 🔄 版本升級指南

### 升級到新版本

#### 1. 備份現有資料
```bash
# 介面設定（含提示詞、音效、自訂音效）與會話歷史都在這個資料夾
cp ~/.config/mcp-feedback-enhanced/ui_settings.json ~/.config/mcp-feedback-enhanced/ui_settings.json.backup
cp ~/.config/mcp-feedback-enhanced/session_history.json ~/.config/mcp-feedback-enhanced/session_history.json.backup
```

#### 2. 升級軟體
```bash
# uvx：MCP 設定的 args 使用 mcp-feedback-enhanced@latest 時，重啟 MCP 伺服器即會使用最新版

# 或使用 pip 升級
pip install --upgrade mcp-feedback-enhanced
```

#### 3. 驗證版本
```bash
uvx mcp-feedback-enhanced@latest version
```

#### 4. 設定遷移
不需要手動遷移。前端載入 `ui_settings.json` 時會與預設值合併，檔案裡沒有的設定鍵直接使用預設值，例如：

```json
{
    "audioNotificationEnabled": false,
    "audioNotificationVolume": 50,
    "selectedAudioId": "default-beep",
    "sessionHistoryRetentionHours": 72,
    "userMessagePrivacyLevel": "full",
    "combinedFeedbackTextHeight": 150
}
```

### 回滾指南

把 MCP 設定 `args` 的 `mcp-feedback-enhanced@latest` 改成固定版本（例如 `mcp-feedback-enhanced@2.8.0`），然後重啟 MCP 伺服器。不要釘到 2.6.0 或更早的版本（含未認證命令執行漏洞，見 [SECURITY.md](../../SECURITY.md)）。需要時再把備份的設定檔複製回去：

```bash
cp ~/.config/mcp-feedback-enhanced/ui_settings.json.backup ~/.config/mcp-feedback-enhanced/ui_settings.json
```
