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
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT License"></a>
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

<p align="center">
  <i>Measured on <a href="https://github.com/georg-wolflein/subsumes-benchmark">subsumes-benchmark</a> (<code>v0.10.2</code>, 19,432 labelled draft 2020-12 schema pairs).</i>
</p>

<details>
<summary>Results table</summary>

| Checker | Correct | Wrong | 50% within | 90% within |
| --- | ---: | ---: | ---: | ---: |
| **subsumes (Rust)** | **93.5%** | **0.0%** | **105 µs** | **2.6 ms** |
| **subsumes (Python)** | **93.5%** | **0.0%** | 140 µs | 3.0 ms |
| [RWG](https://gitlab.lip6.fr/benali1/refutationalnormalizationforjsonschema) | 79.2% | 9.4% | 1.3 ms | — |
| [jsoncompat](https://github.com/ostrowr/jsoncompat) (Rust) | 76.9% | **0.0%** | 324 µs | — |
| [Confluent Schema Registry](https://github.com/confluentinc/schema-registry) | 54.5% | 44.4% | 1.6 ms | — |
| [jsonsubschema](https://github.com/IBM/jsonsubschema) | 38.7% | 15.7% | — | — |

</details>

> [!WARNING]
> `subsumes` is still in beta. Until version 1.0, the API may change from one minor version to the next.

## Highlights

- **Fast:** solves 50% of the benchmark in `105 µs` and 90% in `2.6 ms` — fast enough to run on every save or commit, in pure Rust with no external solver.
- **More complete, with zero wrong answers:** decides **93.5%** of `subsumes-benchmark` with **0% incorrect verdicts**. Whenever the answer depends on something not modelled exactly, it returns `Unknown` with a reason rather than guessing.
- **Concrete counterexamples:** every `No` verdict carries a minimal JSON instance that is valid under B and rejected by A.
- **JSON Schema draft 2020-12:** models `$ref` and `$dynamicRef`, recursive schemas, `unevaluatedProperties` and `unevaluatedItems`, exact arbitrary-precision numbers, regular expressions (`ECMA-262` and Rust `regex` dialects), and asserted [`format`](https://json-schema.org/understanding-json-schema/reference/type#format).
- **Rust and Python:** native Rust crate and zero-dependency Python wheels (Python 3.12+), ready to check [Pydantic](https://docs.pydantic.dev/) models via `Model.model_json_schema()`.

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

## Verdicts and configuration

Every check returns one of three verdicts:

- **`Yes`**: Every instance valid under B is also valid under A.
- **`No`**: Some instance is valid under B but invalid under A, returned as `counterexample`.
- **`Unknown`**: The library could not decide and provides a reason:
  - **`Unsupported`**: The answer depends on an [unsupported construct](#unsupported-constructs) (reports which schema and location).
  - **`Budget`**: The check ran out of its deterministic step budget (default 10 million steps).
  - **`Unrepresentable`**: A does not subsume B, but the library found no counterexample that fits in a JSON value (e.g. a number between adjacent floats, or a value nested deeper than 127 levels).

Invalid schemas (non-schema roots, unsupported dialects, malformed keywords, or unresolved `$ref`s) return `Err` in Rust and raise `SchemaError` (a `ValueError` subclass) in Python. A schema must stand on its own — bundle multi-file schemas before checking.

To adjust the work budget or regular expression dialect:

- **Rust:** `Checker::new().budget(100_000_000).regex_dialect(RegexDialect::Rust).subsumes(&a, &b)`
- **Python:** `subsumes(a, b, budget=100_000_000, regex_dialect="rust")`

## Schema coverage and semantics

### Regular expressions

`pattern` and `patternProperties` are read as ECMA-262 regular expressions with the `u` flag by default, as [recommended by JSON Schema](https://json-schema.org/draft/2020-12/json-schema-core#section-6.4). For schemas whose patterns target the Rust [`regex`](https://docs.rs/regex/latest/regex/#syntax) crate (such as those validated by Pydantic by default), select the Rust dialect via `RegexDialect::Rust` / `regex_dialect="rust"`.

### Unsupported constructs

A check whose answer depends on one of these returns `Unknown` with its schema and location (when both schemas share the same unsupported construct identically, it cancels out and the check can still succeed):

- `uniqueItems: true`.
- `maxContains`, and a `minContains` of two or more.
- `unevaluatedProperties` and `unevaluatedItems` in a schema that leads back to itself without a property or an item in between (through `allOf`, `anyOf`, `$ref`, etc.).
- Patterns with lookaround, backreferences, or word boundaries (`\b`, `\B`), and ECMA-262 patterns with group modifiers such as `(?i:a)`.
- Formats that are not ticked under [Format annotations](#format-annotations), and formats that draft 2020-12 does not define.

### Numbers

Numbers are compared with exact arbitrary-precision rationals rather than floating-point approximations, so `0.0075` is a multiple of `0.0001` and `1.0` equals `1`.

<details>
<summary>Exact number and float-rounding details</summary>

A schema is loaded as a `serde_json` value, which keeps each number as a 64-bit integer or an IEEE-754 float. A number written with more digits than a float keeps (about 15) may have been rounded before the library sees it.

A float from 2^53 on (about 9e15) stands for the exact integer that the float holds, matching validator behaviour. That integer can have more digits than the float is printed with: `9.223372036854776e18` is `9223372036854775808`.

A `Yes` holds for every number, however many digits it has. The counterexample of a `No` is always a number that a `serde_json` value holds exactly. When the library finds only numbers with more digits to tell two schemas apart (such as those between two adjacent floats), the verdict is `Unknown` (`Unrepresentable`).

</details>

### Format annotations

`format` is asserted (not merely treated as an annotation) for the draft 2020-12 formats whose strings form an exact regular language. A check whose answer depends on an unsupported format or exception returns `Unknown`.

<details>
<summary>Supported draft 2020-12 formats (11 of 19)</summary>

Of the formats that draft 2020-12 [defines](https://json-schema.org/draft/2020-12/json-schema-validation#section-7.3), these are supported:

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

</details>

## How it works

`subsumes` implements *refutational normalization* — the algorithm of Baazizi, Colazzo, Ghelli, Sartiani, and Scherzinger, "[JSON Schema Inclusion through Refutational Normalization](https://arxiv.org/abs/2603.25306)" — normalizing `allOf: [B, not A]` into canonical conjunctions to either refute satisfiability (`Yes`) or construct a counterexample (`No`). Correctness and speed are benchmarked continuously on [`subsumes-benchmark`](https://github.com/georg-wolflein/subsumes-benchmark), where every `No` counterexample is independently validated against both schemas.

## License

Licensed under the MIT License ([LICENSE](LICENSE)).
