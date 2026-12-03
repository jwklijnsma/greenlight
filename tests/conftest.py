import sys
from pathlib import Path

# lets tests import helpers from each other (test_web uses test_greenlight's fakes)
sys.path.insert(0, str(Path(__file__).parent))
