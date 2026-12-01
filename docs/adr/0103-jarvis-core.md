# ADR-103: The Jarvis core

## Context
Steady asked to replace the bottom Jarvis bar with a real Jarvis interface: a holographic
orb with idle / listening / thinking / speaking states; clicking it opens the panel; push
to talk and typing; a performance-mode toggle.

## Decision
- `JarvisCore`: a small WebGL orb (wireframe core, glass shell, three segmented rings,
  220 particles from a seeded generator) at the bottom centre. Each state is driven by
  something real: listening = the microphone is open; thinking = a question or command is
  in flight; speaking = a spoken reply is playing, and the core pulses with that audio's
  measured loudness; otherwise idle (slow breathing).
- Clicking the orb opens the Jarvis panel (`#jarvis-console`): typing, Ask, Send (a
  command through planning, policy and approvals), hold-to-talk mic, voice replies
  (ElevenLabs, capped, off by default) and the **Performance** toggle.
- Performance mode (default on phones and touch devices, remembered per browser) draws
  the orb in SVG/CSS instead of a second WebGL canvas.
- The orb is hidden in replays and in client share views.
