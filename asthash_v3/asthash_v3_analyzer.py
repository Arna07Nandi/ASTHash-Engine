import ast
import math


class StatementPurityAndDepAnalyzer(ast.NodeVisitor):
    """
    Walks a single AST assignment statement to determine:
      1. Whether it is pure (no function calls, no in-place mutations, no hidden control flow).
      2. Its exact Read set R(S) and Write set W(S).
    """
    def __init__(self, allow_attr_reads=True):
        self.reads = set()
        self.writes = set()
        self.is_pure = True
        self.impure_reason = None
        self.allow_attr_reads = allow_attr_reads

    def _mark_impure(self, reason):
        self.is_pure = False
        if self.impure_reason is None:
            self.impure_reason = reason

    # --- 1. Block Hidden Side Effects ---
    def visit_Call(self, node):
        # Function calls can print, do I/O, mutate globals, or raise custom state errors.
        self._mark_impure("Contains function call (potential side effect)")

    def visit_Yield(self, node):
        self._mark_impure("Contains yield (generator state mutation)")

    def visit_YieldFrom(self, node):
        self._mark_impure("Contains yield from")

    def visit_Await(self, node):
        self._mark_impure("Contains await (async execution order matters)")

    def visit_NamedExpr(self, node):
        # Walrus operator (x := 5) hides writes inside expressions
        self._mark_impure("Contains walrus operator (:=)")

    # --- 2. Guard Against Aliasing & In-Place Mutation ---
    def visit_Subscript(self, node):
        # Writing to arr[0] = 5 mutates an object in memory (aliasing hazard!)
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self._mark_impure("In-place subscript mutation (aliasing risk)")
            return
        # Reading arr[0] is safe as long as we record the variable being read
        self.generic_visit(node)

    def visit_Attribute(self, node):
        # Writing to obj.x = 5 mutates an object or triggers __setattr__
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self._mark_impure("Attribute mutation (aliasing / __setattr__ risk)")
            return
        # Reading obj.x: configurable trade-off between strictness and capacity
        if not self.allow_attr_reads:
            self._mark_impure("Attribute read disabled in strict mode (@property risk)")
            return
        self.generic_visit(node)

    # --- 3. Collect Bernstein's R(S) and W(S) Sets ---
    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Store):
            self.writes.add(node.id)
        elif isinstance(node.ctx, ast.Load):
            self.reads.add(node.id)
        self.generic_visit(node)


def analyze_statement(stmt, allow_attr_reads=True):
    """
    Returns (is_pure, reads, writes, reason) for an AST statement.
    Only plain ast.Assign statements are eligible for safe permutation.
    """
    if not isinstance(stmt, ast.Assign):
        return False, set(), set(), f"Not a plain assignment ({type(stmt).__name__})"

    analyzer = StatementPurityAndDepAnalyzer(allow_attr_reads=allow_attr_reads)
    analyzer.visit(stmt)
    return analyzer.is_pure, analyzer.reads, analyzer.writes, analyzer.impure_reason


def are_independent(reads_a, writes_a, reads_b, writes_b):
    """
    Bernstein's Conditions (1966):
      RAW: W(A) ∩ R(B) == ∅
      WAR: R(A) ∩ W(B) == ∅
      WAW: W(A) ∩ W(B) == ∅
    """
    if writes_a & reads_b:   # RAW hazard
        return False
    if reads_a & writes_b:   # WAR hazard
        return False
    if writes_a & writes_b:  # WAW hazard
        return False
    return True


def find_permutation_blocks(body_nodes, allow_attr_reads=True):
    """
    Scans a sequence of statements (e.g., function body or module body)
    and extracts maximal contiguous blocks of pure, mutually independent assignments.

    Returns a list of tuples: (start_index, end_index, [stmt_nodes])
    Note: Keeping start_index/end_index lets Step 2 splice the shuffled block right back in!
    """
    blocks = []
    current_block = []        # Stores tuples of (index, node, reads, writes)

    for idx, stmt in enumerate(body_nodes):
        is_pure, reads, writes, _ = analyze_statement(stmt, allow_attr_reads=allow_attr_reads)

        if not is_pure:
            # Impure statement acts as a hard barrier; close the current block
            if len(current_block) >= 2:
                blocks.append((
                    current_block[0][0],
                    current_block[-1][0],
                    [item[1] for item in current_block]
                ))
            current_block = []
            continue

        # Check Bernstein independence against EVERY statement already in current_block
        independent_of_all = all(
            are_independent(reads, writes, prev_r, prev_w)
            for (_, _, prev_r, prev_w) in current_block
        )

        if independent_of_all:
            current_block.append((idx, stmt, reads, writes))
        else:
            # Hazard hit! Seal previous block and start a fresh block with this pure stmt
            if len(current_block) >= 2:
                blocks.append((
                    current_block[0][0],
                    current_block[-1][0],
                    [item[1] for item in current_block]
                ))
            current_block = [(idx, stmt, reads, writes)]

    # Flush any block reaching the end of the body
    if len(current_block) >= 2:
        blocks.append((
            current_block[0][0],
            current_block[-1][0],
            [item[1] for item in current_block]
        ))

    return blocks


# --- Interactive Verification Test Suite ---
if __name__ == "__main__":
    sample_code = """
def train_step(config, weights):
    # Block 1: Pure, independent assignments (Safe!)
    lr = config.learning_rate
    epochs = 50
    momentum = 0.9
    decay = 1e-4

    # Hazard: depends on 'lr' and 'decay' (Breaks Block 1!)
    effective_lr = lr * (1.0 - decay)

    # Impure: function calls with side effects (Must NOT shuffle!)
    msg1 = print("Starting step")
    msg2 = print("Logging weights")

    # Impure: in-place list mutation / aliasing risk (Must NOT shuffle!)
    weights[0] = effective_lr
    weights[1] = momentum

    # Block 2: Pure assignments using Read-After-Read (RAR is Safe!)
    a = epochs + 1
    b = epochs * 2
    c = epochs - 5

    return a + b + c
"""
    tree = ast.parse(sample_code)
    func_node = tree.body[0]
    blocks = find_permutation_blocks(func_node.body)

    total_bits = 0.0
    print(f"Found {len(blocks)} safe permutation block(s):\n")
    for i, (start, end, stmts) in enumerate(blocks, 1):
        n = len(stmts)
        perms = math.factorial(n)
        bits = math.floor(math.log2(perms))  # Whole bits we can reliably store
        total_bits += bits
        print(f"Block {i} [lines/indices {start}..{end}] | n={n} | {n}! = {perms} orders | Capacity: {bits} bits")
        for s in stmts:
            print(f"   -> {ast.unparse(s)}")
        print()

    print(f"Total Zero-Bloat Capacity in this function: {int(total_bits)} bits (Delta_N = 0.0%)")