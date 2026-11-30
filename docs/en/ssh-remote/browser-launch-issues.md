# SSH Remote Environment Browser Launch Issues Solution

## Problem Description

When using MCP Feedback Enhanced in SSH Remote environments (such as Cursor SSH Remote, VS Code Remote SSH, etc.), you may encounter the following issues:

- 🚫 Browser cannot launch automatically
- ❌ "Unable to launch browser" error message
- 🔗 Web UI cannot open in local browser

## Root Cause Analysis

SSH Remote environment limitations:
1. **Display Environment Isolation**: Remote server has no graphical interface environment
2. **Network Isolation**: Remote ports cannot be directly accessed locally
3. **No Browser Available**: Remote environments typically don't have browsers installed

## Solution

### Step 1: Configure Host and Port

Keep the default `MCP_WEB_HOST` of `127.0.0.1` and use **SSH port forwarding** to reach the
Web UI from your local machine.

> ⚠️ Do **not** set `MCP_WEB_HOST=0.0.0.0`. Since v2.9.0 the Web UI needs a per-session
> token, but on `0.0.0.0` the token and your session content travel over plain HTTP, so
> anyone who can watch the network can capture the token and then read your session and
> submit feedback. SSH port forwarding achieves the same result without exposing the
> service. See [SECURITY.md](../../../SECURITY.md).

MCP Feedback Enhanced uses port **8765** by default, but you can customize the port:

![Port Settings](../images/ssh-remote-port-setting.png)

### Step 2: Wait for MCP Call

**Important**: Do not manually start the Web UI. Instead, wait for the AI model to call the MCP tool to automatically start it.

When the AI model calls the `interactive_feedback` tool, the system will automatically start the Web UI.

### Step 3: Check Port and Connect

Every time the server opens the browser, the MCP log prints the Web UI URL with its token, without needing
Debug mode: `已開啟瀏覽器：<URL>` ("browser opened: <URL>") on success, or `無法自動開啟瀏覽器，請手動開啟：<URL>`
("cannot open the browser automatically, please open: <URL>") on failure — for example
`http://127.0.0.1:8765/?token=…`. If the browser doesn't launch automatically, or it opened on the remote
machine where you cannot see it, connect manually with that URL.

#### Method 1: Check Port Forwarding
Check your SSH Remote environment's port forwarding settings to find the corresponding local port:

![Connect to URL](../images/ssh-remote-connect-url.png)

#### Method 2: Check the MCP Log
In your IDE, select "Output" → "MCP Log" to see the Web UI URL (with its `?token=` part). Debug mode is not required:

![Debug Mode Port View](../images/ssh-remote-debug-port.png)

### Step 4: Open in Local Browser

1. Copy the whole URL from the MCP log, including `?token=…` (for example `http://127.0.0.1:8765/?token=…`)
2. Replace `127.0.0.1:8765` with the local address of your port forward — usually `localhost:8765`;
   the local port does not have to match (after `ssh -L 9999:localhost:8765`, use `localhost:9999`)
3. Paste and open it in your local browser. The token is then kept in a cookie and removed from the address bar
4. Start using the Web UI for feedback

## Port Forwarding Setup

### VS Code Remote SSH
1. Press `Ctrl+Shift+P` in VS Code
2. Type "Forward a Port"
3. Enter the port number (default 8765)
4. Open the URL from the MCP log in your local browser, with `127.0.0.1:8765` replaced by the forwarded local address (e.g. `http://localhost:8765/?token=…`)

### Cursor SSH Remote
1. Check Cursor's port forwarding settings
2. Manually add port forwarding rule (port 8765)
3. Open the URL from the MCP log in your local browser, with `127.0.0.1:8765` replaced by the forwarded local address

## Important Reminders

### ⚠️ Do Not Start Manually
**Do NOT** manually execute commands like `uvx mcp-feedback-enhanced test --web`, as this cannot integrate with the MCP system.

### ✅ Correct Process
1. Wait for AI model to call MCP tool
2. System automatically starts Web UI
3. Check port forwarding and the MCP log
4. Open the URL from the MCP log (with its token) in your local browser, using the forwarded local address

## Frequently Asked Questions

### Q: Why can't the browser launch automatically in SSH Remote environment?
A: SSH Remote environment is headless with no graphical interface, so browsers cannot be launched directly. You need to access through port forwarding in your local browser.

### Q: How to confirm if Web UI started successfully?
A: Check the MCP Log. Each time the Web UI is opened, it prints `已開啟瀏覽器：<URL>` ("browser opened: <URL>") or `無法自動開啟瀏覽器，請手動開啟：<URL>` ("cannot open the browser automatically, please open: <URL>"). Either line means the server is running.

### Q: What if the port is occupied?
A: Modify the port number in MCP settings, or wait for the system to automatically select another available port.

### Q: Can't find port forwarding settings?
A: Check your SSH Remote tool documentation, or copy the URL from the MCP log (printed every time the browser is opened; Debug mode is not required).

### Q: I see a page titled "This address needs a token". What now?
A: Since v2.9.0 the Web UI only accepts the URL the server opens, which carries a token generated each time the MCP server starts. Bookmarks, a hand-typed `http://localhost:8765`, and tabs left open from before an MCP server restart show this page. **Solution**:
- Ask the AI to call `interactive_feedback` again; on your own machine the right URL opens automatically
- Remote: copy the URL containing `?token=` from the MCP log, and replace the host and port with your forwarded address
- Make sure the browser accepts cookies: after the first visit, the token is kept in a cookie

### Q: Why am I not receiving new MCP feedback?
A: There might be a WebSocket connection issue. **Solution**: Simply refresh the browser page to re-establish the WebSocket connection.

### Q: Why isn't MCP being called?
A: Please confirm the MCP tool status shows green light (indicating normal operation). **Solution**:
- Check the MCP tool status indicator in your IDE
- If not green, try toggling the MCP tool on/off repeatedly
- Wait a few seconds for the system to reconnect

### Q: Why can't Augment start MCP?
A: Sometimes errors may prevent the MCP tool from showing green status. **Solution**:
- Completely close and restart VS Code or Cursor
- Reopen the project
- Wait for MCP tool to reload and show green light

## v2.3.0 Improvements

Improvements for SSH Remote environments in this version:
- ✅ Automatic SSH Remote environment detection
- ✅ Clear guidance when browser cannot launch
- ✅ Display correct access URL
- ✅ Improved error messages and solution suggestions

## Related Resources

- [Main Documentation](../../README.md)
