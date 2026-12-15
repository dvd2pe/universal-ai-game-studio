# GTA full-game reconstruction and reskinning contract
2026-12-15. Extends UNIVERSAL_VIDEO2GAME_MASTER_PLAN.md.

## Order of work
1. Establish a lawful, complete reference installation and verify playable reference: menus, free roaming, missions, save/load, audio, input and alternate actions. A public web port is diagnostic only until its edition, completeness and authorization are established.
2. Reconstruct the entire game in a native, editable Godot project. The 95-second scene is only the first acceptance slice, not the scope of completion.
3. Validate equivalence with synchronized gameplay videos and state/action traces; expand the coverage ledger to the complete game. Keep source-confirmed facts distinct from guesses.
4. Only then produce an independently designed reskin: original world, characters, vehicles, UI, audio, names, narrative and other expressive elements; use assets/code whose licenses permit the intended use. Reskinning alone is not a license to distribute GTA content or copy its protected expression.

## Separation
Game core: input/actions, camera, locomotion, vehicle dynamics, collision, NPC behavior, traffic, mission/state system, inventory, economy, save/load, streaming, audio event bus.
Content pack: replaceable IDs, geometry, textures, materials, animation rigs/clips, collision dimensions, map, UI, localization, audio, characters, narrative. Define stable interfaces and explicit migration/compatibility checks. Do not hardcode branded filenames into the core. Original reference material stays private and only used within authorization.
QA: compare identical input sequences across reference and replica; test alternative branches; then test a distinct licensed/original content pack against the same abstract invariants. A reskin should not require rewriting the core. Geometry/physics changes require new QA, not blind equivalence.
## Coverage gate
Inventory all content and all reachable menu/mission/state paths within a versioned scope, track unknowns, run tests for each, and report denominators. Static SSIM is not full gameplay. No green until demonstrated end-to-end.
## Current browser evidence
Run 49517154121 reached a loading screen with DFF/TXD/IFP requests. Run 49517729103 did not reproduce that transition: eight identical screenshots of the main menu. Treat the second run as a regression, not evidence of city loading. No full gameplay or offline mirror established.
