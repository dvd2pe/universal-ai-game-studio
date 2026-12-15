# GTA gameplay comparison delivery gate

The requested video is an actual synchronized comparison of the original authorized reference and native Godot replica, not a reconstruction rendered from the reference video itself.

## Required inputs
- Original playable game or authorized reference capture; document exact edition.
- Native replica capture; record commit and asset manifest.
- Same initial state, controls, timing, camera, resolution and game settings.
- Both streams at measured native 60 FPS for a 60 FPS claim; otherwise report actual capture FPS and do not invent intermediate frames.
- Preserve audio tracks when present and compare audio separately.

## Delivery
- Side-by-side MP4, 15/30/60-second sequences, synchronized timeline.
- Per-frame and per-region SSIM, motion, action/state agreement, audio alignment and coverage.
- Full-frame native score separate from static scene and diagnostic metrics.
- Benchmark report with sample counts, worst regions, regressions, elapsed time and provenance.
- No successful mirror claim until authorized complete asset manifest plus offline launch and real gameplay test pass.

## Current receipt
Run 49516295307: HTTP 200; WebAssembly, 12 MP3 and one IFP successful responses; 6 sampled canvases, 2 distinct hashes, 5 identical post-start samples. Non-black rendering but gameplay not verified. Public port identifies itself as breadb web port v1.1.3, unaffiliated with Rockstar. No original files acquired.
Run 49516785829: visual startup diagnostic, pending receipt.

## Updated acceptance — 2026-12-15
User now requests SSIM >= 0.90 for synchronized gameplay video. This supersedes 0.95 as the current milestone, not as evidence of completion. Report native full-frame mean and worst frame/region; retain no-regression policy and independent behavioral tests. No static-only or interpolation metric may satisfy gameplay gate. Run 49519255398 reached actual introductory cutscenes (Marco's Bistro and Vice City airport), but timed out after 15 framebuffer samples. No interactive control verified; no mirror. Low-resolution startup probe added to reduce CPU software rendering cost. Authorized source files remain necessary for a complete private editable installation.

## Cinematic coverage and state separation
Preserve introductory videos, in-engine intro scenes, mission cutscenes, dialogue, scripted camera/animation, audio and gameplay transitions. Inventory and distinguish prerecorded media from real-time cinematic scenes; verify rather than assuming either implementation. State ledger: boot/video/menu/loading/in-engine cinematic/interactive free roam/interactive mission/pause/transition/unknown. Record timestamps, scene and event IDs, camera, inputs, animation and audio provenance. Cinematic skip is optional for targeted diagnostic runs only, never a substitute for cinematic coverage or an instruction to remove content. Require separate synchronized SSIM >= .90 native comparisons for cinematics and interactive gameplay; do not aggregate cinematic scores to conceal gameplay failures. In-engine cinematics must be editable scene/animation/script assets, not prerecorded replicas. Verify transitions and input handover with observable state and motion; changing frames alone are insufficient. No original asset acquisition or offline mirror claimed. Current run 49521458686 still in progress at last inspection.
