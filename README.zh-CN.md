# MCP Feedback Enhanced（交互反馈 MCP）

**🌐 语言切换 / Language:** [English](README.md) | [繁體中文](README.zh-TW.md) | **简体中文**

[![PyPI 版本](https://img.shields.io/pypi/v/mcp-feedback-enhanced)](https://pypi.org/project/mcp-feedback-enhanced/)
[![PyPI 每月下载量](https://img.shields.io/pypi/dm/mcp-feedback-enhanced)](https://pypistats.org/packages/mcp-feedback-enhanced)
[![MIT 许可证](https://img.shields.io/github/license/Minidoracat/mcp-feedback-enhanced)](LICENSE)

MCP Feedback Enhanced 是一个 [MCP 服务器](https://modelcontextprotocol.io/)，让 AI 助手在长任务中暂停，等你确认下一步。当助手调用 `interactive_feedback` 时，你可以在 Web UI 中查看工作摘要，用文字或截图提供反馈，再让助手继续。

你可以直接在本地使用，在 WSL 中通过 Windows 浏览器操作，或通过 [SSH 端口转发](docs/zh-CN/ssh-remote/browser-launch-issues.md)连接远程主机。

> **请升级到 v2.9.0 或更高版本。** 旧版存在已知的安全问题。请使用服务器自动打开或在 MCP 日志中列出的完整网址，保留 `?token=…`。每次重启都会生成新的 token，请勿分享网址。如果使用自定义主机名，请将其加入 `MCP_WEB_ALLOWED_HOSTS`。详见 [SECURITY.md](SECURITY.md)。

## 🚀 快速开始

### 1. 试用 Web UI

如果尚未安装 `uv`，请先运行 `pip install uv`。无需配置 MCP 客户端即可运行以下命令预览界面，试用结束后按 `Ctrl+C` 停止：

```bash
uvx mcp-feedback-enhanced@latest test --web
```

### 2. 配置 MCP

将客户端的启动命令设为 `uvx mcp-feedback-enhanced@latest`。如果客户端使用 `mcpServers`，请在配置文件中添加以下内容：

```json
{
  "mcpServers": {
    "mcp-feedback-enhanced": {
      "command": "uvx",
      "args": ["mcp-feedback-enhanced@latest"]
    }
  }
}
```

### 3. 指定何时请你确认

例如，告诉助手：“修改文件前，先简要说明你的计划，调用 `interactive_feedback` 让我确认。”

**支持的客户端：** [Cursor](https://www.cursor.com) | [Cline](https://cline.bot) | [Windsurf](https://windsurf.com) | [Augment](https://www.augmentcode.com) | [Trae](https://www.trae.ai)

## 维护与版本记录

[Minidoracat](https://github.com/Minidoracat) 是此增强版的主要维护者，优先处理安全问题以及导致服务器无法使用的重大兼容性问题。**Web UI** 是主要维护的界面。桌面版**自 v2.8.0 起仅维护**，预计在 v3 移除。

[v2.9.2](https://github.com/Minidoracat/mcp-feedback-enhanced/releases/tag/v2.9.2)（2026-12-11）解决了两个等待反馈时常见的问题：

- 同一台服务器同时收到多个反馈请求时，后来的请求会排队，不再覆盖另一个对话正在等你回复的页面（[#142](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/142)）。
- 社区贡献者 @LyricalNanoha 的 [PR #276](https://github.com/Minidoracat/mcp-feedback-enhanced/pull/276) 加入了等待期间的进度通知，并允许你设置单次等待上限，以适应 Cursor 的超时限制。

这个工具让你在任务中途检查成果，**不是用来节省 Cursor 额度的**（[#115](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/115)、[#200](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/200)）。如果客户端原生的 Elicitation 或 MCP Apps 已能满足需求，直接使用即可。还有哪些场景无法处理，欢迎在[社区讨论 #235](https://github.com/Minidoracat/mcp-feedback-enhanced/discussions/235) 中分享。

[GitHub Releases](https://github.com/Minidoracat/mcp-feedback-enhanced/releases) · [完整更新记录](RELEASE_NOTES/CHANGELOG.zh-CN.md)

<details>
<summary>以往的安全与兼容性修复</summary>

- **v2.9.0 — DNS rebinding**（`GHSA-r627-jm6x-pj5r`）：恶意网页原本可以读取会话内容，绑定 `0.0.0.0` 时还能更改设置或代你提交反馈。服务器现在会检查 `Host`，并要求每次启动时生成的 token。
- **v2.6.1 — 未经验证即可执行命令**（[#219](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/219)）：原本可通过 WebSocket 执行任意程序，屏蔽列表无法阻止，自动执行也默认开启。现已完全移除命令执行功能。
- **v2.6.1 — 跨站 WebSocket 劫持**（`GHSA-cmr5-gpm3-79vf`、`GHSA-2wx7-r4rh-f663`）：服务器会在接受 `/ws` 连接前验证 `Origin`，以 HTTP 403 拒绝跨站连接。
- **v2.6.1 — 兼容性修复**：修复 Starlette 变更导致的 Web UI 错误（HTTP 500，见 [#213](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/213)、[#217](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/217)、[#221](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/221)、[#228](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/228)），并改用 `mcp.types.ImageContent` 修复图片序列化错误（[#154](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/154)）。

</details>

## 🌟 主要功能

### 📝 智能工作流程
- **提示词管理**：常用提示词的 CRUD 操作、使用统计、智能排序
- **自动定时提交**：1-86400 秒弹性计时器，支持暂停、恢复、取消，新增暂停/开始按钮控制
- **会话管理追踪**：本地文件存储、隐私控制、历史导出（支持 JSON、CSV、Markdown 格式）、即时统计、弹性超时设定
- **连接监控**：WebSocket 状态监控、自动重连、品质指示
- **AI 工作摘要 Markdown 显示**：支持丰富的 Markdown 语法渲染，包含标题、粗体、代码区块、列表、链接等格式，提升内容可读性

### 🎨 现代化体验
- **响应式设计**：适配不同屏幕尺寸，模块化 JavaScript 架构
- **音效通知**：内建多种音效、支持自定义音效上传、音量控制
- **系统通知**（v2.6.0）：重要事件（如自动提交、会话超时等）的系统级即时提醒
- **智能记忆**：输入框高度记忆、一键复制、设置持久化
- **多语言支持**：简体中文、英文、繁体中文，即时切换

### 🖼️ 图片与媒体
- **全格式支持**：PNG、JPG、JPEG、GIF、BMP、WebP
- **便捷上传**：拖拽文件、剪贴板粘贴（Ctrl+V）
- **无限制处理**：支持任意大小图片，自动智能处理

## 🌐 界面预览

### Web UI 界面（v2.5.0 - 支持桌面应用程序）

<div align="center">
  <img src="docs/zh-CN/images/web1.png" width="400" alt="Web UI 主界面 - 提示词管理与自动提交" />
</div>

<details>
<summary>📱 点击查看完整界面截图</summary>

<div align="center">
  <img src="docs/zh-CN/images/web2.jpeg" width="800" alt="Web UI 完整界面 - 会话管理与设置" />
</div>

</details>

*Web UI 界面 - 支持桌面应用程序和 Web 界面，提供提示词管理、自动提交、会话追踪等智能功能*

### 桌面应用程序界面（v2.5.0 新功能）

<div align="center">
  <img src="docs/zh-CN/images/desktop1.png" width="600" alt="桌面应用程序 - 原生跨平台桌面体验" />
</div>

*桌面应用程序 - 基于 Tauri 框架的原生跨平台桌面应用，支持 Windows、macOS、Linux，提供与 Web UI 完全相同的功能*

**快捷键支持**
- `Ctrl+Enter`（Windows/Linux）/ `Cmd+Enter`（macOS）：提交反馈（主键盘与数字键盘皆支持）
- `Ctrl+V`（Windows/Linux）/ `Cmd+V`（macOS）：直接粘贴剪贴板图片
- `Ctrl+I`（Windows/Linux）/ `Cmd+I`（macOS）：快速聚焦输入框 (感谢 @penn201500)

## ⚙️ 高级设置

### Web UI 配置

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
        "MCP_LANGUAGE": "zh-CN"
      },
      "autoApprove": ["interactive_feedback"]
    }
  }
}
```

### 桌面应用程序配置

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

> **⚠️ 桌面应用程序维护状态（v2.8.0 起）**
>
> 桌面应用程序进入 **maintenance-only**：不再新增功能（例如窗口置顶、常驻、提交后保留窗口），只修安全问题与「完全无法启动」的兼容性问题；预计于 v3 移除，届时会在发布说明标明最后一个含桌面 binary 的版本。理由：它只是加载 Web UI 的一层 Tauri 壳，却占了包八成体积、需要三平台 CI 与签名，而反馈的问题多是无法在 CI 重现的平台兼容性（杀毒误判、glibc、Gatekeeper、高 DPI、多显示器）。
>
> - **继续使用桌面模式**：设置 `MCP_DESKTOP_MODE=true`。如果要固定版本，请选择仍包含桌面应用程序的 v2.9.0 或更高版本。旧版不会收到后续安全修复（见 [SECURITY.md](SECURITY.md)）。如果桌面版无法启动，服务器会改用浏览器并将网址写入 stderr；重启 MCP 服务器后会再次尝试打开桌面版。
> - **改用 Web 模式**：移除 `MCP_DESKTOP_MODE` 即可，功能完全相同，提交后标签页会保留、下次调用自动更新内容。想要独立窗口，可在 Chrome／Edge 打开反馈页后选「安装为应用」——但这只是浏览器功能，不是桌面版的等价替代：后端仍由 MCP 调用启动、关掉应用窗口后下次调用会打开在普通浏览器标签页而非该窗口、端口改变时要重新安装、通知权限需重新授权；窗口置顶请用操作系统工具。

**配置文件示例**：
- 桌面模式：[examples/mcp-config-desktop.json](examples/mcp-config-desktop.json)
- Web 模式：[examples/mcp-config-web.json](examples/mcp-config-web.json)

### 环境变量
| 变量 | 用途 | 值 | 默认 |
|------|------|-----|------|
| `MCP_DEBUG` | 调试模式 | `true`/`false` | `false` |
| `MCP_WEB_HOST` | Web UI 主机绑定 | IP 地址或主机名 | `127.0.0.1` |
| `MCP_WEB_ALLOWED_HOSTS` | 请求的 Host header 额外允许的主机名；`localhost`、任何 IP 地址与 `MCP_WEB_HOST` 的值始终允许，其他名称返回 400 | 逗号分隔的主机名，不含端口、不区分大小写、不支持通配符 | 未设置 |
| `MCP_WEB_PORT` | Web UI 端口（`0` 表示由系统分配可用端口，每次启动可能不同） | `0`、`1024-65535` | `8765` |
| `MCP_DESKTOP_MODE` | 桌面应用程序模式 | `true`/`false` | `false` |
| `MCP_LANGUAGE` | 强制指定网页界面语言（也用于返回给 AI 的错误信息） | `zh-TW`/`zh-CN`/`en` | 未设置 |
| `MCP_MAX_FEEDBACK_TIMEOUT` | 单次 `interactive_feedback` 等待的上限（秒），更大的 `timeout` 会被限制到这个值。Cursor 对单次工具调用有 3600 秒的硬上限，使用 Cursor 可设为 `3300` | `60` 以上 | `86400` |
| `MCP_HEARTBEAT_INTERVAL` | 等待期间发送 MCP 进度通知的间隔（秒），避免 Cursor 等客户端触发 idle timeout；调用结束或超过 3300 秒后停止。`0` 表示关闭 | `0` 或正整数 | `30` |
| `MCP_FEEDBACK_RENEW_ON_EXPIRY` | 等满一轮等待窗口仍无响应时，请 AI 再次调用工具，而不是结束任务；与 `MCP_MAX_FEEDBACK_TIMEOUT` 搭配使用 | `true`/`false` | `false` |

**`MCP_WEB_HOST` 说明**：
- `127.0.0.1`（默认）：仅本地访问，**建议保持此设置**
- `0.0.0.0`：绑定所有网络接口。⚠️ **不建议**：v2.9.0 起 Web UI 需要服务器打开的网址里的 token，但 token 与整个会话都走明文 HTTP，能监听网络的人都截得到。远程开发请改用 SSH 端口转发（见常见问题）。

**`MCP_LANGUAGE` 说明**：
- 只接受 `zh-TW`（繁体中文）、`zh-CN`（简体中文）、`en`（英文）这三个值，前后空格会忽略；其他值（例如 `ja`、`EN`、`zh_TW` 或空字符串）一律忽略，视同未设置
- 网页界面语言（反馈页与等待页相同）：
  1. `MCP_LANGUAGE`：打开页面就是指定的语言。语言菜单仍可切换，但只在当前页面有效，不会保存，刷新或重新打开页面就回到 `MCP_LANGUAGE`；设置期间不读也不改 `ui_settings.json` 里保存的语言
  2. 在界面中保存的语言（`~/.config/mcp-feedback-enhanced/ui_settings.json` 的 `language`）
  3. 浏览器语言
  4. 繁体中文（`zh-TW`）

  未设置 `MCP_LANGUAGE` 时，在界面切换语言会保存到 `ui_settings.json`。
- 返回给 AI 的错误信息语言：
  1. `MCP_LANGUAGE`
  2. 系统环境变量（`LANG`、`LC_ALL`、`LC_MESSAGES`、`LANGUAGE`）
  3. 系统 locale
  4. 繁体中文（`zh-TW`）

  在网页界面选择的语言不影响错误信息。

### 测试选项
```bash
# 版本查询
uvx mcp-feedback-enhanced@latest version       # 检查版本

# 界面测试
uvx mcp-feedback-enhanced@latest test --web    # 测试 Web UI (自动持续运行)
uvx mcp-feedback-enhanced@latest test --desktop # 测试桌面应用程序 (v2.5.0 新功能)

# 调试模式（test 子命令会自动设置 MCP_DEBUG=true，调试日志写到 stderr）
uvx mcp-feedback-enhanced@latest test --web

# 指定语言测试（语言菜单切换只在当前页面有效，不会保存）
MCP_LANGUAGE=en uvx mcp-feedback-enhanced@latest test --web    # 强制使用英文界面
MCP_LANGUAGE=zh-TW uvx mcp-feedback-enhanced@latest test --web  # 强制使用繁体中文
MCP_LANGUAGE=zh-CN uvx mcp-feedback-enhanced@latest test --web  # 强制使用简体中文
```

### 开发者安装
```bash
git clone https://github.com/Minidoracat/mcp-feedback-enhanced.git
cd mcp-feedback-enhanced
uv sync
```

**本地测试方式**
```bash
# 功能测试
make test-web                                            # Web UI 测试 (持续运行)
make test-desktop-func                                   # 桌面应用功能测试

# 或直接使用指令
uv run python -m mcp_feedback_enhanced test --web       # 使用项目 .venv 测试 Web UI (持续运行)
uvx --no-cache --with-editable . mcp-feedback-enhanced test --web   # Web UI 测试 (持续运行)
uvx --no-cache --with-editable . mcp-feedback-enhanced test --desktop # 桌面应用测试

# 桌面应用构建 (v2.5.0 新功能)
make build-desktop                                       # 构建桌面应用 (debug 模式)
make build-desktop-release                               # 构建桌面应用 (release 模式)
make test-desktop                                        # 测试桌面应用
make clean-desktop                                       # 清理桌面构建产物

# 单元测试
make test                                                # 运行所有单元测试
make test-fast                                          # 快速测试 (跳过慢速测试)
make test-cov                                           # 测试并生成覆盖率报告

# 代码质量检查
make check                                              # 完整代码质量检查
make quick-check                                        # 快速检查并自动修复
```

**测试说明**
- **功能测试**：测试 MCP 工具的完整功能流程
- **单元测试**：测试各个模块的独立功能
- **覆盖率测试**：生成 HTML 覆盖率报告到 `htmlcov/` 目录
- **质量检查**：包含 linting、格式化、类型检查

## 🐛 常见问题

### 🌐 SSH Remote 环境问题
**Q: SSH Remote 环境下浏览器无法启动或无法访问**
A: **建议使用 SSH 端口转发**（安全，不暴露服务）：

1. 使用默认配置（`MCP_WEB_HOST`: `127.0.0.1`）
2. 等 AI 调用 `interactive_feedback`。MCP 日志会列出含 token 的网址（不需要 `MCP_DEBUG`），例如 `http://127.0.0.1:8765/?token=…`。
3. 转发网址中的端口。如果默认的 `8765` 已被占用，服务器会改用其他端口。本地端口不必和远程相同。
   - **VS Code Remote SSH**：按 `Ctrl+Shift+P` → “Forward a Port” → 输入远程端口。
   - **Cursor SSH Remote**：手动为该端口添加转发规则。
4. 复制整段网址，把 `127.0.0.1:8765` 换成你转发后的本地地址（例如 `localhost:8765`；用 `ssh -L 9999:localhost:8765` 时是 `localhost:9999`），在本地浏览器打开。网址一定要带 token：只打开 `http://localhost:8765` 会看到「这个网址需要 token」的说明页。

> ⚠️ 旧版 README 曾建议设置 `MCP_WEB_HOST=0.0.0.0` 直接对外开放。**仍然不建议**：
> token 与会话内容都走明文 HTTP，网络路径上的人截到 token 后就能读取你的会话并提交反馈。

详细解决方案请参考：[SSH Remote 环境使用指南](docs/zh-CN/ssh-remote/browser-launch-issues.md)

**Q: 为什么没有接收到 MCP 新的反馈？**
A: 可能是 WebSocket 连接问题。**解决方法**：直接重新刷新浏览器页面。

**Q: 为什么没有调用出 MCP？**
A: 请确认 MCP 工具状态为绿灯。**解决方法**：反复开关 MCP 工具，等待几秒让系统重新连接。

**Q: Augment 无法启动 MCP**
A: **解决方法**：完全关闭并重新启动 VS Code 或 Cursor，重新打开项目。

### 🔧 一般问题
**Q: 如何启用桌面版？**
在 [MCP 配置文件](examples/mcp-config-desktop.json)中设置 `MCP_DESKTOP_MODE=true`。旧的 PyQt6 界面已于 v2.4.0 移除，请勿为此降级，旧版存在[已知的安全问题](SECURITY.md)。

**Q: 出现 "Unexpected token 'D'" 错误**
A: 调试输出干扰。设置 `MCP_DEBUG=false` 或移除该环境变量。

**Q: 中文字符乱码**
A: 已在 v2.0.3 修复。请运行 `uvx mcp-feedback-enhanced@latest` 更新。

**Q: 图片上传失败**
A: 检查文件格式（PNG/JPG/JPEG/GIF/BMP/WebP）。系统支持任意大小的图片文件。

**Q: Web UI 无法启动**
A: 检查防火墙设置或尝试使用不同的端口。

**Q: UV Cache 占用过多磁盘空间**
A: 由于频繁使用 `uvx` 命令，cache 可能会累积到数十 GB。建议定期清理：
```bash
# 查看 cache 大小和详细信息
python scripts/cleanup_cache.py --size

# 预览清理内容（不实际清理）
python scripts/cleanup_cache.py --dry-run

# 执行标准清理
python scripts/cleanup_cache.py --clean

# 强制清理（会尝试关闭相关程序，解决 Windows 文件占用问题）
python scripts/cleanup_cache.py --force

# 或直接使用 uv 命令
uv cache clean
```
详细说明请参考：[Cache 管理指南](docs/zh-CN/cache-management.md)

**Q: AI 模型无法解析图片**
A: 各种 AI 模型（包括 Gemini Pro 2.5、Claude 等）在图片解析上可能存在不稳定性，表现为有时能正确识别、有时无法解析上传的图片内容。这是 AI 视觉理解技术的已知限制。建议：
1. 确保图片质量良好（高对比度、清晰文字）
2. 多尝试几次上传，通常重试可以成功
3. 如持续无法解析，可尝试调整图片大小或格式

## 🙏 致谢

### 🌟 支持原作者
**Fábio Ferreira** - [X @fabiomlferreira](https://x.com/fabiomlferreira)
**原始项目：** [noopstudios/interactive-feedback-mcp](https://github.com/noopstudios/interactive-feedback-mcp)

如果您觉得有用，请：
- ⭐ [为原项目按星星](https://github.com/noopstudios/interactive-feedback-mcp)
- 📱 [关注原作者](https://x.com/fabiomlferreira)

### 设计灵感
**sanshao85** - [mcp-feedback-collector](https://github.com/sanshao85/mcp-feedback-collector)

### 贡献者
**penn201500** - [GitHub @penn201500](https://github.com/penn201500)
- 🎯 自动聚焦输入框功能 ([PR #39](https://github.com/Minidoracat/mcp-feedback-enhanced/pull/39))

**leo108** - [GitHub @leo108](https://github.com/leo108)
- 🌐 SSH 远程开发支持 (`MCP_WEB_HOST` 环境变量) ([PR #113](https://github.com/Minidoracat/mcp-feedback-enhanced/pull/113))

**Alsan** - [GitHub @Alsan](https://github.com/Alsan)
- 🍎 macOS PyO3 编译配置支持 ([PR #93](https://github.com/Minidoracat/mcp-feedback-enhanced/pull/93))

**fireinice** - [GitHub @fireinice](https://github.com/fireinice)
- 📝 工具文档优化 (LLM 指令移至 docstring) ([PR #105](https://github.com/Minidoracat/mcp-feedback-enhanced/pull/105))

### 社群支援
- **Discord：** [https://discord.gg/Gur2V67](https://discord.gg/Gur2V67)
- **Issues：** [GitHub Issues](https://github.com/Minidoracat/mcp-feedback-enhanced/issues)

## ☕ 支持开发

MCP Feedback Enhanced 免费且开源。如果它帮你节省了时间，欢迎在 Ko-fi 支持开发：

[![在 Ko-fi 支持我](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/minidoracat)

## 📄 授权

MIT 授权条款 - 详见 [LICENSE](LICENSE) 档案。本项目基于 Fábio Ferreira 的 [interactive-feedback-mcp](https://github.com/noopstudios/interactive-feedback-mcp)，部分内容为 Minidoracat 的修改与增强。

## 📈 Star History

[![Star History Chart](https://api.star-history.com/svg?repos=Minidoracat/mcp-feedback-enhanced&type=Date)](https://star-history.com/#Minidoracat/mcp-feedback-enhanced&Date)

---
**🌟 欢迎 Star 并分享给更多开发者！**
