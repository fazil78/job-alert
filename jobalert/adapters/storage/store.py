"""Store: one person's data folder, with one repository per kind of data."""
from pathlib import Path

from . import data_format
from .alerts_repo import AlertsRepo
from .claim_repo import ClaimRepo
from .companies_repo import CompaniesRepo
from .descriptions_repo import DescriptionsRepo
from .files import JsonFiles
from .jobs_repo import JobsRepo
from .notes_repo import NotesRepo
from .runs_repo import RunsRepo
from .settings_repo import SettingsRepo
from .statuses_repo import StatusesRepo


# Everything the Store writes, relative to the data folder. Sync commits only these, so stray
# files in the folder (build leftovers, editor files) never end up in the user's repo.
DATA_PATHS = ("format.json", "settings.json", "statuses.json", "notes.json", "companies.json", "runs.json",
              "run_claim.json", "jobs", "descriptions", "alerts")


class Store:
    """
    store.settings       settings.json            (SettingsRepo)
    store.jobs           jobs/<company>.json      (JobsRepo)
    store.descriptions   descriptions/*.txt       (DescriptionsRepo)
    store.statuses       statuses.json            (StatusesRepo)
    store.notes          notes.json               (NotesRepo)
    store.companies      companies.json           (CompaniesRepo)
    store.runs           runs.json                (RunsRepo)
    store.claim          run_claim.json           (ClaimRepo: run hand-over)
    store.alerts         alerts/<id>.json         (AlertsRepo: one email each)
    """

    def __init__(self, root):
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        self.files = JsonFiles(root)
        self.root = root
        self.too_new = ""          # set when a newer version changed the data format: read-only until updated
        try:
            data_format.ensure_current(self)
        except data_format.FormatTooNew as e:
            self.too_new = str(e)
            self.files.read_only = self.too_new
        self.settings = SettingsRepo(self.files)
        self.descriptions = DescriptionsRepo(self.files)
        self.jobs = JobsRepo(self.files)
        self.statuses = StatusesRepo(self.files)
        self.notes = NotesRepo(self.files)
        self.companies = CompaniesRepo(self.files)
        self.runs = RunsRepo(self.files)
        self.claim = ClaimRepo(self.files)
        self.alerts = AlertsRepo(self.files)
