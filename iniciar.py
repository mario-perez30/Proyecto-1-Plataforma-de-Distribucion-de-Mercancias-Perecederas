"""Arranca RoutePulse con un solo comando: python iniciar.py

Opciones:
  --compilar    vuelve a compilar el frontend antes de arrancar.
  --clave       pide la contraseña de MySQL (solo para esta ejecución).
  --puerto N    puerto de la web (por defecto 8082).
"""

from __future__ import annotations

import argparse
import getpass
import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
FRONTEND = RAIZ / "frontend"
PYTHON_VENV = RAIZ / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def usar_venv_si_hace_falta() -> None:
    """Si Flask no está instalado en este Python, vuelve a lanzar el script con el de .venv."""
    try:
        import flask  # noqa: F401
    except ImportError:
        if PYTHON_VENV.exists() and Path(sys.executable).resolve() != PYTHON_VENV.resolve():
            sys.exit(subprocess.call([str(PYTHON_VENV), str(Path(__file__).resolve()), *sys.argv[1:]]))
        sys.exit("Falta Flask. Crea el entorno con: python -m venv .venv y "
                 ".venv\\Scripts\\python.exe -m pip install -r requirements.txt")


def ejecutar(comando: list[str], error: str) -> None:
    if subprocess.call(comando, cwd=RAIZ) != 0:
        sys.exit(error)


def compilar_frontend() -> None:
    """Compila el frontend con pnpm o, si no está instalado, con el vite de node_modules."""
    pnpm = shutil.which("pnpm")
    if pnpm:
        ejecutar([pnpm, "--dir", "frontend", "install", "--frozen-lockfile"], "No se pudieron instalar las dependencias del frontend.")
        ejecutar([pnpm, "--dir", "frontend", "build"], "No se pudo compilar el frontend.")
        return
    vite = FRONTEND / "node_modules" / ".bin" / ("vite.cmd" if os.name == "nt" else "vite")
    if vite.exists():
        print("pnpm no está instalado; compilo con el vite de frontend/node_modules.")
        if subprocess.call([str(vite), "build"], cwd=FRONTEND) != 0:
            sys.exit("No se pudo compilar el frontend.")
        return
    print("No se puede compilar el frontend: instala pnpm 11 (o ejecuta 'pnpm install' en frontend) y vuelve a probar.")
    sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Arranca la web de RoutePulse.")
    parser.add_argument("--compilar", action="store_true", help="vuelve a compilar el frontend")
    parser.add_argument("--clave", action="store_true", help="pide la contraseña de MySQL")
    parser.add_argument("--puerto", type=int, default=8082, help="puerto de la web (por defecto 8082)")
    args = parser.parse_args()
    if not 1 <= args.puerto <= 65535:
        parser.error("el puerto debe estar entre 1 y 65535")

    usar_venv_si_hace_falta()
    os.chdir(RAIZ)
    if args.compilar or not (FRONTEND / "dist" / "index.html").exists():
        compilar_frontend()
    if args.clave:
        # Solo afecta a este proceso; no se guarda en ningún sitio.
        os.environ["BDIA_PASSWORD"] = getpass.getpass("Clave de MySQL: ")

    sys.path.insert(0, str(RAIZ))
    from webapp import app

    url = f"http://127.0.0.1:{args.puerto}/"
    print(f"RoutePulse en {url} — pulsa Ctrl+C para parar")
    threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    app.run(host="127.0.0.1", port=args.puerto, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
