# Security Policy

## Maintenance status

The project is actively maintained. The current scope is deliberately narrow so it stays
sustainable — the previous 14-month gap happened because the goal was "maintain every feature
for every client", which did not hold.

**In scope right now:**
- ✅ Security vulnerabilities
- ✅ Compatibility breaks that make the server unusable on install (dependency updates,
  upstream breaking changes)
- ✅ Regression tests guarding the above

**Component scope — desktop application (Tauri shell), since v2.8.0:**
- 🟡 Maintenance-only: security fixes and "cannot launch at all" compatibility fixes only;
  no new features (always-on-top, staying resident, keeping the window after submit).
  Scheduled for removal in v3; the release notes will name the last version that ships
  the desktop binaries. Details and migration options are in the README.

**Decided from community feedback** (see the pinned discussion):
- Which pre-existing defects to fix (timeouts, session history, per-client compatibility)
- Whether to move toward native MCP Elicitation / Apps to shrink the implementation

**Out of scope permanently:**
- ❌ Arbitrary command execution (removed in v2.6.1, will not return)
- ❌ Prompt patterns designed to force a callback on every step (they existed to save
  request quota, which no longer applies)

## Supported versions

| Version | Supported |
|---------|-----------|
| Latest 2.x release | ✅ Receives all fixes (security, compatibility, and the fixes in the "in scope" list) |
| Older 2.6.1+ releases | ⚠️ Free of the command-execution issue below, but fixes are **not** back-ported — pinning an old version (e.g. to keep desktop mode) means staying on its known issues |
| 2.6.0 and earlier | ❌ **Not supported — contains a known command execution issue (see below)** |

If you are on 2.6.0 or earlier, upgrade:

```bash
uvx mcp-feedback-enhanced@latest
```

## Issues fixed in v2.9.0

### DNS rebinding against the Web UI

Reported privately as `GHSA-r627-jm6x-pj5r`. Thanks to the reporter for the
detailed write-up.

**Affected:** all versions up to and including 2.8.6
**Fixed in:** 2.9.0
**Impact:** with the default settings, a malicious web page could read session
content (AI summary, project path, feedback history, settings); when bound to
`0.0.0.0` or `::` it could also overwrite settings and take over `/ws` to submit
feedback in your place, which amounts to prompt injection into the AI agent

The server accepted any `Host` header and had no authentication. With DNS
rebinding, the attacker's domain first resolves to the attacker's server, which
serves the page, and is then re-pointed to `127.0.0.1`. The browser still treats
requests to that domain as same-origin, so the page can read the `/api/*`
responses and open `/ws`. The v2.8.2 Origin check could not stop this: read
requests were never Origin-checked, and after rebinding the `Origin` equals the
`Host` header — which is exactly what v2.8.2 accepted on a wildcard bind.

**Resolution — three layers, checked in this order:**

1. **Host header.** Every HTTP request (including `/static/*`) and `/ws` must
   carry a host name that is `localhost`, an IP address (for example `127.0.0.1`,
   `[::1]`, `192.168.1.50`), the value of `MCP_WEB_HOST`, or a name listed in the
   new `MCP_WEB_ALLOWED_HOSTS` (comma-separated, no port, case-insensitive, no
   wildcards). Anything else gets **400** `Invalid Host header`; `/ws` is closed
   with code **4000** before `accept()`. The port is not compared. A rebound
   request always carries the attacker's domain name in `Host`; an IP address
   cannot be the result of rebinding.
2. **Per-session token.** Each time the Web server starts (one MCP server
   process), it generates a token with `secrets.token_urlsafe(32)`; every AI call
   in that process reuses it. The URL the server opens — in the browser, or in the
   desktop shell via `MCP_WEB_URL` — is `http://127.0.0.1:<port>/?token=<token>`.
   `GET /?token=<token>` answers with a 303 redirect to `/` and sets the cookie
   `mcp_feedback_token_<port>` (the port the browser sees; HttpOnly,
   SameSite=Lax, Path=/; a session cookie with no expiry date — a browser that
   restores the previous session may keep it, but the token stops working once
   the server restarts), so the token does not
   stay in the address bar. Every later request — pages, `/api/*` and `/ws` —
   needs that cookie; only `/static/*` does not. Without it, `/api/*` returns
   **401** `{"error": "Invalid or missing token"}`, other pages return a 401 help
   page, and `/ws` is closed with code **4001**. The token is accepted only in the
   query string of `GET /`, never in a header. There is no fixed token and no
   setting to turn the token off.
3. **Origin and Content-Type.** State-changing `/api/*` requests
   (non-GET/HEAD/OPTIONS) and `/ws` additionally need an `Origin` whose host and
   port equal the `Host` header (strict same-origin). This replaces the v2.8.2
   rules ("loopback names on the server's port" and "`Origin` equals `Host` on a
   wildcard bind"). Requests without an `Origin` header and desktop WebView
   origins are still allowed. (Since v2.9.1, desktop WebView origins are no
   longer special-cased: the desktop shell loads `http://127.0.0.1:<port>`
   directly, so its `Origin` already equals `Host`.) A mismatch gets **403**
   (`/ws`: code **4003**), and a `Content-Type` other than `application/json`
   still gets **415**.

When bound to `0.0.0.0` or `::`, the URL that is opened now uses `127.0.0.1` or
`[::1]`. Previously it was `http://0.0.0.0:8765`, which browsers on Windows cannot
open, or the invalid `http://:::8765`.

**Behaviour changes:**

- Bookmarks and a hand-typed `http://localhost:8765` now show the 401 help page.
  Ask the AI to call `interactive_feedback` again and the right URL opens on its own.
- If you opened the Web UI through a host name (for example `devbox.lan`, a
  Tailscale MagicDNS name or a `.local` name), you now get **400**
  `Invalid Host header. Open the Web UI by IP address or localhost, or list this host
  name in MCP_WEB_ALLOWED_HOSTS.` Use the IP address or `localhost` instead, or add
  the name to `MCP_WEB_ALLOWED_HOSTS`.
- After the MCP server restarts, old tabs cannot reconnect; the next AI call opens
  a new URL.
- The browser must accept cookies for the Web UI.
- Every time the server opens the browser, the MCP log (stderr) prints the URL with
  its token, without needing `MCP_DEBUG`: `已開啟瀏覽器：<URL>` ("browser opened:
  <URL>") when it succeeds, or `無法自動開啟瀏覽器，請手動開啟：<URL>` ("cannot open
  the browser automatically, please open: <URL>") when it fails.
  For remote work, copy the URL with `?token=` and replace the host and port with
  your forwarded address.
- Forwarding to a different local port (for example
  `ssh -L 9999:localhost:8765`) now works end to end. In v2.6.1 to v2.8.6 the page
  opened but the Origin check blocked `/ws` and writes, so feedback could not be
  submitted.
- Monitoring with `curl`: a 401 response means the service is running.

`tests/unit/test_host_and_token.py` replays the reported read, write and `/ws`
requests and covers the token-to-cookie exchange and an SSH forward to a
different port end to end; `tests/unit/test_websocket_origin.py` and
`tests/unit/test_cross_site_writes.py` cover the strict same-origin rule; an
integration test checks the rejection against a real server.

## Issues fixed in v2.8.2

### Cross-site writes to HTTP `/api/*` endpoints and stored XSS in session details

Reported privately as `GHSA-x999-258q-h9mh`. Thanks to the reporter for the
detailed write-up.

**Affected:** all versions up to and including 2.8.1
**Fixed in:** 2.8.2
**Impact:** a malicious web page could overwrite the UI settings (including the
auto-submit prompt and timeout, so feedback is submitted automatically over the
legitimate WebSocket) and plant HTML that runs as script in the Web UI

The v2.6.1 Origin check only covered `/ws`. The state-changing HTTP endpoints
(`/api/save-settings`, `/api/save-session-history`, `/api/add-user-message`,
`/api/clear-settings`, `/api/log-level`) checked neither `Origin` nor
`Content-Type`, and `request.json()` parses the body whatever the declared type.
A cross-origin `POST` with `Content-Type: text/plain` is a CORS *simple request*:
the browser sends it without a preflight, so the page cannot read the response
but the write still happens. Two further problems made this worse:

1. The session details dialog interpolated `session_id`, `status`,
   `project_directory` and other history fields into HTML without escaping,
   so a tampered `session_history.json` became stored DOM XSS. The shared
   `escapeHtml` helper also left quotes unescaped, so values placed in
   attributes could break out.
2. When bound to `0.0.0.0` or `::`, `Origin` validation only compared the port,
   so any site served on the same port number passed — for `/ws` as well.

**Resolution:**

1. Every non-GET/HEAD/OPTIONS request to `/api/*` now goes through one middleware,
   so endpoints added later are covered too. An `Origin` that fails the same
   check as `/ws` gets **403**; a `Content-Type` other than `application/json`
   gets **415**. Requiring JSON forces a cross-origin request into a preflight,
   which the server never approves. Requests without an `Origin` header
   (non-browser clients) and desktop WebView origins are still allowed, as for `/ws`.
2. On a wildcard bind, the `Origin` host and port must now equal the request's
   `Host` header instead of matching on port alone. Loopback origins on the
   server's port are still allowed. (Superseded in v2.9.0: on every bind,
   `Origin` must now equal `Host`, and `Host` itself is checked — see above.)
3. All session-history fields in the details dialog are escaped, and the shared
   `escapeHtml` now escapes `"` and `'`. Stored prompt and custom-sound IDs,
   which also come from the settings file, are escaped in the same way.

`tests/unit/test_cross_site_writes.py` replays the reported requests against every
write endpoint and checks the files are left untouched;
`tests/unit/test_websocket_origin.py` covers the wildcard-bind rule.

## Issues fixed in v2.6.1

### Unauthenticated command execution (issue [#219](https://github.com/Minidoracat/mcp-feedback-enhanced/issues/219))

**Affected:** all versions up to and including 2.6.0
**Fixed in:** 2.6.1
**Impact:** arbitrary program execution in the project directory

Versions up to 2.6.0 accepted a `run_command` message over the WebSocket
endpoint `/ws` and passed it to `subprocess.Popen`. Three factors combined
to make this exploitable:

1. `/ws` had **no authentication** — it only checked whether an active session existed,
   and a new connection would take over the existing session's socket.
2. The safety check was a **blocklist of shell metacharacters** (`;`, `&&`, `||`, `|`,
   `>`, `<`, backtick, `$(`, `rm -rf`, …). Because execution used `shell=False`,
   metacharacters were never the risk — plain binaries such as `cat`, `curl`,
   `wget`, `python`, and `powershell` passed straight through.
3. The auto-command feature was **enabled by default** (`autoCommandEnabled: true`),
   so a configured command would fire automatically on new sessions and on
   feedback submission.

Default binding is `127.0.0.1`, which limits exposure to local processes.
However, older documentation recommended setting `MCP_WEB_HOST=0.0.0.0` for
SSH remote development, which turned this into a network-reachable issue.

**Resolution:** command execution was **removed entirely** rather than hardened.
A blocklist cannot safely permit arbitrary executables. The WebSocket handler,
session methods, frontend UI, and related settings are all gone, and
`tests/unit/test_no_command_execution.py` guards against reintroduction.

### Cross-Site WebSocket Hijacking (CSWSH)

Reported privately as `GHSA-cmr5-gpm3-79vf` (critical) and
`GHSA-2wx7-r4rh-f663` (high). Thanks to both reporters for the detailed
write-ups and working proofs of concept.

**Affected:** all versions up to and including 2.6.0
**Fixed in:** 2.6.1
**Impact:** in ≤2.6.0, arbitrary command execution triggered from a web page

Browsers are **not** restricted by the same-origin policy when opening a
WebSocket. A malicious page could therefore make the victim's browser connect
to `ws://127.0.0.1:<port>/ws` and send messages, because `/ws` accepted any
`Origin` and called `accept()` without validation. Combined with the
`run_command` handler above, this escalated to remote code execution — the
loopback binding did not help, since the browser itself is local.

**Resolution — two independent layers:**

1. Command execution was removed entirely (see above), so the escalation path is gone.
2. `/ws` now validates `Origin` **before** `accept()`. Only loopback origins on
   the server's own port, the bound host itself, and desktop WebView schemes are
   allowed. Requests without an `Origin` header (non-browser clients such as the
   desktop app) are still permitted, since a cross-origin page cannot suppress
   the header. (Since v2.9.0, `/ws` also needs the session token, and `Origin`
   must equal `Host` — see above.)

Cross-origin connection attempts are rejected with HTTP 403 before the handshake
completes. `tests/unit/test_websocket_origin.py` guards this, using the exact
origins from the reported proofs of concept.

## Remaining security considerations

These are **known and accepted** properties of the current design. Treat this
tool as local, single-user development tooling:

- **Local programs running as you are out of scope.** The token stops malicious
  *web pages*, which never learn it. Any program running under your own account
  can read it (from the MCP log, or from the desktop shell's environment) and then
  read session content and submit feedback on your behalf.
- **The token appears on the browser's command line.** When the server opens the
  browser, the URL with the token is passed as an argument; on some systems, other
  accounts on the same machine can see it with `ps`.
- **The cookie is not port-specific.** Browsers send cookies to every port of the
  same host name, so the token cookie also reaches other local services on that
  name. It is HttpOnly, so JavaScript on their pages cannot read it, and since
  v2.9.1 their pages cannot load the Web UI in a frame either
  (`frame-ancestors 'none'`).
- **`MCP_WEB_HOST=0.0.0.0` sends the token over plain HTTP.** Anyone who can watch
  the traffic can capture it. Still not recommended; use SSH port forwarding
  instead.

Keep the default `127.0.0.1` binding and use SSH port forwarding for remote work.

## Reporting a vulnerability

Report privately via
[GitHub Security Advisories](https://github.com/Minidoracat/mcp-feedback-enhanced/security/advisories/new).

Please do not open a public issue for a vulnerability that is not already public.

Include where possible:

- affected version
- reproduction steps or a proof of concept
- impact assessment

Security reports are prioritised. For anything that cannot be fixed within the current
architecture, it will be documented here rather than silently left open — the
"local programs running as you" item above is an example of that.
