# Investigation notes — Sakura no Uta Steam v1.0.1 (build 27669301)

Date: 2027-01-01. Environment: Windows 11 x64, Steam install, official upgrade patch applied.
Game exe: `sakuranouta.exe`, 5,431,880 bytes, SHA-256 `50B56D8D97923A29FEA66CFAB68A951CCDFFF3BA71F1A22E6A24AED6E9948262`.

## Summary

| Approach | Result |
|---|---|
| LunaTranslator 12.1.4.12 (Artemis64x) | engine detected, `Artemis64x` injected at `0x1401887F0`, **no text**; hook search finds a static line, does not follow; `SearchMemory ERROR` (upstream #2703, open) |
| Same H-code inserted manually into Luna | only a static title, not a working fix |
| MeguLit 1.4.48 probe | `decode-suspect / artemis`, closed *Not planned* (#2898) |
| Official Textractor | no Artemis x64 engine in `match64.cc`; PR #1182 still open/unmerged |
| **Chenx221/Textractor `Textractor_260801`** | **works**: Artemis hook inserted automatically, thread follows the game |
| OCR | not used (slow and error-prone) |

Working thread:

```text
[2:<pid-dependent>:14015AFBA:1401A5771:0:Artemis:HS65001#-44@14015AFBA] <current line>
```

- H-code `HS65001#-44@14015AFBA`: UTF-8 (`65001`), string pointer in RDI (offset `-0x44`), absolute address `0x14015AFBA` (RVA `0x15AFBA`).
- context `1401A5771`: normal dialogue/narration thread. Other contexts observed (`1401A5C02`, `1401A8611`) produce garbage; the bridge drops anything whose context is not `1401A5771`.

The H-code/addresses are absolute for this exact executable and are expected to break on game updates. Re-check the exe SHA-256 before reporting a regression.

## How the hook is inserted

`TextractorCLI.exe` attaches to the game (`attach -P<pid>`). The stock injector attempt in the CLI can fail on this setup; the bridge then injects `texthook.dll` with `LoadLibraryW` through `inject_textractor.py`. Once the DLL connects to the CLI pipe, its Artemis engine detector scans the game image for the "newer Artemis x64" prologue and inserts the hook at the matched function. The CLI prints the resulting hook code on every thread line.

This is why no H-code is passed by the bridge: `Textractor_260801` finds the Artemis hook itself. The H-code is reported for reference and for other tools.

## Bridge / filter behaviour (why it exists)

The CLI's raw output is cumulative: every text-layer redraw re-prints the whole page, and the backlog re-prints old pages with extra `「」（）『』` indent samples. A naive client sees duplicate and history text. `text_filter.py` implements the rules observed for this build:

- accept only context `1401A5771`;
- drop `「」（）『』` samples, marker-only frames, frames with markers in non-leading positions, and a leading backlog timestamp (`YYYY/MM/DD HH:MM`); a dialogue line that merely mentions a date mid-sentence is kept;
- treat frames with ≥2 leading markers or a leading backlog timestamp as backlog/save/load: drop and do **not** add their lines to `seen` (so rollback playback can re-emit);
- drop consecutive duplicates and lines already emitted in this session;
- choice handling: `known_choices_cn.json` holds 17 unique CN option groups (all 2 options) extracted read-only from the Steam CN script. When a frame contains an entire known group consecutively, the prefix text is emitted, then `【选择】1. ... 2. ...`, then any suffix. A generic splitter handles clean 1-marker option frames for unknown sets. A missing, unreadable or malformed table still falls back to the generic splitter, but records a warning in the bridge log, `/health` (`warnings`) and the launcher output instead of degrading silently.
- Origin policy (all endpoints): native clients with no `Origin`, loopback HTTP/WS pages and Tauri webviews are allowed; `Origin: null`, empty, `file://` and cross-site origins are rejected, including the WS stream and `/health`. A local-file frontend opened in Chrome must be served from loopback (or a Tauri webview) to connect.
- Queue overflow drops the oldest frame; losses are reported as aggregated `QUEUE FULL: dropped N oldest line(s) ...` counts rather than one line per dropped frame. Pending counts are force-flushed at shutdown (before detach/cleanup, after cleanup, and in `main()`'s finally, including the fatal-error path) so a pending batch is not lost. `ws_probe.log` also rotates at 5 MB.

Limitations: the CN table only covers Simplified Chinese; a replayed line that was already emitted in this bridge session is still suppressed by the global seen cache; unknown options inside a cumulative frame are not split.

## Verification timeline (2027-01-01, local time)

- 10:30:24 bridge started against `sakuranouta.exe`; `Textractor: couldn't inject` (CLI injector, known fallback), then bridge injector `exit=0`, `pipe connected`, Artemis hook inserted.
- 10:31:09 first text frame; 10:31:12 multi-line cumulative frame; 10:31:18 backlog frame dropped; 10:31:27 new line after rollback.
- 10:31:33, 10:31:41, 10:31:52 choice frames detected and emitted as `【选择】1. ... 2. ...`; post-choice lines followed.
- 10:44:45 bridge restarted from a moved folder on the same game process; `injector exit=0`, `pipe connected`, `clients=1`. The game was closed before the next advance, so no post-restart text line was captured.
- 12:16: hardened bridge (`8d07ba9`) re-verified end-to-end on a fresh game session: `injector exit=0`, `clients=1`, four accepted frames including a `【选择】` frame and the post-choice line; marker-only history frames dropped. Live API checks: `GET /api/textinput` → 405; `POST` to `textinput`/`shutdown` with `Origin: https://evil.example` or `Origin: null` → 403.
- 12:31: after the game and the WebSocket client were closed, `TextractorCLI.exe` stayed alive and the bridge kept holding port 2333 until `POST /shutdown` (then detach → CLI exit → bridge stopped). Closing only the game window is therefore not a reliable bridge stop; rerunning the launcher replaces the old bridge, or stop it explicitly with `/shutdown`.
- Review follow-up (2027-01-01): `Origin: null`/empty/`file://` now rejected on WS and `/health` as well as the write endpoints (a sandboxed cross-site iframe can no longer read the stream); `start_bridge.cmd` forwards the launcher exit code; a corrupt/missing option table warns (bridge log, `/health`, launcher); queue losses are logged in aggregate (600 simulated drops → 3 `QUEUE FULL` lines); `ws_probe.log` rotates at 5 MB; the Chinese health example matches the English one. The launcher's aiohttp check now uses `find_spec` without importing aiohttp (importing it triggers the WMI hang on some machines); the bridge and `ws_probe.py` patch `platform` before importing aiohttp.
- 29/29 filter unit tests and 11/11 origin-policy unit tests pass (origin policy tests do not need aiohttp). aiohttp test-server smoke: WS/health with no `Origin`, loopback and Tauri origins allowed; null/empty/file/cross-site → 403; `GET /api/textinput` → 405. Both PowerShell 5.1 and 7.7 parse `start_bridge.ps1`; a stub launcher confirmed 0/1/7 exit codes pass through `start_bridge.cmd`.
- Post-review follow-up (2027-01-01): `start_bridge.cmd` now pauses only on failure, and accepts `-NoPause` for scripted failure handling; the bridge's `flush_queue_drops()` is called before shutdown detach/cleanup, after cleanup, and in `main()`'s finally (including fatal errors). Verified with stub launchers (success exits without pause; failure pauses; `-NoPause` skips it) and a forced-failure harness (pending queue-drop count written on exit). License recognition re-checked on the repository page metadata: `license.spdxId = MIT`. 40 unit tests still pass.

## Upstream references

- https://github.com/HIllya51/LunaTranslator/issues/2703 — "Sakura no Uta (Steam, v1.0.1): no text hooked although Artemis is confirmed"
- https://github.com/HIllya51/LunaTranslator/issues/2704 — game request for this title
- https://github.com/ilynthn/MeguLit/issues/2898 — MeguLit probe, not planned
- https://github.com/Artikash/Textractor/pull/1182 — Artemis x64 engine hook (unmerged)
- https://github.com/Chenx221/Textractor — fork with Artemis64 / Artemis / ArtemisEx x64 hooks; verified build `Textractor_260801.zip` from its `dev` release
- https://vndb.org/v562 (game), https://vndb.org/r160918 (Steam 10th release)

## What was not done

- No OCR fallback.
- No changes to the game installation, save data, or the game's PFS archives beyond read-only parsing during the choice-table extraction.
- No LunaTranslator patch; no claim that Luna works with this H-code.
