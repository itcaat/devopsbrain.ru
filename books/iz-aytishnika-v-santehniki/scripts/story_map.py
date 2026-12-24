"""Compatibility entry point. New books use make book-map NAME=..."""
from pathlib import Path
import sys

sys.dont_write_bytecode = True
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root.parent))
from book import main

main("book-map", root.name)
