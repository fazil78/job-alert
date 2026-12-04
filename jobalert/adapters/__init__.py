"""
Adapters: the parts that talk to the outside world, implementing jobalert/ports.py.

    readers/    JobSource over HTTP (one module per job system)
    storage/    the stores, as JSON files in one data folder
    http.py     the only place web requests are made
Later: GitHub storage and email notifications go here too.
"""
