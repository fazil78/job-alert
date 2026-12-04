"""How far setup has got on this computer (FR13). Kept in install.json, so it can be continued later."""

SEARCH, STORAGE, GITHUB, EMAIL, FIRST_RUN = 1, 2, 3, 4, 5      # the milestones


def state(install, settings):
    """{"done": bool, "saved": last saved milestone, "storage": "local" | "github" | ""}."""
    saved = install.info().get("setup")
    if saved is None:                        # installed before the app had setup screens
        saved = {"saved": FIRST_RUN if settings.filters.titles else 0, "done": bool(settings.filters.titles)}
        if not saved["done"]:                # a new install: from now on, titles alone don't mean it's set up
            install.save(setup=saved)
    return {"done": False, "saved": 0, "storage": "", **saved}


def save(install, settings, **changes):
    install.save(setup={**state(install, settings), **changes})


def ready_to_check(install, settings):
    """The schedule may run: setup reached its last milestone."""
    s = state(install, settings)
    return bool(settings.filters.titles) and (s["done"] or s["saved"] >= FIRST_RUN)


def restart(install):
    """After starting over: the search is set up again."""
    install.save(setup={"done": False, "saved": 0, "storage": ""})
