# Universal Video2Game — architecture and GTA-first execution
Date: 2026-12-15

## Objective
GTA Vice City is the first reference/teacher, not the final product. The end goal is to generate an editable, playable game from a video of a different (possibly AI-generated or nonexistent) game plus optional rules. A visually accurate replay alone is not a game.

## Two strictly separated tracks
1. **Teacher / asset-assisted (current priority)**: authorized original installation, full recursive file inventory (including unknown files), archive contents, asset dependency graph, runtime capture of inputs, object IDs, poses, camera, scripts, physics, collision, animation, UI, sound, state, draw calls where supported. Use known assets rather than reconstructing them unnecessarily; reimplement behavior independently where necessary. Source material remains private; no distribution or reuse beyond authorization. Target native Godot 3D / Defold 2D.
2. **Student / video-only (after teacher reference)**: accepts video, optional rules and lawful generic asset library. Original GTA files, teacher traces, exact poses and labels withheld from inference; compare after inference. Separate training, tuning, and held-out videos/scenes/games. No reference-frame injection, memorized replay or teacher leakage. Validate on a different game not previously analyzed, then an invented video environment.

## Shared intermediate representation
Persistent entity ID, geometry/texture/material/rig, transforms, collision, animation and state machine; world/scene graph; temporal event graph including inputs, triggers, preconditions, state transitions, audio and render changes. Each field records provenance (observed / inferred / generated / source-confirmed / runtime-confirmed), uncertainty and source hash. Inputs inferred from video are hypotheses, not exact known commands. Unobserved geometry and behavior can be generated but must be distinguished from evidence.

## GTA first: prioritized critical path
- P0: discover authorized installation and validate edition, archive and content integrity. IMG/DIR, DFF/TXD, IDE/IPL, COL, IFP, SCM, GXT, CFG/DAT, audio streams and indexes, executable/runtime. Map asset references and resolve missing dependencies. Never publish original assets on public GitHub.
- P0: reproduce the recorded 95-second scene with persistent object IDs and source-confirmed resources. Admiral model, buildings, road, sky, HUD, camera, lighting, audio, scripts, animations, physics. If sources missing, use reconstructed candidates explicitly labeled as approximations; no false PASS.
- P0: native end-to-end rendering and deterministic replay; additionally execute alternate inputs (drive/steer/brake/exit/walk, collisions, camera, UI, save/load, etc.) and compare to original execution. Capture audio-inclusive and diverse-view reference where available.
- P1: expand to all menus, missions, map and gameplay; build independent held-out benchmarks.
- P2: video-only reconstruction against sealed teacher data, then unseen game and new fictional world.

## Cycle of Greens
Green only after real end-to-end test within the stated scope; yellow only partial evidence; red untested/failed/blocked. Distinguish tool qualification from game acceptance. SSIM >= .95 target for every comparable frame and region (intermediate .85/.90), plus state/action, physics, animation, audio, scene consistency, novel viewpoint, interaction and save/restore equivalence. Native metrics and diagnostic 2D/projective metrics remain separate. Use identical input budgets and comparison split for deltas, protect per-region/frame winners, maintain best accepted checkpoint, report time and measured delta/minute. Retry with changed hypotheses, stop redundant experiments if stagnating, replace tools by demonstrated improvement. No invented ETAs. No bridge; GitHub for code/evidence; Modal GPU only if credit guard and authorized input availability permit, no new spending. No claims of continuous work unless a real runner is executing it.

## Current known limitations
Original installation and Admiral DFF/TXD not verified available. Reference video has no audio stream or exact input trace. Existing reconstructed meshes, scene classification and synthetic causal tests do not establish GTA equivalence. Keep these gates red until actual evidence. Never confuse synthetic fixture or similarity to prior replica with similarity to original.
