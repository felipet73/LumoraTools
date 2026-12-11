"""``python -m lumora_archicad``: links the open Archicad with the LumoraNet panel."""

from __future__ import annotations

import argparse
import logging
import os
import time
import webbrowser

from .client import ArchicadClient, ArchicadError
from .commands import ArchicadActions
from .link import LinkServer


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="lumora_archicad", description="Lumora para Archicad")
    parser.add_argument("--web", default=os.environ.get("LUMORA_WEB_URL", "http://127.0.0.1:4305/tools/"),
                        help="Dirección de LumoraNet (HTTPS) o del servidor local de desarrollo")
    parser.add_argument("--archicad-port", type=int, default=None, help="Puerto de la API JSON de Archicad")
    parser.add_argument("--publisher-set", default="IFC", help="Conjunto de publicación de Archicad para IFC")
    parser.add_argument("--no-browser", action="store_true", help="No abrir el navegador")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    client = ArchicadClient(port=args.archicad_port)
    try:
        port = client.find([args.archicad_port] if args.archicad_port else range(19723, 19744))
        print(f"Archicad encontrado en el puerto {port}.")
    except ArchicadError:
        print("No encontré Archicad. Ábrelo con un proyecto; el panel se conectará cuando responda.")

    actions = ArchicadActions(client, publisher_set=args.publisher_set)
    server = LinkServer("archicad", "Archicad", actions.handlers(), web_url=args.web)
    server.start()
    url = server.panel_url()
    print("Panel de Lumora:", url.split("#", 1)[0])
    if not args.no_browser:
        webbrowser.open(url)
    else:
        print("Abre esta dirección en el navegador:", url)
    print("Deja esta ventana abierta mientras uses el panel. Ctrl+C para cerrar el vínculo.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
