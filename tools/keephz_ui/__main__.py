import sys
from pathlib import Path

# Both `python tools/keephz_ui` and `python -m tools.keephz_ui` work.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.keephz_ui.server import main

main()
