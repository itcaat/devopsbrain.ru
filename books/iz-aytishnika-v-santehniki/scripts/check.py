from pathlib import Path
import sys

sys.dont_write_bytecode = True
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root.parent))
from book import main

try:
    main("book-check", root.name)
except (ValueError, KeyError, OSError) as exc:
    sys.exit(str(exc))
