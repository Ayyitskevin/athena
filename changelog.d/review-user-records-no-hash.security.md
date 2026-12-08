- **A user record no longer carries the password hash.** Every user record
  read from the database held `password_hash`: the record an actor is, a route
  returns and a template renders, including the actor a bearer token resolves
  to. It stayed out of each answer only because that route's response model did
  not declare it, and some routes answer without a model. No answer was found
  to contain one (a scan of every response the test suite produces found
  none). The hash is now read by name, by the two places that check a
  password: signing in, and changing a password. `GET /users/me` likewise
  leaves out the token bookkeeping it used to rely on its model to remove.
