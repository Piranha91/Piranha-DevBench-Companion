# Notices and provenance

Piranha's DevBench Companion is licensed under the GNU General Public License, version 3 only
(GPL-3.0-only). See [LICENSE](LICENSE).

Copyright (C) 2026 Piranha.

## Where this material came from

Three of the skills (`devbench-in-game-testing`, `devbench-screenshots`, `skyrim-autopilot`), the
harness (`dbharness.py`, `sessionguard.py`, `selftest.py`) and its tests were
written by Piranha between 2026-08-31 and 2026-11-27 inside a development fork of
[houseCARL](https://github.com/Avick3110/houseCARL), a GPL-3.0-only project, and were moved here on
2026-12-03. They were additions of that fork: they were never part of upstream houseCARL, and no
houseCARL source code is included here. The per-component source revisions are in
`docs/MIGRATION-INVENTORY.md` of the source repository.

The machine lock (`idle_lock.py`) and its tests were written by Piranha between 2026-10-11 and
2026-11-27 as a private tool beside that fork and were never published. The run log (`runlog.py`), its
tests and `heldprocess.py` were written by Piranha and come from
[SkyWright](https://github.com/Piranha91/SkyWright) as of its commit `0b92a843` (2026-12-02). Both
were moved here on 2026-12-04 and changed as `docs/MIGRATION-INVENTORY.md` records.

The `skyrim-benchmarking` skill was written in this repository on 2026-12-07. The published sources
its rules rest on are listed, with links, in its `references/published-practice.md`; none of their
text is reproduced.

## Third-party projects this collection describes or drives

None of these is bundled. Each is installed separately and used under its own terms.

- **DevBench**, by alandtse (<https://github.com/alandtse/devbench>), GPL-3.0. The harness is a client of
  its localhost REST interface. `skills/devbench-in-game-testing/references/api.md` restates that
  interface from DevBench's own documentation and corrects it against measured behaviour; DevBench's
  documentation and `GET /api/tools` remain the authority.
- **Mod Organizer 2**, **SKSE**, and **The Elder Scrolls V: Skyrim Special Edition** (Bethesda
  Softworks). The harness starts them and reads and writes MO2 profile files; it contains none of their
  code or assets.
- **OBS Studio** (with its bundled obs-websocket) and **FFmpeg**, used for recording and for reading
  frames. The harness speaks obs-websocket's protocol and runs an ffmpeg binary the user supplies.

This is an independent third-party collection. It is not affiliated with or endorsed by the authors of
DevBench, houseCARL, Mod Organizer 2, SKSE, OBS Studio or FFmpeg, or by Bethesda Softworks.
