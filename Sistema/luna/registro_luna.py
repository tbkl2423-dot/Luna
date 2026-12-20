"""Persistencia local para funciones de Luna."""
import sqlite3
from contextlib import contextmanager, closing

from . import sensores


@contextmanager
def abrir(cfg):
    ruta = sensores.carpeta(cfg) / "luna.db"
    with closing(sqlite3.connect(ruta, timeout=15)) as con, con:
        con.row_factory = sqlite3.Row
        yield con
