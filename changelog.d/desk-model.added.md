- **The desk declares its answer.** `GET /desk` is served through one model,
  `DeskOut` (`aegis/desk_models.py`), so the OpenAPI documents describe the
  most-read agent answer for the first time, lane by lane, and
  `GET /desk/ready` and `GET /office` are served through the same models as
  the desk's `work.ready` and `office`. The model declares the desk's own
  parts (its sections, each lane's bounds, and the rows the desk builds
  itself) and carries the rows other surfaces build as they built them. A
  reader gets the same bytes as before, key for key; a test holds that, and
  the response-field guard fails the suite if the model ever drops a key.
  `docs/DESK.md` gains "Every field, as served", a field reference generated
  from the model by `scripts/generate_agent_api.py`, whose `--check` fails
  when the two disagree.
