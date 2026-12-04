# ADR-144: walk up to a desk inside a floor

## Status
Accepted. This finishes the "Not done" item in ADR-132.

## Decision
- **You keep walking after a door.** Walking into a staffed building's door puts you inside its
  floor, still in walk mode. The door opens onto the first floor that has agents. Before, it
  opened onto the ground floor even when nobody worked there.
- **The room is built from the floor's real agents.** The desks, robots and walls match the
  Office layout exactly: one desk per agent, 6 apart. Desks and robots block you, the same way
  buildings do on the street.
- **Walk up to a desk.** Stand in front of a desk, facing it, and a card names that agent and
  shows its current task from the snapshot. Press **E** or Enter, or tap the card, to open the
  agent's panel with its real feed.
- **Leaving.** Walk out through the middle of the front wall and you are back on the street at
  that building's door, facing away from it. **Sky** while inside goes to the orbit view of
  the floor. **Walk** from a floor view starts you inside the door.
- **Camera.** Indoors it sits over your shoulder, aimed at monitor height, and your walker
  turns see-through so it never hides a screen. On a phone it sits further back so a whole
  monitor fits in the narrow view.
- **Layout.** While walking, the floor's side panel steps aside, because the desks are the
  list. The "Do this next" strip hides while walking and comes back in the sky view.
- **Test hooks.** `__cityRoom()` returns the room (desks, walls, door) or `null` on the street.
- **Rule Zero.** Nothing invented. The room, the names and the tasks all come from the real
  snapshot. Your walker is the only thing that moves without an event, as on the street.

## Tests
- `apps/city/test/city.test.ts` "walk up to a desk (ADR-144)" covers:
  - the desk layout;
  - facing a desk versus passing it;
  - desks and walls blocking;
  - the door out;
  - E opening only while walking at a desk;
  - Walk from a floor staying on that floor.
- `test_city_ui.py::test_walk_mode_is_free_roam_with_collision_and_doors` walks in through a
  door, up to a desk, presses E to open the agent panel, then walks out the front.
- `city_shots.py::test_desk_walk_shots` takes the desktop and phone screenshots in
  `docs/city-shots/144-desk-walk/`.
