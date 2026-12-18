<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/georg-wolflein/subsumes/main/assets/banner-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/georg-wolflein/subsumes/main/assets/banner-light.svg">
    <img src="https://raw.githubusercontent.com/georg-wolflein/subsumes/main/assets/banner-light.svg" alt="subsumes" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://crates.io/crates/subsumes"><img src="https://img.shields.io/crates/v/subsumes.svg" alt="crates.io"></a>
  <a href="https://docs.rs/subsumes"><img src="https://img.shields.io/docsrs/subsumes" alt="docs.rs"></a>
  <a href="https://pypi.org/project/subsumes/"><img src="https://img.shields.io/pypi/v/subsumes.svg" alt="PyPI"></a>
  <a href="https://github.com/georg-wolflein/subsumes/actions/workflows/ci.yml"><img src="https://github.com/georg-wolflein/subsumes/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/georg-wolflein/subsumes/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT License"></a>
</p>

A fast, sound JSON Schema inclusion checker for **Rust** and **Python**: **does schema A accept every instance valid under schema B?**

If it does, A _subsumes_ B. Use it to verify that a schema change is backward compatible — for APIs, stored JSON records, or [LLM structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs) — without re-validating existing data.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/georg-wolflein/subsumes/main/assets/benchmark-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/georg-wolflein/subsumes/main/assets/benchmark-light.svg">
    <img src="https://raw.githubusercontent.com/georg-wolflein/subsumes/main/assets/benchmark-light.svg" alt="Benchmark comparing subsumes against RWG, jsoncompat, Confluent Schema Registry, and jsonsubschema on tasks solved correctly over time and wrong verdicts" width="100%">
  </picture>
</p>

<!-- benchmark_caption:start -->

<p align="center">
  <i>Measured on <a href="https://github.com/georg-wolflein/subsumes-benchmark">subsumes-benchmark</a> (<a href="https://github.com/georg-wolflein/subsumes-benchmark/releases/tag/v0.11.0"><code>v0.11.0</code></a>, 19,712 labelled draft 2020-12 schema pairs).</i>
</p>

<!-- benchmark_caption:end -->

<details>
<summary>Results table</summary>

<!-- benchmark_table:start -->

| Checker | Version | Correct | Wrong | 50% within | 90% within |
| --- | ---: | ---: | ---: | ---: | ---: |
| **subsumes (Rust)** | 0.5.0 | **93.5%** | **0.0%** | **82.7 µs** | **1.9 ms** |
| **subsumes (Python)** | 0.5.0 | **93.5%** | **0.0%** | 138 µs | 3.1 ms |
| [RWG](https://gitlab.lip6.fr/benali1/refutationalnormalizationforjsonschema) | 8064ad8 | 78.8% | 9.3% | 2.2 ms | — |
| [jsoncompat (Rust)](https://github.com/ostrowr/jsoncompat) | 0.6.0 | 76.6% | **0.0%** | 446 µs | — |
| [jsoncompat (Python)](https://github.com/ostrowr/jsoncompat) | 0.6.0 | 76.6% | **0.0%** | 711 µs | — |
| [Confluent Schema Registry](https://github.com/confluentinc/schema-registry) | 8.4.1 | 54.4% | 44.5% | 1.7 ms | — |
| [jsonsubschema](https://github.com/IBM/jsonsubschema) | 0.0.8 | 38.3% | 15.4% | — | — |

<!-- benchmark_table:end -->

</details>

> [!WARNING]
> `subsumes` is still in beta. Until version 1.0, the API may change from one minor version to the next.

## Highlights

- **Fast enough to run on every commit.** Solves 50% of benchmark checks in <code><!-- subsumes_p50:start -->82.7 µs<!-- subsumes_p50:end --></code> and 90% in <code><!-- subsumes_p90:start -->1.9 ms<!-- subsumes_p90:end --></code> (<code><!-- subsumes_python_p90:start -->3.1 ms<!-- subsumes_python_p90:end --></code> in Python).
- **More complete, with zero wrong answers:** decides **<!-- subsumes_correct:start -->93.5%<!-- subsumes_correct:end -->** of `subsumes-benchmark` with **<!-- subsumes_wrong:start -->0%<!-- subsumes_wrong:end --> incorrect verdicts**. Whenever the answer depends on something not modelled exactly, it returns `Unknown` with a reason rather than guessing.
- **Concrete counterexamples:** every `No` verdict carries a JSON instance that is valid under B and rejected by A.
- **[JSON Schema draft 2020-12](#schema-support)**, including recursive references, `oneOf`, `if`/`then`/`else` and `unevaluatedProperties`.
- **Pure Rust** with no external solver. The Python package wraps the same engine with no Python dependencies, ready to check [Pydantic](https://docs.pydantic.dev/) models via `Model.model_json_schema()`.

## Getting started

### Rust

```shell
cargo add subsumes serde_json
```

```rust
use serde_json::json;
use subsumes::{Verdict, subsumes};

let new = json!({"type": "integer", "minimum": 0});
let old = json!({"type": "integer"});

match subsumes(&new, &old)? {
    Verdict::Yes => println!("compatible"),
    Verdict::No { counterexample } => println!("no longer accepted: {counterexample}"), // -1
    Verdict::Unknown { reason } => println!("could not decide: {reason}"),
}
```

### Python

```shell
pip install subsumes
# or: uv add subsumes
```

```python
from subsumes import No, Unknown, Yes, subsumes

new = {"type": "integer", "minimum": 0}
old = {"type": "integer"}

match subsumes(new, old):
    case Yes():
        print("compatible")
    case No(counterexample):
        print("no longer accepted:", counterexample)  # -1
    case Unknown(reason):
        print("not decided:", reason)
```

Schemas are plain Python JSON values (e.g. from `json.load` or Pydantic's `Model.model_json_schema()`). In a boolean context, `Yes` is truthy, `No` is falsy, and `Unknown` raises a `TypeError` so an undecided check never silently passes for an answer.

### Command line

Use [uv](https://docs.astral.sh/uv/) to compare two files or check changes against a local Git revision.

```shell
uvx subsumes check old.json new.json
uvx subsumes diff --base origin/main 'schemas/**/*.json'
```

After `pip install subsumes`, run `subsumes` or `python -m subsumes` directly. Only `diff` needs Git. It compares the working tree with `HEAD` by default. Quote the glob so it also matches deleted files. Added and deleted files are reported without failing the check.

Both commands report whether the new schema still accepts every old instance (backward) and whether the old schema accepts every new instance (forward). Choose which to require with `--compatibility backward` (the default), `forward`, `full` or `none`. Use `--unknown warn` to allow undecided checks.

Exit code `0` means the requirements passed, `1` means a compatibility requirement failed, and `2` means an input or execution error.

### GitHub Action

Save this workflow as `.github/workflows/schema-compatibility.yml` to check schema changes in pull requests. Change `files` to match your standalone JSON Schema draft 2020-12 files. To check several patterns, pass one per line using a YAML `|` block.

```yaml
name: Schema compatibility
on: pull_request

permissions:
  contents: read

jobs:
  schema-compatibility:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - uses: georg-wolflein/subsumes@v0.6.0
        with:
          files: schemas/**/*.json
```

The action compares schemas with the pull request’s base commit and writes the report to the job summary. By default, changed schemas must remain backward compatible. Set `compatibility` to `forward`, `full` (both directions), or `none` (report only) to change that requirement. The action reports added and deleted schemas without failing the check. Set `unknown: warn` to allow undecided checks.

To also post the report on the pull request, set `comment: true` under `with` and add `pull-requests: write` under `permissions`. Fork pull requests still get the job summary.

[View subsumes on GitHub Marketplace](https://github.com/marketplace/actions/subsumes).

## Verdicts and configuration

Every check returns one of three verdicts:

- **`Yes`**: Every instance valid under B is also valid under A.
- **`No`**: Some instance is valid under B but invalid under A, returned as `counterexample`.
- **`Unknown`**: The library could not decide and provides a reason:
  - **`Unsupported`**: The answer depends on an [unsupported construct](#schema-support) (reports which schema and location).
  - **`Budget`**: The check ran out of its deterministic step budget (default 10 million steps).
  - **`Unrepresentable`**: A does not subsume B, but the library found no counterexample that fits in a JSON value (e.g. a number between adjacent floats, or a value nested deeper than 127 levels).

Invalid schemas (non-schema roots, unsupported dialects, malformed keywords, or unresolved `$ref`s) return `Err` in Rust and raise `SchemaError` (a `ValueError` subclass) in Python. A schema must stand on its own — bundle multi-file schemas before checking.

To adjust the work budget or regular expression dialect:

- **Rust:** `Checker::new().budget(100_000_000).regex_dialect(RegexDialect::Rust).subsumes(&a, &b)`
- **Python:** `subsumes(a, b, budget=100_000_000, regex_dialect="rust")`

## Schema support

`subsumes` reads draft 2020-12, asserts `format` and uses ECMA-262 regular expressions by default. An unsupported construct only matters if the answer depends on it. For example, a schema with `uniqueItems: true` still subsumes itself.

<details>
<summary>Unsupported constructs</summary>

- `uniqueItems: true`, `maxContains` and `minContains` of two or more.
- `unevaluatedProperties` and `unevaluatedItems` in a schema that refers back to itself without passing through a property or an array item.
- Patterns with lookaround, backreferences or word boundaries (`\b`, `\B`), and ECMA-262 patterns with group modifiers such as `(?i:a)`.
- Formats outside the list below.

</details>

<details>
<summary>Formats and regular expressions</summary>

Of the formats that draft 2020-12 [defines](https://json-schema.org/draft/2020-12/json-schema-validation#section-7.3), these are supported (a check whose answer depends on an unchecked format or one of the exceptions returns `Unknown`):

- [x] `date-time` (except second 60, which depends on leap seconds)
- [x] `date`
- [x] `time` (except second 60, which depends on leap seconds)
- [x] `duration` (except lower-case letters such as `p1d`, which the ABNF grammar allows and validators reject)
- [ ] `email`
- [ ] `idn-email`
- [ ] `hostname`
- [ ] `idn-hostname`
- [x] `ipv4`
- [x] `ipv6`
- [x] `uri`
- [x] `uri-reference`
- [ ] `iri`
- [ ] `iri-reference`
- [x] `uuid`
- [ ] `uri-template`
- [x] `json-pointer`
- [x] `relative-json-pointer`
- [ ] `regex`

`pattern` and `patternProperties` use ECMA-262 with the `u` flag. For the Rust [`regex` dialect](https://docs.rs/regex/latest/regex/#syntax), which Pydantic uses by default, use `Checker::new().regex_dialect(RegexDialect::Rust)` in Rust or `subsumes(a, b, regex_dialect="rust")` in Python.

</details>

<details>
<summary>Numbers and precision</summary>

Numbers are compared exactly. For example, `0.0075` is a multiple of `0.0001`, and `1.0` is an integer. A `Yes` covers numbers of any precision.

A schema reaches the engine as a `serde_json` value. Parsing may already have rounded a number that exceeds the precision of a 64-bit integer or float. From 2⁵³ onwards, a float stands for the exact integer it holds. For example, `9.223372036854776e18` represents 9223372036854775808.

A `No` always includes a representable counterexample. If the only counterexamples the checker finds lie between adjacent floats and cannot be represented exactly, it returns `Unknown`.

</details>

## How it works

`subsumes` implements *refutational normalization* — the algorithm of Baazizi, Colazzo, Ghelli, Sartiani, and Scherzinger, "[JSON Schema Inclusion through Refutational Normalization](https://arxiv.org/abs/2603.25306)" — normalizing `allOf: [B, not A]` into canonical conjunctions to either refute satisfiability (`Yes`) or construct a counterexample (`No`). Correctness and speed are benchmarked continuously on [`subsumes-benchmark`](https://github.com/georg-wolflein/subsumes-benchmark), where every `No` counterexample is independently validated against both schemas.

## License

Licensed under the [MIT License](https://github.com/georg-wolflein/subsumes/blob/main/LICENSE).
