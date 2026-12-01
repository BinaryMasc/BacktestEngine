# author: Claude Opus 5.5
# hypothesis: n/a (tooling) - `python -m dashboard` entry point
# version: 1.0.0

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard.server import main  # noqa: E402

main()
