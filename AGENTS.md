# bsed

- Use the Blood toolchain pinned in `package.blood`. See `blood guide`,
  `blood guide bytes`, and `blood guide std` for syntax and signatures.
- Run `just test` before handing off. Add a regression case when changing
  semantics. Compare raw bytes, including missing final line feeds.
- Keep the editor streaming. Do not wait for EOF unless the address or
  command needs it. Do not shell out to another sed from the implementation.
- Forge (`git@src.rest:cat/bsed.git`) is canonical. Deliver landed changes,
  not just local commits or open reviews. Unless asked to keep work local,
  run `forge attest HEAD`, verify the result with `forge verify HEAD`, and
  use `forge push` (not `git push`) to include CI and review notes. Land any
  review with `forge land` and verify the commit is on remote `main` before
  reporting completion. The lead handles integration and delivery; workers
  in isolated snapshots return their changes to the lead.
