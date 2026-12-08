import ast
import math
from asthash_v3_analyzer import find_permutation_blocks


def canonical_sort_key(stmt: ast.AST) -> str:
    """
    Deterministic sort key for a statement independent of original ordering.
    Using ast.unparse normalizes formatting and strips comments.
    """
    return ast.unparse(stmt)


def get_canonical_block(stmts: list[ast.AST]) -> list[ast.AST]:
    """
    Returns statements sorted deterministically so both encoder and decoder
    share the exact same rank-0 reference order.
    """
    return sorted(stmts, key=canonical_sort_key)


def block_bit_capacity(n: int) -> int:
    """
    Maximum whole bits that can be encoded without overflow in n! permutations.
    """
    if n < 2:
        return 0
    return math.floor(math.log2(math.factorial(n)))


def encode_rank_to_permutation(canonical_stmts: list[ast.AST], rank: int) -> list[ast.AST]:
    """
    Maps an integer rank in [0, n! - 1] to a permutation using Lehmer / factoradic indexing.
    """
    n = len(canonical_stmts)
    total_perms = math.factorial(n)
    if not (0 <= rank < total_perms):
        raise ValueError(f"Rank {rank} out of bounds for n={n} (max {total_perms - 1}).")

    pool = list(canonical_stmts)
    rem = rank
    permuted = []

    for k in range(n - 1, -1, -1):
        fact = math.factorial(k)
        idx = rem // fact
        rem = rem % fact
        permuted.append(pool.pop(idx))

    return permuted


def decode_permutation_to_rank(canonical_stmts: list[ast.AST], observed_stmts: list[ast.AST]) -> int:
    """
    Recovers the integer rank from an observed statement ordering relative to canonical_stmts.
    """
    if len(canonical_stmts) != len(observed_stmts):
        raise ValueError("Statement count mismatch between canonical and observed blocks.")

    # Map by canonical unparsed string so we match cleanly
    canon_keys = [canonical_sort_key(s) for s in canonical_stmts]
    obs_keys = [canonical_sort_key(s) for s in observed_stmts]

    if sorted(canon_keys) != sorted(obs_keys):
        raise ValueError("Observed statements are not a permutation of the canonical block.")

    pool = list(canon_keys)
    n = len(pool)
    rank = 0

    for i, key in enumerate(obs_keys):
        idx = pool.index(key)
        rank += idx * math.factorial(n - 1 - i)
        pool.pop(idx)

    return rank


def bits_to_int(bits: str) -> int:
    return int(bits, 2) if bits else 0


def int_to_bits(value: int, width: int) -> str:
    if width == 0:
        return ""
    if value < 0 or value >= (1 << width):
        raise ValueError(f"Value {value} does not fit in {width} bits.")
    return format(value, f"0{width}b")


def embed_bits_in_body(body_nodes: list[ast.AST], bitstring: str, allow_attr_reads: bool = True) -> tuple[list[ast.AST], int]:
    """
    Permutes eligible independent blocks in `body_nodes` to encode `bitstring`.
    Returns (new_body_nodes, bits_embedded).
    """
    blocks = find_permutation_blocks(body_nodes, allow_attr_reads=allow_attr_reads)
    new_body = list(body_nodes)
    cursor = 0
    total_bits = len(bitstring)

    for start_idx, end_idx, stmts in blocks:
        if cursor >= total_bits:
            break

        cap = block_bit_capacity(len(stmts))
        if cap == 0:
            continue

        chunk = bitstring[cursor : cursor + cap]
        # Pad final partial chunk with zeros if fewer bits remain than block capacity
        if len(chunk) < cap:
            chunk = chunk.ljust(cap, "0")

        rank = bits_to_int(chunk)
        canon = get_canonical_block(stmts)
        shuffled = encode_rank_to_permutation(canon, rank)

        new_body[start_idx : end_idx + 1] = shuffled
        cursor += len(chunk)

    return new_body, min(cursor, total_bits)


def extract_bits_from_body(body_nodes: list[ast.AST], max_bits: int | None = None, allow_attr_reads: bool = True) -> str:
    """
    Extracts encoded bits from independent blocks in `body_nodes`.
    """
    blocks = find_permutation_blocks(body_nodes, allow_attr_reads=allow_attr_reads)
    recovered_bits = []

    for _, _, stmts in blocks:
        cap = block_bit_capacity(len(stmts))
        if cap == 0:
            continue

        canon = get_canonical_block(stmts)
        rank = decode_permutation_to_rank(canon, stmts)

        # Guard in case an external edit produced a rank >= 2^cap
        max_valid = (1 << cap) - 1
        if rank > max_valid:
            rank = rank % (1 << cap)

        recovered_bits.append(int_to_bits(rank, cap))

        if max_bits is not None and sum(len(b) for b in recovered_bits) >= max_bits:
            break

    joined = "".join(recovered_bits)
    return joined[:max_bits] if max_bits is not None else joined


# --- Step 2 Verification ---
if __name__ == "__main__":
    source = """
def train_step(config, weights):
    lr = config.learning_rate
    epochs = 50
    momentum = 0.9
    decay = 1e-4

    effective_lr = lr * (1.0 - decay)

    msg1 = print("Starting step")
    msg2 = print("Logging weights")

    weights[0] = effective_lr
    weights[1] = momentum

    a = epochs + 1
    b = epochs * 2
    c = epochs - 5

    return a + b + c
"""
    tree = ast.parse(source)
    func = tree.body[0]

    payload_bits = "101101"  # 4 bits for Block 1 + 2 bits for Block 2 = 6 bits
    func.body, embedded = embed_bits_in_body(func.body, payload_bits)
    ast.fix_missing_locations(tree)

    watermarked_code = ast.unparse(tree)
    print(f"Embedded {embedded}/{len(payload_bits)} bits with zero added statements.\n")
    print("--- Watermarked Code ---")
    print(watermarked_code)

    # Decode from the watermarked AST alone (no original source passed!)
    decoded_tree = ast.parse(watermarked_code)
    decoded_func = decoded_tree.body[0]
    extracted_bits = extract_bits_from_body(decoded_func.body, max_bits=len(payload_bits))

    print("\n--- Round-Trip Check ---")
    print(f"Original bits : {payload_bits}")
    print(f"Extracted bits: {extracted_bits}")
    print(f"Exact match   : {payload_bits == extracted_bits}")