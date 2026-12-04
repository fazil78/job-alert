"""Composition root: build the application's parts and wire adapters to ports."""
from dataclasses import dataclass

from ..adapters.board_finder import BoardFinder
from ..adapters.catalog import SharedListCatalog
from ..adapters.network import InternetCheck
from ..adapters.readers import ReaderJobSource
from ..adapters.storage import Store


@dataclass
class Services:
    store: Store                     # the store ports
    source: ReaderJobSource          # JobSource
    catalog: SharedListCatalog       # CompanyCatalog
    connectivity: InternetCheck      # Connectivity
    finder: BoardFinder              # BoardFinder (weekly quiet-company check)


def build(data_dir, catalog_path=None):
    """Everything the app needs for one person's data folder."""
    catalog = SharedListCatalog(catalog_path) if catalog_path else SharedListCatalog()
    return Services(store=Store(data_dir), source=ReaderJobSource(), catalog=catalog, connectivity=InternetCheck(),
                    finder=BoardFinder())
