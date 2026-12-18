# Notes for agents

## Tooling

`make ci` runs what CI runs on a pull request, without the benchmark: `cargo fmt --check`, `cargo clippy` and `cargo test` for the workspace, and for the Python code in `python/` and `scripts/` `ruff check`, `ruff format --check`, `ty check` and `pytest`. `make format` fixes what the formatters can fix.

Everything Python runs through `uv`, from `python/`: `uv --directory python run pytest`. Its configuration is `python/pyproject.toml`. `uv run` builds the native module anew when the binding or the library has changed, so there is no build step to remember.

`.github/workflows/release.yml` runs release-please: it keeps a release pull request open, and merging that publishes the crate to crates.io and the Python package to PyPI. `.github/workflows/wheels.yml` builds the wheels and the source distribution for it, and runs on a pull request that changes how the package is built.

The two repositories notify each other with `repository_dispatch` events, sent as the GitHub App of `PR_BOT_CLIENT_ID`. A release here sends `subsumes-released` to subsumes-benchmark, which pins its adapters to it in a pull request. When subsumes-benchmark updates `comparison/comparison.json` on `main`, it sends `comparison-updated` here, and `.github/workflows/benchmark-comparison.yml` opens a pull request that refreshes the README benchmark charts/results and pins the corpus in the `Makefile` when the comparison is for a newer release.

The release pull request raises the versions. Never change the version in `Cargo.toml`, `python/pyproject.toml`, `python/uv.lock` or `.release-please-manifest.json` by hand.

## Running the benchmark

The benchmark is the package `subsumes-benchmark` at the version that the `Makefile` pins, which `uvx` fetches: it holds the corpus of that version and the runner. `make corpus` unpacks the corpus into `benchmark/`. The runner drives the library through `harness adapter`, which it builds from the working tree first, and writes the run to `target/results/harness/`.

- **`make benchmark`** checks the cases of the corpus one after the other, prints how the run went, and fails on a wrong verdict or an error. Use it whenever the time of the checks matters: to measure speed, or for results whose times are held against those of another run. CI runs it this way.
- **`make benchmark JOBS=8`** checks eight cases at once and is several times faster. Use it when only the verdicts matter, such as to see that a change loses none. The times in its results are no more than a hint, since the checks share the machine.
- **`make benchmark-comment DIFF="--base <folder>"`** holds that run against another one, such as a copy of `target/results/harness/` from before a change, and writes `target/benchmark-comment.md`. It fails besides on a check that the other run decided and this one does not.

What a case, a task and a wrong answer are, and how a run is scored and reported, is decided in the benchmark. Change it there, release it, and raise the pin here.

## The README

GitHub, crates.io and PyPI share the root `README.md`. Ask the user before you change it, and say what you would change and why.

## The Python package

`python/` holds the binding: the crate in `python/src/` is the native module `subsumes._native`, and `python/subsumes/` is the package that users import. [DESIGN.md](DESIGN.md#python) has its API and the reasons for it.

- The native module is one function that returns plain values. The verdicts, the reasons and the exception are classes of the package, in Python.
- A check that the library cannot decide returns `Unknown` and raises nothing. A reason that the crate gains needs a class in the package and an arm in the native module.
- What the library decides is tested in the crate. The tests in `python/tests/` cover the binding and CLI.
- `python/LICENSE` links to `LICENSE` so that the wheels carry the licence.
- `a` is the schema that should accept everything and `b` the one whose instances must be accepted, in every name: `subsumes(a, b)`, `Side`.

The command line in `python/subsumes/_cli/` runs with the standard library and the binding on Python 3.12 and later. Both `subsumes` and `python -m subsumes` call the same entry point. In a change, backward is `subsumes(new, old)` and forward is `subsumes(old, new)`.

## The action

`action.yml` runs `subsumes diff --github` from the matching release of the Python package. CI and the action tests use the package in the checkout. See [DESIGN.md](DESIGN.md#github-action).

- Keep comparison, compatibility policy and diagnostics in the shared CLI modules. The flag enables annotations, summaries and outputs through `subsumes._cli.github` and Markdown rendering through `subsumes._cli.markdown`. The workflow resolves the event, fetches a missing base commit and manages PR comments. The CLI never fetches.
- Paths, examples and messages come from untrusted files. Escape them for the output format and never let a file supply the beginning of a log line.

## Python conventions

For the code in `python/` and `scripts/`:

- Use the narrowest practical type.
- `Sequence[T]` for variable-length collections. Use `tuple[...]` only for fixed-length positional data like `tuple[str, int]`, or where you actually need tuple behaviour. Don't write `tuple[T, ...]`.
- `Literal[...]` for small closed sets instead of bare `str`.
- PEP 695 type parameters: `def f[T: Base](x: T) -> T`, not a separate `TypeVar`. Applies to generic classes, functions, and aliases.
- Don't annotate with `dict` or `Any` when it is not really necessary. Don't annotate with `Any` when a better type is available or would be easy to create; a `dataclass` is usually that better type. JSON values are `subsumes.Json`.
- Dataclasses for data holders instead of hand-written `__init__` and `__repr__`.
- `match` for closed-set dispatch on a `Literal` or a sealed class hierarchy, with a `case _: assert_never(x)` arm, so exhaustiveness is a typecheck failure rather than a silent fall-through.
- Classmethod factories over module-level constructors: `ClassName.create(...) -> Self`, not `_create_class_name(...)`.
- Docstrings use Google style. Omit types from `Args`/`Returns` and skip `Raises` unless crucial.
