- **The most complex functions may not grow.** `tests/complexity_ceilings.toml`
  records the 17 runtime functions whose McCabe complexity is over 20, each
  with the number it may not pass, and a test holds them: a new function may
  not pass 20, a listed one may not pass its number, and a split lowers the
  number with it.
