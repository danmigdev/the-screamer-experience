# #363 | Control continuity

The previous tests covered saved key mappings and per-entry cameras but only drove headless sessions on autopilot. Check controller availability without capturing user input. Follow the actual input and mapping paths. Test device loss, dead zones, focus, held actions and rebinding conflicts on synthetic inputs where safe. Do not equate synthetic events or driver presence with physical driving. Keep default settings and input paths intact. Scope any changes to reproducible issues. Preserve saved profiles and production menu gating.

## Implementation and checks

Losing foreground focus could leave smoothed steering or pedals active. Polling a previously held button after reconnect could introduce another gear change, reset or start action. The local S2 input path now clears continuous controls on focus loss. It accepts steering and pedals immediately on return, but synchronizes one-shot buttons to the sampled state until the next press. The same synchronization applies on device changes and restarts.

The 547 native driving checks passed, including synthetic focus changes, held controls, disconnection, reconnection, fresh presses and restarts. Profile tests covered binding validation and persistence. A read-only XInput capabilities query found no device in any of the four slots on this machine. A physical pad, hot-plug during driving, steering feel and recovery on real hardware remain open. No user key events were captured.
