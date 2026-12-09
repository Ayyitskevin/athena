- **The dropped-field guard no longer blames the wrong endpoint.** FastAPI
  remembers an endpoint's file and name under its function's memory address
  and never forgets it. The test suite makes and releases an app per test, so
  a route function is often made where another died, and the guard then
  reported its drops under the dead function's name: a drop could be matched
  against the wrong entry of the known list, and one run in CI failed that
  way. The guard now names an endpoint from the live function.
