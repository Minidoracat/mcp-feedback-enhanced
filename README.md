# MCP Feedback Enhanced

**🌐 Language / 語言切換:** **English** | [繁體中文](README.zh-TW.md) | [简体中文](README.zh-CN.md)

[![PyPI version](https://img.shields.io/pypi/v/mcp-feedback-enhanced)](https://pypi.org/project/mcp-feedback-enhanced/)
[![Monthly PyPI downloads](https://img.shields.io/pypi/dm/mcp-feedback-enhanced)](https://pypistats.org/packages/mcp-feedback-enhanced)
[![MIT license](https://img.shields.io/github/license/Minidoracat/mcp-feedback-enhanced)](LICENSE)

MCP Feedback Enhanced is an [MCP server](https://modelcontextprotocol.io/) that lets your AI assistant pause for feedback during a long task. When the assistant calls `interactive_feedback`, you can review its summary in the Web UI and reply with text or a screenshot before it continues.

Use it locally, in WSL with your Windows browser, or on a remote machine via [SSH port forwarding](docs/en/ssh-remote/browser-launch-issues.md).

> **Upgrade to v2.9.0 or later.** Earlier versions have known security issues. Open the full URL the server launches or prints in the MCP log, including `?token=…`. The token changes on restart. Keep the URL private. If you use a custom hostname, add it to `MCP_WEB_ALLOWED_HOSTS`. See [SECURITY.md](SECURITY.md).

## 🚀 Quick Start

### 1. Try the Web UI

If you don't have `uv`, install it with `pip install uv`. Run this preview without an MCP client, then press `Ctrl+C` to stop it:

```bash
uvx mcp-feedback-enhanced@latest test --web
```

### 2. Configure MCP

Set your client to run `uvx mcp-feedback-enhanced@latest`. For clients that use `mcpServers`, add this entry to your configuration:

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

### 3. Ask for feedback at a specific point

For example, ask your assistant: “Before editing any files, summarize your plan and call `interactive_feedback` so I can review it.”

**Supported clients:** [Cursor](https://www.cursor.com) | [Cline](https://cline.bot) | [Windsurf](https://windsurf.com) | [Augment](https://www.augmentcode.com) | [Trae](https://www.trae.ai)

## Maintenance and releases

[Minidoracat](https://github.com/Minidoracat) is the primary maintainer of this enhanced fork. Security fixes and compatibility issues that prevent the server from working take priority. The **Web UI** is the primary interface. The desktop app has been **maintenance-only since v2.8.0** and is scheduled for removal in v3.

In [v2.9.2](https://github.com/Minidoracat/mcp-feedback-enhanced/releases/tag/v2.9.2) (2026-12-11):

- Concurrent feedback requests on the same server now queue instead of replacing another conversation's pending request ([#142](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/142)).
- [Community PR #276](https://github.com/Minidoracat/mcp-feedback-enhanced/pull/276) by @LyricalNanoha added progress notifications and a configurable limit per wait to work with Cursor's timeouts.

This tool is for reviewing work, **not for saving Cursor quota** ([#115](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/115), [#200](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/200)). If your client's native Elicitation or MCP Apps support already meets your needs, use it. Share any gaps in [discussion #235](https://github.com/Minidoracat/mcp-feedback-enhanced/discussions/235).

[GitHub Releases](https://github.com/Minidoracat/mcp-feedback-enhanced/releases) · [Full changelog](RELEASE_NOTES/CHANGELOG.en.md)

<details>
<summary>Earlier security and compatibility fixes</summary>

- **v2.9.0 — DNS rebinding** (`GHSA-r627-jm6x-pj5r`): a malicious page could read sessions and, on a `0.0.0.0` bind, change settings or submit feedback on your behalf. The server now checks `Host` and requires a token generated at startup.
- **v2.6.1 — Unauthenticated command execution** ([#219](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/219)): the WebSocket could run arbitrary programs. The blocklist was ineffective and automatic execution was on by default. Command execution was removed entirely.
- **v2.6.1 — Cross-site WebSocket hijacking** (`GHSA-cmr5-gpm3-79vf`, `GHSA-2wx7-r4rh-f663`): the server now checks `Origin` before accepting `/ws` connections and rejects cross-site attempts with HTTP 403.
- **v2.6.1 — Compatibility:** fixed Web UI errors (HTTP 500) after a Starlette change ([#213](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/213), [#217](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/217), [#221](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/221), [#228](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/228)) and fixed image serialization with `mcp.types.ImageContent` ([#154](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/154)).

</details>

## 🌟 Key Features

### 📝 Smart Workflow
- **Prompt Management**: CRUD operations for common prompts, usage statistics, intelligent sorting
- **Auto-Timed Submit**: 1-86400 second flexible timer, supports pause, resume, cancel with new pause/resume button controls
- **Session Management & Tracking**: Local file storage, privacy controls, history export (supports JSON, CSV, Markdown formats), real-time statistics, flexible timeout settings
- **Connection Monitoring**: WebSocket status monitoring, auto-reconnection, quality indicators
- **AI Work Summary Markdown Display**: Support for rich Markdown syntax rendering including headers, bold text, code blocks, lists, links and other formats for enhanced content readability

### 🎨 Modern Experience
- **Responsive Design**: Adapts to different screen sizes, modular JavaScript architecture
- **Audio Notifications**: Built-in multiple sound effects, custom audio upload support, volume control
- **System Notifications** (v2.6.0): System-level real-time alerts for important events (like auto-commit, session timeout)
- **Smart Memory**: Input box height memory, one-click copy, persistent settings
- **Multi-language Support**: Traditional Chinese, English, Simplified Chinese, instant switching

### 🖼️ Images & Media
- **Full Format Support**: PNG, JPG, JPEG, GIF, BMP, WebP
- **Convenient Upload**: Drag & drop files, clipboard paste (Ctrl+V)
- **Unlimited Processing**: Support for any size images, automatic intelligent processing

## 🌐 Interface Preview

### Web UI Interface (v2.5.0 - Desktop Application Support)

<div align="center">
  <img src="docs/en/images/web1.png" width="400" alt="Web UI Main Interface - Prompt Management & Auto Submit" />
</div>

<details>
<summary>📱 Click to view complete interface screenshots</summary>

<div align="center">
  <img src="docs/en/images/web2.jpeg" width="800" alt="Web UI Complete Interface - Session Management & Settings" />
</div>

</details>

*Web UI Interface - Supports desktop application and Web interface, providing prompt management, auto-submit, session tracking and other smart features*

### Desktop Application Interface (v2.5.0 New Feature)

<div align="center">
  <img src="docs/en/images/desktop1.png" width="600" alt="Desktop Application - Native Cross-platform Desktop Experience" />
</div>

*Desktop Application - Native cross-platform desktop application based on Tauri framework, supporting Windows, macOS, Linux with exactly the same functionality as Web UI*

**Shortcut Support**
- `Ctrl+Enter`（Windows/Linux）/ `Cmd+Enter`（macOS）：Submit feedback (both main keyboard and numeric keypad supported)
- `Ctrl+V`（Windows/Linux）/ `Cmd+V`（macOS）：Direct paste clipboard images
- `Ctrl+I`（Windows/Linux）/ `Cmd+I`（macOS）：Quick focus input box (Thanks @penn201500)

## ⚙️ Advanced Settings

### Web UI configuration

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
        "MCP_LANGUAGE": "en"
      },
      "autoApprove": ["interactive_feedback"]
    }
  }
}
```

### Desktop application configuration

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

> **⚠️ Desktop application maintenance status (since v2.8.0)**
>
> The desktop application is **maintenance-only**: no new features (always-on-top, staying resident, keeping the window after submit), only security fixes and "cannot launch at all" compatibility fixes; it is scheduled for removal in v3, and the release notes will name the last version that still ships the desktop binaries. Why: it is a thin Tauri shell around the Web UI, yet it accounts for ~80% of the package size, needs three-platform CI plus code signing, and most reported issues are platform-compatibility problems that cannot be reproduced in CI (antivirus false positives, glibc, Gatekeeper, high DPI, multi-monitor).
>
> - **To keep using desktop mode**: set `MCP_DESKTOP_MODE=true`. If you pin a version, choose one that still includes the desktop app and is at least v2.9.0. Older releases do not receive security fixes (see [SECURITY.md](SECURITY.md)). If the desktop shell cannot start, the server opens the browser instead and prints the URL to stderr. Restarting the MCP server retries the desktop shell.
> - **To switch to web mode**: remove `MCP_DESKTOP_MODE`. The functionality is identical, the tab stays open after submit and refreshes on the next call. If you want a standalone window, open the feedback page in Chrome/Edge and choose "Install as app" — but that is a browser feature, not an equivalent of the desktop shell: the backend is still started by the MCP call, once the app window is closed the next call opens a normal browser tab rather than the app window, the app must be reinstalled if the port changes, and notification permission must be granted again; use an OS-level tool for always-on-top.

**Configuration File Examples**:
- Desktop Mode: [examples/mcp-config-desktop.json](examples/mcp-config-desktop.json)
- Web Mode: [examples/mcp-config-web.json](examples/mcp-config-web.json)

### Environment Variables
| Variable | Purpose | Values | Default |
|----------|---------|--------|---------|
| `MCP_DEBUG` | Debug mode | `true`/`false` | `false` |
| `MCP_WEB_HOST` | Web UI host binding | IP address or hostname | `127.0.0.1` |
| `MCP_WEB_ALLOWED_HOSTS` | Extra host names accepted in the request's `Host` header; `localhost`, any IP address and the value of `MCP_WEB_HOST` are always accepted, anything else gets 400 | Comma-separated host names, no port, case-insensitive, no wildcards | Not set |
| `MCP_WEB_PORT` | Web UI port (`0` lets the OS pick a free port, which can change on every start) | `0`, `1024-65535` | `8765` |
| `MCP_DESKTOP_MODE` | Desktop application mode | `true`/`false` | `false` |
| `MCP_LANGUAGE` | Force the Web UI language (also used for error messages returned to the AI) | `zh-TW`/`zh-CN`/`en` | Not set |
| `MCP_MAX_FEEDBACK_TIMEOUT` | Upper bound (seconds) of one `interactive_feedback` wait; larger `timeout` values are clamped. Cursor aborts any single tool call after 3600 s, so Cursor users can set `3300` | `60`+ | `86400` |
| `MCP_HEARTBEAT_INTERVAL` | Seconds between MCP progress notifications while waiting (keeps clients such as Cursor from hitting their idle timeout; stops after 3300 s or when the call ends). `0` disables | `0` or a positive integer | `30` |
| `MCP_FEEDBACK_RENEW_ON_EXPIRY` | When a full wait window expires, tell the AI to call the tool again instead of finishing the task. Use together with `MCP_MAX_FEEDBACK_TIMEOUT` | `true`/`false` | `false` |

**`MCP_WEB_HOST` Explanation**:
- `127.0.0.1` (default): Local access only — **keep this setting**
- `0.0.0.0`: Binds all interfaces. ⚠️ **Not recommended**: since v2.9.0 the Web UI needs the token in the URL the server opens, but the token and the whole session travel over plain HTTP, so anyone who can watch the network can capture them. Use SSH port forwarding instead (see Common Issues).

**`MCP_LANGUAGE` Explanation**:
- Accepted values are exactly `zh-TW` (Traditional Chinese), `zh-CN` (Simplified Chinese) and `en` (English); surrounding spaces are ignored. Any other value (such as `ja`, `EN`, `zh_TW` or an empty string) is ignored and treated as not set
- Web UI language (feedback page and waiting page):
  1. `MCP_LANGUAGE`: the page opens in this language. The language picker still works, but only for the current page — the choice is not saved, and refreshing or reopening the page goes back to `MCP_LANGUAGE`. While it is set, the language saved in `ui_settings.json` is neither used nor changed
  2. Language saved from the UI (`language` in `~/.config/mcp-feedback-enhanced/ui_settings.json`)
  3. Browser language
  4. Traditional Chinese (`zh-TW`)

  Without `MCP_LANGUAGE`, switching the language in the UI is saved to `ui_settings.json`.
- Language of error messages returned to the AI:
  1. `MCP_LANGUAGE`
  2. System environment variables (`LANG`, `LC_ALL`, `LC_MESSAGES`, `LANGUAGE`)
  3. System locale
  4. Traditional Chinese (`zh-TW`)

  The language picked in the Web UI does not affect error messages.

### Testing Options
```bash
# Version check
uvx mcp-feedback-enhanced@latest version       # Check version

# Interface testing
uvx mcp-feedback-enhanced@latest test --web    # Test Web UI (auto continuous running)
uvx mcp-feedback-enhanced@latest test --desktop # Test desktop application (v2.5.0 new feature)

# Debug mode (the test subcommand sets MCP_DEBUG=true itself; debug logs go to stderr)
uvx mcp-feedback-enhanced@latest test --web

# Specify language for testing (the language picker only applies to the current page and is not saved)
MCP_LANGUAGE=en uvx mcp-feedback-enhanced@latest test --web    # Force English interface
MCP_LANGUAGE=zh-TW uvx mcp-feedback-enhanced@latest test --web  # Force Traditional Chinese
MCP_LANGUAGE=zh-CN uvx mcp-feedback-enhanced@latest test --web  # Force Simplified Chinese
```

### Developer Installation
```bash
git clone https://github.com/Minidoracat/mcp-feedback-enhanced.git
cd mcp-feedback-enhanced
uv sync
```

**Local Testing Methods**
```bash
# Functional testing
make test-web                                            # Web UI testing (continuous running)
make test-desktop-func                                   # Desktop application functional testing

# Or use direct commands
uv run python -m mcp_feedback_enhanced test --web       # Web UI testing with the project .venv (continuous running)
uvx --no-cache --with-editable . mcp-feedback-enhanced test --web   # Web UI testing (continuous running)
uvx --no-cache --with-editable . mcp-feedback-enhanced test --desktop # Desktop application testing

# Desktop application build (v2.5.0 new feature)
make build-desktop                                       # Build desktop application (debug mode)
make build-desktop-release                               # Build desktop application (release mode)
make test-desktop                                        # Test desktop application
make clean-desktop                                       # Clean desktop build artifacts

# Unit testing
make test                                                # Run all unit tests
make test-fast                                          # Fast testing (skip slow tests)
make test-cov                                           # Test and generate coverage report

# Code quality checks
make check                                              # Complete code quality check
make quick-check                                        # Quick check and auto-fix
```

**Testing Descriptions**
- **Functional Testing**: Test complete MCP tool functionality workflow
- **Unit Testing**: Test individual module functionality
- **Coverage Testing**: Generate HTML coverage report to `htmlcov/` directory
- **Quality Checks**: Include linting, formatting, type checking

## 🐛 Common Issues

### 🌐 SSH Remote Environment Issues
**Q: Browser cannot launch or access in SSH Remote environment**
A: **Use SSH port forwarding** (secure, nothing exposed):

1. Use default configuration (`MCP_WEB_HOST`: `127.0.0.1`)
2. Wait for the AI to call `interactive_feedback`. The MCP log prints the URL with its token (no `MCP_DEBUG` needed), for example `http://127.0.0.1:8765/?token=…`.
3. Forward the port in that URL. If the default port `8765` is busy, the server selects another port. The local port need not match.
   - **VS Code Remote SSH**: Press `Ctrl+Shift+P` → "Forward a Port" → enter the remote port.
   - **Cursor SSH Remote**: Manually add a forwarding rule for that port.
4. Copy that whole URL, replace `127.0.0.1:8765` with your forwarded local address (e.g. `localhost:8765`, or `localhost:9999` after `ssh -L 9999:localhost:8765`), and open it in your local browser. The token is required: plain `http://localhost:8765` shows a "This address needs a token" page.

> ⚠️ Older READMEs recommended `MCP_WEB_HOST=0.0.0.0` to expose the service directly. **Still not recommended**:
> the token and your session travel over plain HTTP, so anyone on the network path can capture them and then read your session and submit feedback.

For detailed solutions, refer to: [SSH Remote Environment Usage Guide](docs/en/ssh-remote/browser-launch-issues.md)

**Q: Why am I not receiving new MCP feedback?**
A: Likely a WebSocket connection issue. **Solution**: Directly refresh the browser page.

**Q: Why isn't MCP being called?**
A: Please confirm MCP tool status shows green light. **Solution**: Repeatedly toggle MCP tool on/off, wait a few seconds for system reconnection.

**Q: Augment cannot start MCP**
A: **Solution**: Completely close and restart VS Code or Cursor, reopen the project.

### 🔧 General Issues
**Q: How do I enable the desktop app?**
Set `MCP_DESKTOP_MODE=true` in your [MCP configuration](examples/mcp-config-desktop.json). The PyQt6 interface was removed in v2.4.0. Do not downgrade to bring it back: those versions have [known security issues](SECURITY.md).

**Q: "Unexpected token 'D'" error appears**
A: Debug output interference. Set `MCP_DEBUG=false` or remove the environment variable.

**Q: Chinese character garbled text**
A: Fixed in v2.0.3. Update with `uvx mcp-feedback-enhanced@latest`.

**Q: Image upload failure**
A: Check file format (PNG/JPG/JPEG/GIF/BMP/WebP). System supports any size image files.

**Q: Web UI cannot start**
A: Check firewall settings or try using different ports.

**Q: UV Cache occupies too much disk space**
A: Due to frequent use of `uvx` commands, cache may accumulate to tens of GB. Regular cleanup recommended:
```bash
# View cache size and detailed information
python scripts/cleanup_cache.py --size

# Preview cleanup content (no actual cleanup)
python scripts/cleanup_cache.py --dry-run

# Execute standard cleanup
python scripts/cleanup_cache.py --clean

# Force cleanup (attempts to close related programs, solving Windows file occupation issues)
python scripts/cleanup_cache.py --force

# Or directly use uv command
uv cache clean
```
For detailed instructions, refer to: [Cache Management Guide](docs/en/cache-management.md)

**Q: AI models cannot parse images**
A: Various AI models (including Gemini Pro 2.5, Claude, etc.) may have instability in image parsing, sometimes correctly recognizing and sometimes unable to parse uploaded image content. This is a known limitation of AI visual understanding technology. Recommendations:
1. Ensure good image quality (high contrast, clear text)
2. Try uploading multiple times, retries usually succeed
3. If parsing continues to fail, try adjusting image size or format

## 🙏 Acknowledgments

### 🌟 Support Original Author
**Fábio Ferreira** - [X @fabiomlferreira](https://x.com/fabiomlferreira)
**Original Project:** [noopstudios/interactive-feedback-mcp](https://github.com/noopstudios/interactive-feedback-mcp)

If you find it useful, please:
- ⭐ [Star the original project](https://github.com/noopstudios/interactive-feedback-mcp)
- 📱 [Follow the original author](https://x.com/fabiomlferreira)

### Design Inspiration
**sanshao85** - [mcp-feedback-collector](https://github.com/sanshao85/mcp-feedback-collector)

### Contributors
**penn201500** - [GitHub @penn201500](https://github.com/penn201500)
- 🎯 Auto-focus input box feature ([PR #39](https://github.com/Minidoracat/mcp-feedback-enhanced/pull/39))

**leo108** - [GitHub @leo108](https://github.com/leo108)
- 🌐 SSH Remote Development Support (`MCP_WEB_HOST` environment variable) ([PR #113](https://github.com/Minidoracat/mcp-feedback-enhanced/pull/113))

**Alsan** - [GitHub @Alsan](https://github.com/Alsan)
- 🍎 macOS PyO3 Compilation Configuration Support ([PR #93](https://github.com/Minidoracat/mcp-feedback-enhanced/pull/93))

**fireinice** - [GitHub @fireinice](https://github.com/fireinice)
- 📝 Tool Documentation Optimization (LLM instructions moved to docstring) ([PR #105](https://github.com/Minidoracat/mcp-feedback-enhanced/pull/105))

### Community Support
- **Discord:** [https://discord.gg/Gur2V67](https://discord.gg/Gur2V67)
- **Issues:** [GitHub Issues](https://github.com/Minidoracat/mcp-feedback-enhanced/issues)

## ☕ Support Development

MCP Feedback Enhanced is free and open source. If it saves you time, you can support its development on Ko-fi:

[![Support me on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/minidoracat)

## 📄 License

MIT License - See [LICENSE](LICENSE) file for details. Based on [interactive-feedback-mcp](https://github.com/noopstudios/interactive-feedback-mcp) by Fábio Ferreira; portions of this software are modifications and enhancements by Minidoracat.

## 📈 Star History

[![Star History Chart](https://api.star-history.com/svg?repos=Minidoracat/mcp-feedback-enhanced&type=Date)](https://star-history.com/#Minidoracat/mcp-feedback-enhanced&Date)

---
**🌟 Welcome to Star and share with more developers!**
