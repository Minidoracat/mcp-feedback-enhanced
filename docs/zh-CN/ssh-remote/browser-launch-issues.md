# SSH Remote 环境浏览器启动问题解决方案

## 问题描述

在 SSH Remote 环境（如 Cursor SSH Remote、VS Code Remote SSH 等）中使用 MCP Feedback Enhanced 时，可能会遇到以下问题：

- 🚫 浏览器无法自动启动
- ❌ 显示「无法启动浏览器」错误
- 🔗 Web UI 无法在本地浏览器中打开

## 原因分析

SSH Remote 环境的限制：
1. **显示环境隔离**: 远程服务器没有图形界面环境
2. **网络隔离**: 远程端口无法直接在本地访问
3. **浏览器不存在**: 远程环境通常没有安装浏览器

## 解决方案

### 步骤一：设置主机与端口

请保持 `MCP_WEB_HOST` 的默认值 `127.0.0.1`，通过 **SSH 端口转发**从本地访问 Web UI。

> ⚠️ **不要**设置 `MCP_WEB_HOST=0.0.0.0`。v2.9.0 起 Web UI 需要每次启动时生成的 token，
> 但绑定 `0.0.0.0` 时 token 与会话内容都走明文 HTTP，能监听网络的人截到 token 后，
> 就能读取你的会话并提交反馈。SSH 端口转发能达到同样效果，又不会暴露服务。
> 详见 [SECURITY.md](../../../SECURITY.md)。

MCP Feedback Enhanced 默认使用端口 **8765**，您也可以自定义端口：

![设置端口](../images/ssh-remote-port-setting.png)

### 步骤二：等待 MCP 调用

**重要**：不要手动启动 Web UI，而是要等待 AI 模型调用 MCP 工具时自动启动。

当 AI 模型调用 `interactive_feedback` 工具时，系统会自动启动 Web UI。

### 步骤三：查看端口并连接

服务器每次自动打开浏览器，MCP Log 都会打印含 token 的 Web UI 网址，不需要开启 Debug 模式：成功时打印「已開啟瀏覽器：<网址>」，失败时打印「無法自動開啟瀏覽器，請手動開啟：<网址>」，例如 `http://127.0.0.1:8765/?token=…`。如果浏览器没有自动启动，或打开在你看不到的远程机器上，请用这个网址手动连接。

#### 方法一：查看端口转发
查看您的 SSH Remote 环境的端口转发设置，找到对应的本地端口：

![连接到 URL](../images/ssh-remote-connect-url.png)

#### 方法二：查看 MCP Log
在 IDE 中选择「输出」→「MCP Log」，可以看到 Web UI 的网址（含 `?token=` 部分），不需要开启 Debug 模式：

![Debug 模式查看端口](../images/ssh-remote-debug-port.png)

### 步骤四：在本地浏览器打开

1. 从 MCP Log 复制完整网址，包含 `?token=…`（例如 `http://127.0.0.1:8765/?token=…`）
2. 把 `127.0.0.1:8765` 换成端口转发的本地地址，通常是 `localhost:8765`；
   本地端口不必和远程相同（用 `ssh -L 9999:localhost:8765` 时改成 `localhost:9999`）
3. 在本地浏览器中粘贴并打开。之后 token 改存在 cookie，地址栏不再显示
4. 开始使用 Web UI 进行反馈

## 端口转发设置

### VS Code Remote SSH
1. 在 VS Code 中按 `Ctrl+Shift+P`
2. 输入 "Forward a Port"
3. 输入端口号（默认 8765）
4. 在本地浏览器打开 MCP Log 里的网址，把 `127.0.0.1:8765` 换成转发后的本地地址（例如 `http://localhost:8765/?token=…`）

### Cursor SSH Remote
1. 查看 Cursor 的端口转发设置
2. 手动添加端口转发规则（端口 8765）
3. 在本地浏览器打开 MCP Log 里的网址，把 `127.0.0.1:8765` 换成转发后的本地地址

## 重要提醒

### ⚠️ 不要手动启动
**请勿**手动执行 `uvx mcp-feedback-enhanced test --web` 等指令，这样无法与 MCP 系统整合。

### ✅ 正确流程
1. 等待 AI 模型调用 MCP 工具
2. 系统自动启动 Web UI
3. 查看端口转发与 MCP Log
4. 在本地浏览器中打开 MCP Log 里含 token 的网址，主机与端口换成转发后的本地地址

## 常见问题

### Q: 为什么在 SSH Remote 环境中无法自动打开浏览器？
A: SSH Remote 环境是无头环境（headless），没有图形界面，因此无法直接启动浏览器。需要通过端口转发在本地浏览器中访问。

### Q: 如何确认 Web UI 是否正常启动？
A: 查看 MCP Log。每次打开 Web UI 都会打印「已開啟瀏覽器：<网址>」或「無法自動開啟瀏覽器，請手動開啟：<网址>」，看到任一行就表示服务器在运行。

### Q: 端口被占用怎么办？
A: 在 MCP 设置中修改端口号，或者等待系统自动选择其他可用端口。

### Q: 找不到端口转发设置怎么办？
A: 查看您的 SSH Remote 工具文档，或从 MCP Log 复制网址（每次打开浏览器都会打印，不需要开启 Debug 模式）。

### Q: 看到「这个网址需要 token」的页面怎么办？
A: v2.9.0 起 Web UI 只接受服务器打开的网址，网址带有 MCP 服务器每次启动时生成的 token。书签、手动输入的 `http://localhost:8765`，以及 MCP 服务器重启前就打开着的标签页，都会看到这个页面。**解决方法**：
- 让 AI 再调用一次 `interactive_feedback`，在本地使用时会自动打开正确的网址
- 远程使用时，从 MCP Log 复制含 `?token=` 的网址，把主机与端口换成转发后的地址
- 确认浏览器允许 cookie：第一次打开后，token 会存在 cookie 里

### Q: 为什么没有接收到 MCP 新的反馈？
A: 可能是 WebSocket 连接有问题。**解决方法**：直接重新刷新浏览器页面，这会重新建立 WebSocket 连接。

### Q: 为什么没有调用出 MCP？
A: 请确认 MCP 工具状态为绿灯（表示正常运作）。**解决方法**：
- 检查 IDE 中的 MCP 工具状态指示灯
- 如果不是绿灯，尝试反复开关 MCP 工具
- 等待几秒钟让系统重新连接

### Q: 为什么 Augment 无法启动 MCP？
A: 有时候可能会有错误导致 MCP 工具没有显示绿灯状态。**解决方法**：
- 完全关闭并重新启动 VS Code 或 Cursor
- 重新打开项目
- 等待 MCP 工具重新加载并显示绿灯

## v2.3.0 改进

本版本针对 SSH Remote 环境的改进：
- ✅ 自动检测 SSH Remote 环境
- ✅ 在无法启动浏览器时提供清晰的指引
- ✅ 显示正确的访问 URL
- ✅ 改善错误提示和解决建议

## 相关资源

- [主要文档](../../README.zh-CN.md)
