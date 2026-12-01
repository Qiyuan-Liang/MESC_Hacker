# Manual acquisition with verified Python readout

**Mandatory: Do not modify ANY existing MES program, code, or installation file.** All readers, exports and optional future sequencers stay in this project. No change to MES callbacks, paths, settings, limits or startup is required.

## Current working route

Acquire a stack using the native MES GUI, then use the project Python recording browser to select and export its data through MESc's processing service. This is working end to end for the user's supplied mechanical stack. Acquisition remains under operator control. No project foreground loop or MATLAB startup command is required for the reader.

The newer integrated GUI is in `mesc_hacker_femtoapi`, a separate copy of the user's 0.2.4 browser. Start `mesc_hacker_femtoapi/Launch MESC Hacker FemtoAPI.ps1`. Its toolbar is Match FOV, Connect FemtoAPI, Open .mesc. Connect lists all open API files; selecting inactive Time Series/Z-stack units fetches private image snapshots for the preserved Qt viewer/exporter. Other API scan modes and active units are metadata-only. API editing/deletion is blocked; source paths are never opened with HDF5. Match FOV is only a gated reference-selection placeholder, not a hardware/control feature. The older standalone browser below remains useful for diagnostics.

Revision 1.0.2 adds the user's requested guarded API comment path as an explicit exception to the earlier editing prohibition above. Data/trial deletion and direct-file writes stay blocked. The whole target file must have no recording in progress; comment saves pin file/unit UUID, check the expected text, change only comment through MESc and verify readback. Live roundtrip evidence is `mesc_hacker_femtoapi/runtime/comment_roundtrip_7f10aded689c43bb8324ae2699451cc0/roundtrip.json`. Temporary copy applies to disk files only, never to the active API source file. See the integrated copy README for the current user workflow and version policy.

Launch `C:\codes_softwares\MESC Hacker _v1.0\launch_recording_browser.ps1`. Choose **Refresh recordings**, select the explicit unit, then **Load and export selected**. Use the channel selector and plane slider to view the result. The browser has no acquisition, motion, illumination or MESc save controls. It copies data into a new project runtime folder and verifies saved arrays before display.

CLI equivalent (explicit live handle; the observed 11,0,1 may change after file closure/restart):

```powershell
# Mandatory: Do not modify ANY existing MES program/code/installation file.
python 'C:\codes_softwares\MESC Hacker _v1.0\femtoapi_reader.py' --unit 11,0,1 --download
```

The reader only lists already-open files. It does not open/close a file in MESc or save the original .mesc. The operator must use MESc Save As to a chosen permanent destination if needed; a `<Choose a folder>` path and status `new` are not a saved user-selected file. A project .npy export preserves image data and metadata but is not a replacement MESc recording with every proprietary item.

## Verified recording and artifacts

Source at read time: unit 11,0,1; UUID 8046e5df-a39c-467b-87bd-8f3a55e08508; measurement date 2026-11-12 14:41:01. Base metadata says methodType=zStack, zMode=slow, scanner=AO1, technologyType=aO, logicalDimSizes=[400,400,21], pixelSizeX/Y=0.5 um, pixelSizeZ=5 um, minZ=0, maxZ=100, and isBeingRecorded=false.

**AO1/aO describes the scanner, not proof of FastZ depth movement.** This recording's slow Z mode is the mechanical route. The user separately reports that the parameter fields remain editable after choosing FastZ focusing. That observation does not change the older recording's zMode or prove a newly acquired fast-mode stack. Check actual recorded metadata for every trial.

Both UG and UR were downloaded as raw uint16 arrays of shape **(21,400,400)**, ordered Z,Y,X. Per-channel conversion scale/offset and ReferenceViewport are preserved in the manifest. No converted intensities are substituted for the raw values. Display uses percentile contrast only. The supplied sample was mock acquisition with PMTs off; image availability does not establish biological signal or FOV registration performance.

Evidence:

- `runtime/femtoapi_read_9fb793954ae448e681e87e49ba5485e4/result.json`: source/file/unit/channel/viewport metadata.
- `runtime/mesc_export_89a512c483824f6abf1367cca9c6d8b3/manifest.json`: verified export; channel_0.npy (UG), channel_1.npy (UR), checksums and metadata.
- `runtime/femtoapi_read_404da8c5208b4ad69423fa19df8bca8d/result.json`: successful read/export audit.
- Source file status remained new/modified with an unset permanent path; no MESc save was issued by this tool.
- Unit UUID/dimensions/inactive status were checked before and after export; direct row/column slabs agreed with X-fastest decoding, and local array reloads matched. This does not establish physical axis signs, task stopReason, absolute device Z per layer or success of a future stack.

The pasted manual-acquisition log contains 21 `Kpm2: Measurement starts.` messages but no terminal result or handle. The metadata and readable pixels are stronger evidence of the identified recording than counting those messages. Do not use printed start messages as per-plane completion callbacks.

## Transport and compatibility

`femtoapi_reader.py` uses the documented **simple text WebSocket** endpoint `ws://127.0.0.1:8888/websocket`. It sends only allowlisted FemtoAPIFile queries, never generic acquisition/device commands. It runs on the existing Python 3.12 GUI runtime and imports a project-local websocket-client 1.9.0 wheel; it does not need MATLAB Engine, PySide2 or the compiled femtoapi package.

The simple endpoint does **not** support binary attachment/blob transfers. Earlier recommendations for readRawChannelDataToClientsBlob apply to the compiled client, not this reader. Here, bounded readRawChannelDataJSON slabs transfer one plane at a time. The server returned flat X-fastest arrays; overlap checks compare rows/columns against independent narrow reads. This is sufficient for the current small mock stack; higher-throughput live retrieval can be evaluated later.

The actual getCurrentSession response is a bare `11,0` string, not JSON. The reader accepts this narrowly for that command. Optional AxisControl metadata returned empty text; absence is not silently treated as a valid object. Completed metadata and data export do not require it. Requests and replies/digests are audited locally; there is no subscription or write in this reader.

References: [official simple-WebSocket tutorial](https://femtonics.github.io/FemtoAPI/kb/api2/femtoapi-v2-0-home/femtoapi-2-0/the-femtoapi-python-client/tutorial-using-femtoapi-with-a-simple-websocket-in-python/), [raw JSON read documentation](https://femtonics.github.io/FemtoAPI/kb/api2/femtoapi-v2-0-home/femtoapi-2-0/the-femtoapi-command-reference/read-write-binary-channel-data/).

## Objective-step-and-capture fallback

The user's latest instruction explicitly permits this fallback; it supersedes the earlier prohibition on mechanical stack fallback only for the requested supervised work. It does not authorize autonomous FOV correction or new illumination settings. Existing objective travel limits still apply. A first pilot should stay within the existing 100 um stack scale and the intersection of native bounds and +/-5000 um around an accepted origin; use fresh state and operator-confirmed conditions.

Prefer the native manual stack when it works, as this recording demonstrates. A custom sequencer is **not implemented/enabled** yet. Its necessary contract is:

1. Build an explicit objective-coordinate plan in Python; keep AO fixed. Verify native objective route, current limits, no competing acquisition and current operator conditions. Never substitute this route for an AO request silently.
2. Move one bounded native objective step through the previously tested native route. Wait for established settled/readback evidence and verify AO unchanged; a delay and echoed string alone do not establish settling.
3. Initiate exactly one capture and wait for its task-scoped terminal result. A returned Capture callback or printed Measurement starts is not completion. Do not send the next move while capture outcome is unknown.
4. Associate each plane with a unique task/image result. If Capture produces a background image instead of a measurement unit, use a verified native Store/record route before assuming FemtoAPI can read it. Do not take an unrelated latest unit from another acquisition.
5. Store the plane's measured/display Z, request ID, image/unit UUID, channel/dimensions and order in a manifest. Retrieve its pixels through the verified read-only path. A wrong/missing identity or invalid dimensions stop the sequence.
6. Stop on an uncertain move/capture/read without retry or automatic return. Reconcile before continuing. Never bypass native disabled controls or reuse the retired foreground runner.

This fallback is a separate acquisition adapter; it need not reproduce the vendor's native stack format. Offline registration can consume a well-defined Z,Y,X array and per-plane coordinate manifest. Keep pipelineReady=false until motion settling, capture completion, data correlation and cancellation are validated.
