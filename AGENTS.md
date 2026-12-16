# Agent instructions: repository root

For coding agents. People start at [README.md](README.md). A procedural `.vmap` map generator for VCMI (Heroes of Might and Magic III) backed by a 159-map corpus. Same seed always gives the same map.

Load `vcmi-mapgen` for the full module and CLI map, `vcmi-mapgen-maps` for domain formats, object identity, segmentation, and rendering, and `vcmi-mapgen-pipeline` before adding or changing a pipeline step or `cli/` subcommand.

## Tooling (load-bearing)

- Run everything via `uv`: `uv run python -m vcmi_mapgen.<module> [...]`. Never `pip install` or assume a system interpreter.
- `make check` is the gate (`make lint` + `make test`). The pre-commit hook runs only `make lint`, so run `make test` yourself before committing a behavior change.
- `make sweep` runs the slow seed sweep; `make golden` checks golden map hashes.
- Determinism: every random draw comes from a seeded `random.Random`. Never introduce unseeded randomness or time.
- CLI reference: `uv run python -m vcmi_mapgen.cli --help` (and `README.md` and `docs/commands.md` for common invocations). Rendering tests skip when local VCMI H3 LOD files (`VCMI_HOME`) are absent.

## Layout

- `vcmi_mapgen/`: `cli/`, `core/`, `vcmi/`, `corpus/`, and `renderers/`. See `docs/architecture.md` and each subtree's `AGENTS.md`.
- `data/`: `corpus/`, `catalog/`, and `pp/` priors and golden hashes.
- `out/`: transient renders and maps (gitignored).
- `vcmi-h3m-format-reference/`: verbatim VCMI C++ `.h3m` sources (`docs/vcmi-h3m-format-reference.md`).

## Rules (load-bearing)

- **`Catalog` (`core/catalog.py`) is the only way `core/` learns about objects.** `core/` imports nothing from `vcmi/`, `corpus/`, or `renderers/`. `VcmiCatalog` (`vcmi/catalog/adapter.py`) backs it from `data/catalog/taxonomy.json` and `data/catalog/leaf_meta.json` (re-derived via `regen-ontology`). When `core/` needs new object data, add a `Catalog` method and extend the ontology; never let the corpus decide object identity, mask, or category.
- **Keep generated artifacts in `out/`.** Do not copy them into VCMI's `Maps/` folder.
- **Farrier and local skills:** Farrier generates `.claude/skills/` folders marked `generated_by: farrier` (edit `farrier source <file>`, then `make agent-install`). `vcmi-mapgen`, `vcmi-mapgen-maps`, `vcmi-mapgen-pipeline`, and all `AGENTS.md` files live in this repo and are edited in place (`[code-review]` in `.agent-checks.toml` configures the reviewer).
- **Update docs on rename or deletion:** When renaming, moving, or deleting a module, class, function, or CLI subcommand, grep `AGENTS.md` files, `README.md`, `docs/how-it-works.md`, `docs/commands.md`, `docs/architecture.md`, and skill sources and fix every hit in the same change.
