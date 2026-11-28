# Game patches (RPCS3 patch format 1.2)

Copied to the console as `/data/rpcs3/patches/<TITLE ID>_patch.yml`; `patch_config.yml` goes to
`/data/rpcs3/patch_config.yml` and switches them on.

| Game | File | Patch | Source |
|---|---|---|---|
| Devil May Cry 4 (BLUS30092) | BLUS30092_patch.yml | Real-time game speed: MT Framework's `sMain::setFixedFrame` always stores 0, so the engine keeps its variable frame time (as on PC) instead of a fixed 1/60 s step; catch-up after a hitch capped at 4 frames. Optional speed patches 95% / 90% / 85% (one at a time; all off from 2026-11-28) replace the per-frame `mGlobalSpeed` multiplier. Below 100% the game runs slower than its streamed sound: cutscene voices run ahead of the picture (10% with the 90% patch, reported on v02.69) | rcps3 (reverse engineered here) |
| Tekken Tag Tournament 2 (BLUS31002 v1.00) | BLUS31002_patch.yml | Reduce input lag (2 frames) | RPCS3 community patch by WAZAAAAA |
