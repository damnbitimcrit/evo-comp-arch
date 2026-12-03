"""python3 -m pytest -q architecture/spec/lifecycle/test_lifecycle.py"""
import explore_lifecycle as L


def test_lifecycle_holds_and_expresses_required_situations():
    full = {t[0] for t in L.TRANSITIONS} | L.POLICY
    seen, viol = L.explore(full)
    assert not viol
    assert all(L.reachable_situations(seen).values())


def test_doc_diagram_alone_cannot_express_them():
    seen, viol = L.explore(L.DOC_DIAGRAM)
    assert not any(L.reachable_situations(seen).values())


def test_mutants_caught():
    full = {t[0] for t in L.TRANSITIONS} | L.POLICY
    for m in [{"retire-with-dependents"}, {"unread-retired"}, {"no-atomic-undeprecate"},
              {"no-atomic-undeprecate", "retire-without-successor"}]:
        _, viol = L.explore(full, frozenset(m))
        assert viol, m
