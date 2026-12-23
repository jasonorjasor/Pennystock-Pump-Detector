"""Social attention tracker: collection, storage, scoring and the alert event study."""
from ..storage import ROOT

DB_PATH = ROOT / "runs" / "social" / "tracker.db"
SITE_PATH = ROOT / "runs" / "site" / "index.html"
