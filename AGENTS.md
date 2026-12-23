# bsed

- Use the Blood toolchain pinned in `package.blood`. See `blood guide`,
  `blood guide bytes`, and `blood guide std` for syntax and signatures.
- Run `just test` before handing off. Add a regression case when changing
  semantics. Compare raw bytes, including missing final line feeds.
- Keep the editor streaming. Do not wait for EOF unless the address or
  command needs it. Do not shell out to another sed from the implementation.
- Work locally. Forge is the canonical remote. Leave publication, GitHub
  mirroring, and release tooling to the owner; do not use gh or fh.
