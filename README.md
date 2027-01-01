# Sakura no Uta — Steam 10th text hook (H-code + WebSocket bridge)

Text hooking for **Sakura no Uta -To Dance Over the Cherry Blossoms-** (Steam 10th anniversary edition), the build where LunaTranslator's Artemis64x engine is detected but produces **no text**.

| | |
|---|---|
| Game | `sakuranouta.exe` (Steam AppID 4818880) |
| Verified build | **v1.0.1 / build 27669301**, x64 (Steam update 2026-12-21) |
| exe | 5,431,880 bytes — SHA-256 `50B56D8D97923A29FEA66CFAB68A951CCDFFF3BA71F1A22E6A24AED6E9948262` |
| Engine | Artemis (x64) |
| Working hook | **`HS65001#-44@14015AFBA`** (context **`1401A5771`**, UTF-8 string in RDI) |
| Hook provider | `Textractor_260801` from [Chenx221/Textractor](https://github.com/Chenx221/Textractor) (`x221Mod` branch, GPL-3.0) |
| Bridge output | `ws://127.0.0.1:2333/api/ws/text/origin` |
| Verified on | Windows 11 x64, Python 3.12, 2027-01-01 |

This repository is **not** a LunaTranslator fix. It documents a working non-OCR text hook for this build and ships a small bridge that turns the hooked text into a clean WebSocket stream.

## Why

- [LunaTranslator #2703](https://github.com/HIllya51/LunaTranslator/issues/2703): exactly this build — Luna matches the Artemis engine, injects `Artemis64x`, confirms the engine, then the text list stays empty. Hook search finds a static line but it does not follow the game. Still open as of 2027-01-01 (latest Luna 12.1.4.12).
- [LunaTranslator #2704](https://github.com/HIllya51/LunaTranslator/issues/2704): the game request for this title (maintainer replied that the supplied resource is not runnable).
- [MeguLit #2898](https://github.com/ilynthn/MeguLit/issues/2898): its independent Artemis probe classifies this game as `decode-suspect`, closed as *Not planned*.
- [Textractor PR #1182](https://github.com/Artikash/Textractor/pull/1182): Artemis x64 engine hook, still unmerged; official Textractor only has the old 32-bit Artemis hook.
- OCR is not used: slow and error-prone.

What does work: the **Artemis** hook in the Chenx221/Textractor fork. On this game it inserts a hook at RVA `0x15AFBA` (absolute `0x14015AFBA`) and reports the hook code `HS65001#-44@14015AFBA`. The text pointer is in **RDI**, the current UTF-8 string; the normal dialogue thread has context `0x1A5771` (`1401A5771`). Other contexts (`1401A5C02`, `1401A8611`) emit garbage and are dropped by the filter.

The absolute address/H-code is bound to the exact game executable listed above. A game update can move it; re-verify after updates.

## Quick start

Requirements: Windows 10/11 x64, 64-bit Python 3.10+ with `aiohttp` (verified on Python 3.12), PowerShell 5.1+ (tested with 5.1 and 7.7).

```powershell
git clone https://github.com/RIPXE/sakura-no-uta-steam-hook
cd sakura-no-uta-steam-hook

# 1. fetch the verified Textractor build (not redistributed here; SHA-256 checked;
#    if GitHub is unreachable the script falls back to a ghproxy.net mirror,
#    and the pinned SHA-256 is still enforced either way)
powershell -ExecutionPolicy Bypass -File fetch_textractor.ps1

# 2. create an isolated environment and install the bridge's only dependency
#    (start_bridge.cmd prefers .venv\Scripts\python.exe, so this is the exact
#    interpreter it will use; 64-bit Python 3.10+ is required)
py -3-64 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. start Sakura no Uta (Steam AppID 4818880), then:
start_bridge.cmd
```

`py -3-64` picks a 64-bit Python; without the `py` launcher, create `.venv` with the 64-bit Python you want (`<path>\python.exe -m venv .venv`). Installing into `.venv` avoids installing the dependency into a different PATH `python` than the launcher ends up using.

`start_bridge.cmd` finds `sakuranouta.exe`, checks `http://127.0.0.1:2333/health`, starts the bridge as a hidden detached process if needed, and waits for the first successful injection (`injector exit=0`). If another program already owns port 2333 it now says so immediately instead of waiting for the 45 s timeout. Close the launcher window afterwards; the bridge keeps running.

Optional arguments (forwarded to `start_bridge.ps1`):

```powershell
start_bridge.cmd -GamePid 12345
start_bridge.cmd -Python C:\Path\To\python.exe
```

### Using Textractor's GUI instead

The verified path is the CLI bridge. `Textractor_260801\x64\Textractor.exe` from the same build shares the same `texthook.dll`, so attaching to `sakuranouta.exe` should show the same Artemis thread. The working thread looks like:

```text
[2:<pid-dependent>:14015AFBA:1401A5771:0:Artemis:HS65001#-44@14015AFBA] <current line>
```

If the hook is not inserted automatically, use Textractor's hook-code feature with `HS65001#-44@14015AFBA`.

> Note: pasting the same H-code into LunaTranslator was tried and only showed a static title — do not treat this as a Luna fix.

## What the bridge does

```text
sakuranouta.exe ──(Artemis hook)──> TextractorCLI.exe ──stdout (UTF-16LE)──> textractor_ws_bridge.py
                                                                              │ text_filter.py
                                                                              ▼
                                     ws://127.0.0.1:2333/api/ws/text/origin  (UTF-8 text frames)
```

- Starts `Textractor_260801\x64\TextractorCLI.exe`, sends `attach -P<pid>`.
- Injects `texthook.dll` with `LoadLibraryW` (`inject_textractor.py`); the CLI then connects to the injected DLL. Running the injector standalone also refuses a target that is not `sakuranouta.exe`, and a Win32 error 5 explains that the game and the injector must run at the same elevation.
- Parses CLI output lines (`[header] text`) and keeps only the `Artemis` thread with context `1401A5771`.
- `text_filter.py` cleans the text and removes UI noise:
  - drops `「」（）『』` indent samples and marker-only frames;
  - treats frames with ≥2 leading indent markers or a leading `YYYY/MM/DD HH:MM` backlog timestamp as history (dropped, and **not** added to the seen cache); a dialogue line that merely mentions a date mid-sentence is kept;
  - drops consecutive duplicates and already-seen lines within the session;
  - turns choice frames into `【选择】1. ... 2. ...` using `known_choices_cn.json` (17 option sets extracted read-only from the Steam CN script) and a generic splitter fallback.
- Broadcasts each accepted line to every WebSocket client. The bridge is frontend-neutral; it was verified with a WebSocket client.
- If `TextractorCLI.exe` exits, the bridge stops instead of idling forever. Closing only the game window can leave `TextractorCLI.exe` alive and the bridge still holding port 2333: stop it with `POST /shutdown`, or just start the game again and rerun `start_bridge.cmd` (it replaces an old bridge).
- Bridge logs (`textractor_ws_bridge_<pid>.log`) keep the raw CLI stream, including game text, for debugging. They are gitignored and rotate at 5 MB (one `.1` backup); don't attach or share them with the folder.

### HTTP / WS API

| Endpoint | Purpose |
|---|---|
| `ws://127.0.0.1:2333/api/ws/text/origin` | subscribe to cleaned UTF-8 text frames (no request message needed) |
| `GET http://127.0.0.1:2333/health` | `{"service":"sakura-no-uta-steam-hook-bridge", "pid":..., "cliRunning":true, "clients":..., "messages":..., "lastCode":"HS65001#-44@14015AFBA", "lastAt":..., "lastText":...}` |
| `POST http://127.0.0.1:2333/api/textinput` | broadcast a test string to WS clients; body is JSON `{"text":"..."}` (a form field `text` is also accepted). `GET` returns 405. |
| `POST http://127.0.0.1:2333/shutdown` | stop the bridge |

The bridge binds to loopback only and rejects requests whose `Origin` header is a non-local web origin (cross-site pages cannot read the stream, inject text, or shut it down). For the read endpoints (WS, health), frontends opened from a local file (`Origin: null` / `file://`), served from `localhost`/`127.0.0.1`/`[::1]`, or from Tauri's local webview (`http(s)://tauri.localhost`), or sending no `Origin` header are allowed; a frontend served from some other origin will get HTTP 403. `textinput` and `shutdown` are POST-only, so a cross-site page cannot trigger them with a simple GET (an image tag or a link); on those two write endpoints an opaque `null`/`file://` origin is also rejected, because a sandboxed cross-site iframe can send `Origin: null` with a form POST. Use native tooling (no `Origin`: curl, PowerShell) or a loopback/Tauri origin for them; a local-file page can still subscribe to the WS stream.

Test client and a manual text injection:

```powershell
python ws_probe.py            # writes ws_probe.log next to the script

# feed a test line to connected WS clients
Invoke-RestMethod 'http://127.0.0.1:2333/api/textinput' -Method Post `
  -ContentType 'application/json' -Body '{"text":"test line"}'
```

## Build binding & caveats

- **Exact build only.** H-code, RVA `0x15AFBA`, context `0x1A5771` and the exe SHA-256 above belong together (v1.0.1 / 27669301). Tested with the official upgrade patch installed; the exe is the same with or without the patch.
- **Textractor build pinned.** Verified with `Textractor_260801.zip` from the Chenx221 fork's `dev` release (SHA-256 `86346c71ba961e993b8b40419d8720204ccaf8fe20606bbd267eb765ba2ff2ef`). Newer builds may work but are not verified here.
- **No game data is bundled** except `known_choices_cn.json` (17 short CN choice strings needed for reliable option splitting) and a few short lines in tests. Game content remains the property of its rights holders. Delete the JSON and the filter falls back to the generic splitter.
- **CN option table only.** Other languages fall back to the 1-marker/generic splitter; unknown option frames inside a cumulative 0-marker frame may stay attached to the dialogue.
- **Same-session history.** Backlog/save/load frames are dropped without filling the seen cache, so replaying after a rollback re-emits lines. Lines already emitted in this bridge session are still suppressed if replayed (global `seen`).
- **Do not** run two bridges at once, or start LunaTranslator on the same 2333 port.
- Windows only (the hook is a Windows DLL injected into an x64 process).

## Repository layout

```text
.
├─ start_bridge.cmd / start_bridge.ps1   one-click bridge launcher (auto PID + health wait)
├─ fetch_textractor.ps1                  downloads + SHA-256-verifies Textractor_260801.zip
├─ textractor_ws_bridge.py               TextractorCLI <-> WebSocket bridge (aiohttp)
├─ origin_policy.py                      Origin allowlist (stdlib only, unit-tested)
├─ inject_textractor.py                  LoadLibraryW injector (needs no C compiler)
├─ text_filter.py                        Artemis thread filter / choice splitter
├─ known_choices_cn.json                 17 CN option sets (see caveat above)
├─ test_text_filter.py                   27 filter unit tests
├─ test_origin_policy.py                 11 origin-policy unit tests (no aiohttp needed)
├─ ws_probe.py                           minimal WS capture client
├─ requirements.txt                      aiohttp
├─ LICENSE                               MIT
├─ NOTICE                                third-party / game-text notices
├─ .gitignore                            ignores Textractor binaries, logs, venv, temp dirs
├─ docs/FINDINGS.md                      investigation notes, why Luna fails, upstream links
```

## Verification (2027-01-01, build 27669301)

```text
2027-01-01T10:30:26 CLI [0:0:...:Console:HB0@0] Textractor: InsertArtemis64Hook failed
2027-01-01T10:30:26 CLI [0:0:...:Console:HB0@0] vnreng: INSERT Artemis New Hook
2027-01-01T10:30:26 CLI [0:0:...:Console:HB0@0] Textractor: inserting hook: Artemis
2027-01-01T10:30:26 CLI [0:0:...:Console:HB0@0] vnreng:Artemis: pattern not found
2027-01-01T10:31:09 CLI [2:2F784:14015AFBA:1401A5771:0:Artemis:HS65001#-44@14015AFBA] 真琴「笨蛋，迟到没超过三分之一节课的时间还能算作迟到……再不去就要被算作旷课了。」
2027-01-01T10:31:09 TEXT HS65001#-44@14015AFBA 真琴「笨蛋，迟到没超过三分之一节课的时间还能算作迟到……再不去就要被算作旷课了。」
2027-01-01T10:31:33 TEXT HS65001#-44@14015AFBA 【选择】1. 但同时也是个极端的老好人。 2. 不过，这才是鸟谷嘛。
```

- Text reached the WebSocket client, including choice frames and post-choice lines.
- The bridge was restarted from a different folder and re-injected successfully on the same game process (`injector exit=0`, `pipe connected`); a text line after that restart was not captured because the game was closed before the next advance.
- **2027-01-01 12:16 — hardened bridge (`8d07ba9`) verified end-to-end**: `injector exit=0`, `clients=1`, four accepted frames in one session, including `【选择】1. 我其实也挺感谢你的。 2. 要是现在不照办，谁知道你之后会怎么说我。` followed by the post-choice line `直哉「要是现在不照办，谁知道你之后会怎么说我。」`; marker-only history frames were dropped. Live checks: `GET /api/textinput` → 405, and `POST` to `textinput`/`shutdown` with `Origin: https://evil.example` or `Origin: null` → 403.
- `python -m unittest -v test_text_filter test_origin_policy` → 27 filter + 11 origin tests OK (38 total).

Longer notes: [docs/FINDINGS.md](docs/FINDINGS.md).

## Credits & license

- [Chenx221/Textractor](https://github.com/Chenx221/Textractor) — the fork whose `Artemis64` / `Artemis` / `ArtemisEx` x64 hooks make this build hookable. GPL-3.0; **not included** in this repository, downloaded by the user from its release page.
- [Artikash/Textractor](https://github.com/Artikash/Textractor) and [Blu3train's PR #1182](https://github.com/Artikash/Textractor/pull/1182) — original Artemis x64 hook work.
- [LunaTranslator #2703](https://github.com/HIllya51/LunaTranslator/issues/2703) — the bug report that describes the failure mode.
- Bridge, launcher, filtering and docs in this repo: MIT, see [LICENSE](LICENSE) and [NOTICE](NOTICE).

Not affiliated with Makura, Steam, Textractor or LunaTranslator. Use for personal/localization purposes; the repository contains no game files.
