"""Cerevia AI Backend package initialization."""

import importlib.abc
import importlib.util
import sys
from pathlib import Path


class _PurePythonSQLAlchemyFinder(importlib.abc.MetaPathFinder):
    """Prefer SQLAlchemy's pure-Python *_cy.py fallbacks when native .pyd files are blocked."""

    def find_spec(self, fullname, path, target=None):
        if fullname.startswith("sqlalchemy.") and fullname.endswith("_cy") and path:
            mod_name = fullname.rsplit(".", 1)[-1]
            for entry in path:
                py_file = Path(entry) / f"{mod_name}.py"
                if py_file.exists():
                    return importlib.util.spec_from_file_location(fullname, str(py_file))
        return None


if not any(isinstance(f, _PurePythonSQLAlchemyFinder) for f in sys.meta_path):
    sys.meta_path.insert(0, _PurePythonSQLAlchemyFinder())
