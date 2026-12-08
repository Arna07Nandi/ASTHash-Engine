# ASTHASH: Structural Provenance & Data-Flow Watermarking Protocol

**ASTHASH** is a compiler-level source code provenance and watermarking system that embeds verifiable structural signals inside the **Abstract Syntax Tree (AST)** rather than relying on fragile surface text, whitespace, or external file headers.

This repository documents the protocol across three stages:
- **Protocol V1 (Baseline):** Commutative operand transposition (`A + B` vs. `B + A`), leaf-node synchronization, heuristic environment profiling, and an 8-bit anchor preamble.
- **Protocol V2 (Authenticated Passive Redundancy):** Asymmetric **ECDSA** signing over a macro-topological control-flow fingerprint, **Triple Modular Redundancy (TMR)** across three AST channels, and **Reed–Solomon `RS(84, 64)` over `GF(2^8)`** error correction—evaluated across a **200-file** production Python corpus.
- **Protocol V3 (Active Data-Flow Graph Permutation — *In Progress*):** Zero-bloat statement permutation encoding using **Bernstein's data-dependency conditions** and **Lehmer (factorial-base) ranking** over independent assignment blocks (`asthash_v3_analyzer.py` and `asthash_v3_permutations.py`).

---

## Why AST-Level Provenance?

External metadata shells (such as C2PA headers) can be stripped when raw source files are scraped or mirrored into training pipelines, while lexical or whitespace watermarks are routinely erased by code formatters (`Black`, `Ruff`, `isort`, `autopep8`).

ASTHASH operates directly on program structure:
- **Protocol V1** proved invariance to visual formatting in linear $O(N)$ time, but broke (`0.0%` survival) under AST canonicalization and constant folding.
- **Protocol V2** introduced cryptographic authenticity and multi-channel redundancy, surviving local canonicalization and identifier renaming (`100.0%` on valid/parsed cases), while exposing real operational limits against global dead-code elimination (`Autoflake`, `Pyupgrade`), pattern-guided white-box removal, and heavy AST node growth (`+2530.42%`).
- **Protocol V3** shifts away from passive dummy-node injection toward encoding payload bits directly into the execution order of pure, mutually independent statements (`Δ_N = 0.0%` node bloat on permuted blocks).

---

## Protocol V2: 200-File Metrology Summary

Protocol V2 was benchmarked across a **200-file** corpus of production-style Python modules under formal security framing (**Game 1: Robustness** and **Game 3: Collision Resistance**), with 95% Wilson confidence intervals, **McNemar's test**, and **Matthews Correlation Coefficient (MCC)**.

### Headline Metrics (200-File Corpus)
- **Baseline Verification:** `148 / 200` modules (`0.740` base recall, `0.851` base F1-score; `52` modules skipped due to insufficient safe structural sites)
- **Clean / Collision Resistance (Game 3):** `TN = 200`, `FP = 0` (`1.0000` specificity, `0.0000` false positive rate)
- **Overall Reliability:** `MCC = 0.76`
- **Average Runtime:** `644.35 ms` encode / `378.28 ms` verify
- **Payload Density & Structural Overhead:** `0.0595 bits/node` mean density; `+2530.42%` average AST node growth

### Adversarial & Refactoring Results (Protocol V2)

| Transformation / Attack | Category | Survival Rate | Notes |
| :--- | :--- | :---: | :--- |
| `Black` | Lexical Formatter | `100.0%` | Preserves structural encoding |
| `Ruff` | Lexical Formatter | `100.0%` | Preserves structural encoding |
| AST Canonicalizer | Structural Pass | `100.0%` | `18.2%` node change ratio (`Δ_N`); `p < 0.001` vs. V1 via McNemar's test |
| Identifier Renaming | Semantic Mutation | `100.0%` | Macro-topological structure ignores variable/function names |
| `Pyupgrade` | Syntax Upgrader | `0.0%` | Rewrites/strips passive target constructs |
| `Autoflake` | Dead-Code Elimination | `0.0%` | Prunes unreferenced/passive payload nodes |
| Pattern-Guided White-Box | Targeted Removal | `0.0%` | Removes rigid `Tuple`/`List`/`BinOp`/`Constant` blocks (`0.0%` host `Δ_N`) |

---

## Protocol V3: What We Built So Far

Protocol V3 targets **zero node bloat (`Δ_N = 0.0%`)** on permuted blocks by encoding bits into valid orderings of existing statements rather than injecting extra AST nodes.

### 1. Data-Flow Dependency & Purity Analyzer (`asthash_v3_analyzer.py`)
Before reordering any statements, the analyzer inspects each `ast.Assign` statement to collect:
- **Read Set `R(S)`** (`ast.Name` and `ast.Attribute` with `ast.Load`)
- **Write Set `W(S)`** (`ast.Name` and `ast.Attribute` with `ast.Store`)

It enforces **Bernstein's conditions** across statements in a block so execution semantics remain invariant:
- **RAW (Read-After-Write):** `W(A) ∩ R(B) = ∅`
- **WAR (Write-After-Read):** `R(A) ∩ W(B) = ∅`
- **WAW (Write-After-Write):** `W(A) ∩ W(B) = ∅`

To avoid hidden side effects and aliasing bugs in Python, statements containing `Call`, `Yield`, `YieldFrom`, `Await`, `NamedExpr` (`:=`), or in-place `Subscript` / `Attribute` writes are treated as impure barriers that break a permutation block. For a block of `n` independent statements, whole-bit capacity is:

$$\text{capacity}_{\text{bits}} = \lfloor \log_2(n!) \rfloor$$

### 2. Canonical Order & Lehmer Permutation Encoder (`asthash_v3_permutations.py`)
Because the decoder works from the watermarked code without needing the original file, both encoder and decoder derive the same rank-`0` baseline order by sorting statements deterministically via `ast.unparse(stmt)`.

- **Encoding (`encode_rank_to_permutation`):** Maps an integer rank in $[0, n! - 1]$ to a permutation using Lehmer / factorial-base indexing and splices it back into `body[start_idx : end_idx + 1]`.
- **Decoding (`decode_permutation_to_rank`):** Reconstructs the exact integer rank from the observed statement order and unpacks it back into bits (`embed_bits_in_body` / `extract_bits_from_body`).

---

## Quickstart (Protocol V3 Modules)

Run the dependency analyzer and permutation round-trip test directly:

```bash
python asthash_v3_analyzer.py
python asthash_v3_permutations.py
