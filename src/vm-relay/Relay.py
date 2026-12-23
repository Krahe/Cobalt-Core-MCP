"""Main entry point for the portable Windows game relay."""
import sys
from pathlib import Path

if __name__ == '__main__':
    sys.dont_write_bytecode = True
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from relay.app import main
    raise SystemExit(main(sys.argv[1:]))
