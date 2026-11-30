- **The lean desk leaves out a lane with nothing in it.** `my_desk` (and
  `GET /desk?lean=true`) no longer carries the bounds of each empty lane
  under `asks` and `work`: a lane absent from the lean desk is empty, as a
  key absent from it is null. A new seat's idle desk goes from 1,558 bytes to
  643. A script that indexes a lane of the lean desk must read an absent lane
  as empty. The full desk (`explain=true`, `GET /desk`) carries every lane,
  as before.
