"""Applies the code mutant named by SQ0H_MUTANT in every Python process that
has this directory on PYTHONPATH, including child processes the tests spawn
(mutants.py's `tests` instrument). Does nothing when the variable is unset."""
import os

_name = os.environ.get("SQ0H_MUTANT")
if _name:
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import mutlib
    mutlib.apply(_name)
