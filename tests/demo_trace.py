"""Generate clearly labelled offline protocol traces, never an approval."""
from agent.core import Run
from tests.test_agent import Offline, path, final
from tests.test_state import locked


def main():
    for kind in ("strategy","analysis"):
        state = locked(task_type=kind)
        steps,ids = path(state,full=True)
        if kind=="strategy":
            script = steps+[[("compare_strategies",dict(result_ids=ids))],final(rid=ids[0])]
        else:
            script = [steps[0],[("calculate_break_even",dict(candidate_ids=[ids[0][2:]]))],
                      final("analysis_complete")]
        run = Run(state,Offline(script),case_id="mock-"+kind).execute()
        print("MOCK",kind,run.status,run.trace.path.name,run.calls)


if __name__=="__main__":
    main()

