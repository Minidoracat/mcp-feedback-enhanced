# SSH Remote 環境瀏覽器啟動問題解決方案

## 問題描述

在 SSH Remote 環境（如 Cursor SSH Remote、VS Code Remote SSH 、WSL 等）中使用 MCP Feedback Enhanced 時，可能會遇到以下問題：

- 🚫 瀏覽器無法自動啟動
- ❌ 顯示「無法啟動瀏覽器」錯誤
- 🔗 Web UI 無法在本機瀏覽器中開啟

## 原因分析

SSH Remote 環境的限制：
1. **顯示環境隔離**: 遠端伺服器沒有圖形介面環境
2. **網路隔離**: 遠端連接埠無法直接在本機存取
3. **瀏覽器不存在**: 遠端環境通常沒有安裝瀏覽器

## 解決方案

### 步驟一：設定主機與連接埠

請維持 `MCP_WEB_HOST` 的預設值 `127.0.0.1`，透過 **SSH 連接埠轉送**從本機存取 Web UI。

> ⚠️ **不要**設定 `MCP_WEB_HOST=0.0.0.0`。v2.9.0 起 Web UI 需要每次啟動時產生的 token，
> 但綁 `0.0.0.0` 時 token 與會話內容都走明文 HTTP，能監看網路的人截到 token 後，
> 就能讀取你的會話並提交回饋。SSH 連接埠轉送能達到同樣效果，又不會暴露服務。
> 詳見 [SECURITY.md](../../../SECURITY.md)。

MCP Feedback Enhanced 預設使用連接埠 **8765**，您也可以自訂連接埠：

![設定連接埠](../images/ssh-remote-port-setting.png)

### 步驟二：等待 MCP 呼叫

**重要**：不要手動啟動 Web UI，而是要等待 AI 模型呼叫 MCP 工具時自動啟動。

當 AI 模型呼叫 `interactive_feedback` 工具時，系統會自動啟動 Web UI。

### 步驟三：查看連接埠並連線

伺服器每次自動開啟瀏覽器，MCP Log 都會印出含 token 的 Web UI 網址，不需要開 Debug 模式：成功時印「已開啟瀏覽器：<網址>」，失敗時印「無法自動開啟瀏覽器，請手動開啟：<網址>」，例如 `http://127.0.0.1:8765/?token=…`。如果瀏覽器沒有自動啟動，或開在你看不到的遠端機器上，請用這個網址手動連線。

#### 方法一：查看連接埠轉送
查看您的 SSH Remote 環境的連接埠轉送設定，找到對應的本機連接埠：

![連線到 URL](../images/ssh-remote-connect-url.png)

#### 方法二：查看 MCP Log
在 IDE 中選擇「輸出」→「MCP Log」，可以看到 Web UI 的網址（含 `?token=` 部分），不需要開 Debug 模式：

![Debug 模式查看連接埠](../images/ssh-remote-debug-port.png)

### 步驟四：在本機瀏覽器開啟

1. 從 MCP Log 複製完整網址，包含 `?token=…`（例如 `http://127.0.0.1:8765/?token=…`）
2. 把 `127.0.0.1:8765` 換成連接埠轉送的本機位址，通常是 `localhost:8765`；
   本機連接埠不必和遠端相同（用 `ssh -L 9999:localhost:8765` 時改成 `localhost:9999`）
3. 在本機瀏覽器中貼上並開啟。之後 token 改存在 cookie，網址列不再顯示
4. 開始使用 Web UI 進行回饋

## 連接埠轉送設定

### VS Code Remote SSH
1. 在 VS Code 中按 `Ctrl+Shift+P`
2. 輸入 "Forward a Port"
3. 輸入連接埠號碼（預設 8765）
4. 在本機瀏覽器開啟 MCP Log 裡的網址，把 `127.0.0.1:8765` 換成轉送後的本機位址（例如 `http://localhost:8765/?token=…`）

### Cursor SSH Remote
1. 查看 Cursor 的連接埠轉送設定
2. 手動加入連接埠轉送規則（連接埠 8765）
3. 在本機瀏覽器開啟 MCP Log 裡的網址，把 `127.0.0.1:8765` 換成轉送後的本機位址

## 重要提醒

### ⚠️ 不要手動啟動
**請勿**手動執行 `uvx mcp-feedback-enhanced test --web` 等指令，這樣無法與 MCP 系統整合。

### ✅ 正確流程
1. 等待 AI 模型呼叫 MCP 工具
2. 系統自動啟動 Web UI
3. 查看連接埠轉送與 MCP Log
4. 在本機瀏覽器中開啟 MCP Log 裡含 token 的網址，主機與連接埠換成轉送後的本機位址

## 常見問題

### Q: 為什麼在 SSH Remote 環境中無法自動開啟瀏覽器？
A: SSH Remote 環境是無頭環境（headless），沒有圖形介面，因此無法直接啟動瀏覽器。需要透過連接埠轉送在本機瀏覽器中存取。

### Q: 如何確認 Web UI 是否正常啟動？
A: 查看 MCP Log。每次開啟 Web UI 都會印出「已開啟瀏覽器：<網址>」或「無法自動開啟瀏覽器，請手動開啟：<網址>」，看到任一行就表示伺服器在執行。

### Q: 連接埠被佔用怎麼辦？
A: 在 MCP 設定中修改連接埠號碼，或者等待系統自動選擇其他可用連接埠。

### Q: 找不到連接埠轉送設定怎麼辦？
A: 查看您的 SSH Remote 工具文件，或從 MCP Log 複製網址（每次開啟瀏覽器都會印出，不需要開 Debug 模式）。

### Q: 看到「這個網址需要 token」的頁面怎麼辦？
A: v2.9.0 起 Web UI 只接受伺服器開啟的網址，網址帶有 MCP 伺服器每次啟動時產生的 token。書籤、手動輸入的 `http://localhost:8765`，以及 MCP 伺服器重啟前就開著的分頁，都會看到這個頁面。**解決方法**：
- 請 AI 再呼叫一次 `interactive_feedback`，在本機使用時會自動開啟正確的網址
- 遠端使用時，從 MCP Log 複製含 `?token=` 的網址，把主機與連接埠換成轉送後的位址
- 確認瀏覽器允許 cookie：第一次開啟後，token 會存在 cookie 裡

### Q: 為什麼沒有接收到 MCP 新的回饋？
A: 可能是 WebSocket 連線有問題。**解決方法**：直接重新整理瀏覽器頁面，這會重新建立 WebSocket 連線。

### Q: 為什麼沒有呼叫出 MCP？
A: 請確認 MCP 工具狀態為綠燈（表示正常運作）。**解決方法**：
- 檢查 IDE 中的 MCP 工具狀態指示燈
- 如果不是綠燈，嘗試反覆開關 MCP 工具
- 等待幾秒鐘讓系統重新連線

### Q: 為什麼 Augment 無法啟動 MCP？
A: 有時候可能會有錯誤導致 MCP 工具沒有顯示綠燈狀態。**解決方法**：
- 完全關閉並重新啟動 VS Code 或 Cursor
- 重新開啟專案
- 等待 MCP 工具重新載入並顯示綠燈
