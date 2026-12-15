# Causal gameplay reconstruction — acceptance contract

Asset-first, event-first, neural fallback. Catalog every installation file, including unknown formats, and preserve provenance. For classic Vice City index IMG/DIR, IDE/IPL, DFF/TXD, COL, IFP, SCM, GXT, CFG/DAT, audio and executable/runtime components. Never infer exact input or source linkage from RGB alone.

Each event record must include time interval, persistent entity ID, observed state, input/event candidates, asset and logic references, animation state, audio event, transform and confidence/evidence type. Distinguish observed, inferred, source-confirmed and runtime-confirmed. Missing media or input trace is an explicit unknown, never a pass.

Reconstruct with authorized source assets where available; independent behavior implementation; neural reconstruction for missing geometry only. Keep source assets private. Verify deterministic replay and alternative user input branches; evaluate visual SSIM per region/frame, action and state equivalence, animation timing, physics, audio identity/timing and save/restore. Green requires actual tests for the specified scope. Preserve accepted checkpoints; isolate failures and retry changed hypotheses.

## Verified local prototype
- Reference SHA256 fd699bb060821997b2ed4b7a5e0e21465e6e8454075e4deefd772011c2b1556f, 95 s, 2375 frames, 25 FPS, **no audio stream**.
- 13 entity groups, 6 sampled visual segments, 52 candidate asset links, 0 runtime-confirmed links; graph build 0.09426 s.
- Synthetic catalog test 11/11 assertions in 0.11621 s, including IMG/DIR references, IDE/IPL model ID, script/audio role and unknown-file retention.
- Godot 4.4.1 headless command/state fixture 13/13 assertions in 0.75 ms net, deterministic replay, acceleration, wheel transform, brake, station state, exit guard, animation selection, synthetic audio start/pitch/stop. Animation resources are placeholders without motion tracks; no original audio, no physics equivalence. ObjectDB cleanup warning at exit.
- Original installation not available in current container; exact input, audio, scripts and runtime draw calls not captured. No new GTA SSIM or playable equivalence claim.
- Local deliverable: gta_causal_pipeline.zip (source, event graph, candidates and receipts).
