import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
# The measurement log is never written by tests.
os.environ.setdefault("ECA_MLOG_PATH", os.path.join(HERE, ".mlog-test.jsonl"))
