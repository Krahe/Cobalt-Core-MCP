# Preview checks

This is a tester build for two Windows x64 installations. It is a separate project from either game. It does not include a game, AI model, model subscription, game installer, VM management server or the ITB campaign runner.

## Relay 0.1.22

This preview adds the exact Cobalt Core MCP 3.50 Windows manifest and keeps all seventeen pins for 3.33 through 3.49. Offline tests check all eighteen digests and simulate each bridge with journals off (ten tools) and with a named pilot (thirteen tools). The 3.50 fixture covers saved and temporary photo lookups. These checks do not cover live gameplay or VM pairing.

## Relay 0.1.21

This preview adds the exact Cobalt Core MCP 3.49 Windows manifest and keeps all sixteen pins for 3.33 through 3.48. Offline tests check all seventeen digests and simulate each bridge with journals off (ten tools) and with a named pilot (thirteen tools). The 3.49 fixture covers saved and temporary photo lookups. These checks do not cover live gameplay or VM pairing.

## Relay 0.1.20

This preview adds the exact Cobalt Core MCP 3.48 Windows manifest and keeps all fifteen pins for 3.33 through 3.47. Offline tests check all sixteen digests and simulate each bridge with journals off (ten tools) and with a named pilot (thirteen tools). The 3.48 fixture covers saved and temporary photo lookups. These checks do not cover live gameplay or VM pairing.

## Relay 0.1.19

This preview adds the Cobalt Core MCP 3.47 Windows manifest and retains all fourteen pins for 3.33 through 3.46. Offline tests check all fifteen digests and simulate each bridge with journals off (ten tools) and with a named pilot (thirteen tools). The 3.47 fixture covers saved and temporary photo lookups. These checks do not cover live gameplay or VM pairing.

## Relay 0.1.18

This preview adds the Cobalt Core MCP 3.46 Windows manifest and keeps the thirteen pins for 3.33 through 3.45. Offline tests check all fourteen digests and simulate each bridge with journals off (ten tools) and with a named pilot (thirteen tools). The 3.46 fixture exercises saved and temporary photo lookups. These checks do not cover live gameplay or VM pairing.

## Relay 0.1.17

This preview adds the Cobalt Core MCP 3.45 Windows manifest and keeps all twelve pins for 3.33 through 3.44. Offline tests check all thirteen digests and simulate each bridge with journals off (ten tools) and with a named pilot (thirteen tools). The 3.45 fixture exercises both saved and temporary photo lookups. These tests do not cover live gameplay or VM pairing.

## Relay 0.1.16

This preview adds the Cobalt Core MCP 3.44 Windows manifest and keeps the eleven pins for 3.33 through 3.43. Offline tests check all twelve digests. For each release, a simulated bridge offers ten tools with journals off and thirteen with a named pilot. The 3.44 fixture supports both saved and temporary photo lookups. These checks do not exercise live gameplay or VM pairing.

## Relay 0.1.15

This preview adds the exact Cobalt Core MCP 3.43 Windows manifest and keeps the ten earlier pins for 3.33 through 3.42. Offline tests check the eleven digests and simulate each bridge with journals off and with a named pilot. The 3.43 fixture uses the same two photo identifiers as 3.42. The suite also covers the Into the Breach 0.1.1 kit and the two-tool flight interface. Live gameplay and VM pairing remain untested for this version.

## Relay 0.1.14

This release accepts the matching Into the Breach 0.1.1 kit with the optional shot preview tool. The offline suite exercises all eight tools through a temporary paired exchange and rejects malformed preview inputs before forwarding. Live game and fresh VM pairing remain to be tested on this release.

## Relay 0.1.13

Offline tests use a synthetic ITB installation, a real stdio subprocess and a temporary exchange. They check both operator folder choices, all five kit permission combinations, the seven tools together, the 150-second call budget, invalid arguments, unexpected inventories, changed files, hard links and interrupted replies. The same suite retains the previous two-tool flight checks and Cobalt tests. These fixtures do not establish live gameplay, VM behavior or compatibility with any unreviewed game kit.

## Relay 0.1.12

The Into the Breach decision window matches Cobalt Core’s five-minute combat default. A simulated flight tests a decision just under 300 seconds, expiry exactly at 300 seconds, a consumed moment and rejection of a batch over the 120-second execution budget. The checks do not change Cobalt, heartbeat, transport or receipt timeouts.

## Relay 0.1.11

This update adds the Cobalt Core MCP 3.42 Windows manifest and keeps the pins for 3.33 through 3.41. Offline tests check all ten allowed digests and exercise synthetic installations through a local stdio bridge. Each fixture exposes 10 tools with journals off and 13 for a named pilot. The tests verify that the relay rejects unknown manifest bytes, mismatched bridge or exporter versions, hard links and changed payloads before starting the bridge.

For a named pilot, the relay expects `journal_photo` to advertise only `entry_id` through 3.37 and both `entry_id` and `photo_id` in 3.38 through 3.42. Offline tests reject incompatible tool descriptions and extra arguments. They exercise `read_journal` with `kind="recent_photos"` and both photo lookups using simulated 3.38 through 3.42 bridges. The tests use synthetic pictures and no actual pilot records.

The heartbeat tests simulate temporary Windows write conflicts and a shared folder that blocks replacement until the VM removes the heartbeat it read. The guest consumes three successive heartbeats across three 45-second idle intervals, then processes one command and returns one receipt. The host never retries game commands.

## Earlier relay 0.1.0 checks

The VMware gameplay evidence below covers Cobalt Core MCP 3.33 only.

| Check | Evidence | Limit |
| --- | --- | --- |
| Setup | On Windows, both HTTPS installation and a local cache produced the same 202 runtime files. The VM could not resolve either download site, so we also installed its private runtime from the host's four verified archives. | The relay's offline route does not install the game or its own dependencies. |
| Cobalt Core 3.33 | A real MCP client on the host connected to a Windows guest over VMware Shared Folders. The named profile exposed 13 tools with the game closed. A separate fresh install exposed 10. In the fresh install the client saw three empty slots, verified a hover, selected a slot, read dialogue, followed all seven CAT targets and reached the first ordinary combat hand. | This was a tutorial test of the new relay. Previous full campaigns used a different private connection. |
| Exit and persistence | Save + Exit left zero game windows. Nickel reported a clean exit. Hash checks on the existing campaign save, journal and earlier protected files matched. | The game bridge decides which input is valid. The relay cannot prove player intent or see through other applications. |
| Into the Breach | A simulated campaign runner supplied a fresh flight in the VM and in a VMware shared folder. The adapter returned a 768 × 432 PNG, passed one hover, and rejected a repeated moment. The host saw only two game tools. | No live ITB game or full campaign was tested through this relay. The Windows campaign runner must be supplied separately. |
| Failure handling | Local tests cover stale and duplicate input, malformed and oversized messages, unexpected tools, invalid pairing, timeout, cancellation, loss of the host, profile changes and setup errors. | A lost reply can leave the result of a move unknown. Always inspect the game before another move. |

For an independent check, start with [the four setup steps](../START%20HERE.html). Test the connection with Check Link. Then use a fresh game profile and verify that the first approved action affects only the guest. Try minimizing the VM viewer and compare a fresh image after restoring it. Keep the guest signed in and the game in front.

Report which button or tool you reached, Windows and VMware versions, the chosen game, the tool count, and a short description of the first problem. Keep pairing codes, logs, configurations, screenshots and saves private.
