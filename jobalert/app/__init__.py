"""
Application layer: use cases that combine the core with the adapters, through the ports.

    bootstrap.build(data_dir) -> Services          wires adapters to ports (the composition root)
    run_check(store, source, catalog, connectivity) -> RunReport    one check run
    quiet_check(store, catalog, finder, source)    the weekly quiet-company check (also run by run_check)
    rescore(store, industries_of, progress)        re-score stored jobs after the word lists change
    cli.main()                                     the command line: python -m jobalert ...
"""
from .bootstrap import Services, build
from .check_run import RunReport, run_check
from .quiet_check import QuietReport, quiet_check
from .rescore import rescore

__all__ = ["build", "Services", "run_check", "RunReport", "quiet_check", "QuietReport", "rescore"]
