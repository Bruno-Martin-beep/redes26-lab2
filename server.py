#!/usr/bin/env python
# encoding: utf-8
# Revisión 2019 (a Python 3 y base64): Pablo Ventura
# Revisión 2014 Carlos Bederián
# Revisión 2011 Nicolás Wolovick
# Copyright 2008-2010 Natalia Bidart y Daniel Moisset
# $Id: server.py 656 2013-03-18 23:49:11Z bc $

import argparse
import socket
import sys
import connection
from constants import DEFAULT_ADDR, DEFAULT_DIR, DEFAULT_PORT


class Server:
    """
    El servidor, que crea y atiende el socket en la dirección y puerto
    especificados donde se reciben nuevas conexiones de clientes.
    """

    def __init__(
        self,
        addr: str = DEFAULT_ADDR,
        port: int = DEFAULT_PORT,
        directory: str = DEFAULT_DIR,
    ) -> None:
        # creamos el socket
        self.s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

        # limpiamos el puerto si esta en uso
        self.s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        # conectamos el puerto
        self.s.bind((addr, port))
        self.dir = directory

        # empezamos a escuchar conecciones y con un maximo de 5 conexiones entrantes pendientes (que aún no han sido aceptadas por accept())
        self.s.listen(5)

        print(f"Serving {directory} on {addr}:{port}.")

    def serve(self) -> None:
        """
        Loop principal del servidor. Se acepta una conexión a la vez
        y se espera a que concluya antes de seguir.
        """
        while True:
            try:
                c, a = self.s.accept()
                # creamos coneccion y manejamos comandos
                conn = connection.Connection(c, self.dir)
                conn.handle()
            except OSError as e:
                # Error en accept() o durante la conexión
                sys.stderr.write(f"Error aceptando conexión: {e}\n")
                # Continuar escuchando, no terminar el servidor
            except Exception as e:
                # Otros errores inesperados
                sys.stderr.write(f"Error inesperado en servidor: {e}\n")


def main() -> None:
    """Parsea los argumentos y lanza el server"""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "-p", "--port",
        help="Número de puerto TCP donde escuchar",
        type=int,
        default=DEFAULT_PORT,
    )
    parser.add_argument(
        "-a", "--address",
        help="Dirección donde escuchar",
        default=DEFAULT_ADDR,
    )
    parser.add_argument(
        "-d", "--datadir",
        help="Directorio compartido",
        default=DEFAULT_DIR,
    )
    args = parser.parse_args()
    try:
        server = Server(args.address, args.port, args.datadir)
        server.serve()
    except OSError as e:
        sys.stderr.write(f"Error al iniciar el servidor: {e}\n")
        sys.exit(1)


if __name__ == '__main__':
    main()
