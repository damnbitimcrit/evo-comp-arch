"""Check that every reference.py definition these experiments use is
textually identical in the pinned copy (commit a3bd8dd) and in the live
working-tree file (and in HEAD), which other agents edit concurrently.

Parses source with ast; imports nothing from the live tree.
Run: python3 check_pinned.py
"""
import ast
import os
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
LIVE = os.path.join(REPO, "architecture", "spec", "uncertainty", "reference.py")
PINNED = os.path.join(HERE, "pinned", "reference.py")

USED = """up down _rn_mul_upper add_up sub_up add_down sub_down mul_up mul_down div_up div_down
sqrt_up sqrt_down sum_up sum_down sum_rn const_up const_down satisfies_le BinaryFormat _ieee
BINARY64 BINARY32 BINARY16 BFLOAT16 U64 ETA64_UP gamma_up _eta_mode local_add local_mul
local_matvec r_add r_mul matvec_up r_matvec r_matvec_norm_inf norm_up norm_down mat_inf_up
mat_inf_down mat_fro_up c7b c9a ERFC_K_SQRT2_UP c9b r_prob_delta r_prob_ind_delta ANY NoiseModel
independence_licence r_moments residual_rn residual_bound_inf inv_theta_inf
inv_norm_bound_certified_inf solve_forward_bound_inf DERIVATIONS derivation_min rn_format
engine_op engine_dot FP_PROBES check_fp_environment""".split()


def defs(src):
    tree = ast.parse(src)
    out = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            out[node.name] = ast.get_source_segment(src, node)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                if isinstance(t, ast.Name):
                    out[t.id] = ast.get_source_segment(src, node)
    return out


def main():
    pinned = defs(open(PINNED).read())
    versions = {"live working tree": open(LIVE).read()}
    try:
        versions["HEAD"] = subprocess.run(["git", "-C", REPO, "show", "HEAD:architecture/spec/uncertainty/reference.py"],
                                          capture_output=True, text=True, check=True).stdout
    except subprocess.CalledProcessError:
        pass
    bad = 0
    for name, src in versions.items():
        if not src.strip():
            print(f"{name}: file is empty right now (being rewritten?); re-run later")
            bad += 1
            continue
        d = defs(src)
        diff = [u for u in USED if pinned.get(u) != d.get(u)]
        missing = [u for u in USED if u not in pinned]
        print(f"{name}: {len(USED) - len(diff)}/{len(USED)} used definitions identical to the pinned copy;"
              f" differing: {diff or 'none'}; missing in pinned: {missing or 'none'}")
        bad += len(diff) + len(missing)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
