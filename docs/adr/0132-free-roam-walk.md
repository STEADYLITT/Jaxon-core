# ADR-132: walk mode is free roam

## Status
Accepted. Replaces the on-rails street walk of ADR-060.

## Decision
- **Controls:** walk anywhere, like a third-person game:
  - W/S or ↑/↓ walk;
  - A/D step sideways;
  - ←/→ or a mouse/finger drag turns and looks;
  - Shift runs.
- **Phone:** an on-screen joystick (`#vstick`, bottom left) walks, and pushing it to the
  edge runs. A drag elsewhere looks around. It shows on touch screens and small windows.
- **Camera:** it follows behind and a little above a visible walker (you).
- **Collision:** the CEO tower and every department building block the way. Moves are taken
  in small steps, so a fast or slow frame can't tunnel through a wall. The city's edge is
  a wall too.
- **Doors:** walk into a staffed building's front door and you're inside its floor (the
  Office view). There you can click an agent's desk monitor to see its screen (ADR-114).
- **Walk/Sky toggle:** `#walk-toggle` reads "Walk" from the sky and "Sky" while walking. The
  orbit view is unchanged.
- **Test hooks:** `__cityWalk()` returns `{x, z, yaw, pitch, run, moving}`. Also
  `__cityRoamTo(x, z, yaw)`, `__cityDoors()`, `__city.walking` and `__city.focus`.

## Not done
Walking inside a floor to an agent's desk: inside, you click the monitor instead.

## Tests
`test_city_ui.py::test_walk_mode_is_free_roam_with_collision_and_doors` covers walking,
turning, the camera height, the tower blocking you, a door taking you inside, and Sky.
