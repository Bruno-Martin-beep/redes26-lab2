# encoding: utf-8
# Revisión 2019 (a Python 3 y base64): Pablo Ventura
# Copyright 2014 Carlos Bederián
# $Id: connection.py 455 2011-05-01 00:32:09Z carlos $

import socket
import os
from base64 import b64encode
from constants import (
    BAD_EOL,
    BAD_OFFSET,
    BAD_REQUEST,
    CODE_OK,
    COMMANDS,
    CONTENT_LENGTH_PREFIX,
    EOL,
    FILE_NOT_FOUND,
    INTERNAL_ERROR,
    INVALID_ARGUMENTS,
    INVALID_COMMAND,
    MAX_LINE_SIZE,
    error_messages,
    # fatal_status,
)

class Connection:
    """
    Conexion punto a punto entre el servidor y un cliente.
    Se encarga de satisfacer los pedidos del cliente hasta
    que termina la conexion.
    """

    def __init__(self, sock: socket.socket, directory: str) -> None:
        self.sock = sock
        self.dir = directory
        # bites que van a tener los comandos recibidos
        self.buffer = b""

        print("New connection")

    def handle(self) -> None:
        """
        Atiende eventos de la conexion hasta que termina.
        """
        try:
            # se leen y procesan commandos
            while True:
                command = self.read_line()
                if command is None:
                    break
                if not self.process_command(command):
                    break
        except (BrokenPipeError, ConnectionResetError):
            # El cliente cerró la conexión, no hay nada que enviar
            pass
        except Exception:
            try:
                self.send_error(INTERNAL_ERROR)
            except (BrokenPipeError, ConnectionResetError):
                pass
        finally:
            self.sock.close()

    def read_line(self) -> str | None:
        """
        Lee una linea completa del socket.
        Retorna None si se cierra la conexión (EOF).
        Limita el tamaño máximo de una línea para evitar DoS.
        """
        # Mientras no encuentre un final de linea EOL sigue leyendo.
        while EOL.encode('ascii') not in self.buffer:
            # Verificar que no excedamos el límite máximo de tamaño
            if len(self.buffer) >= MAX_LINE_SIZE:
                # Línea demasiado larga, cerrar conexión
                self.send_error(BAD_REQUEST)
                raise Exception("Line too long (DoS protection)")

            data = self.sock.recv(4096)
            if not data:
                return None
            self.buffer += data
        # extrae la primera linea.
        line_b, _, self.buffer = self.buffer.partition(EOL.encode('ascii'))

        # Detectar BAD_EOL: si la línea contiene caracteres de control como \n o \r
        if b'\n' in line_b or b'\r' in line_b:
            self.send_error(BAD_EOL)
            raise Exception("BAD_EOL detected")

        # lo convierte a string.
        line_str = line_b.decode("ascii").strip()

        # Si la línea es vacía después de strip, pero recibimos algo (CRLF),
        # es un comando vacío que debe responderse con BAD_REQUEST
        if not line_str and line_b == b'':
            # Línea completamente vacía (solo espacios o vacía)
            # Lo tratamos como comando vacío - será manejado en process_command
            pass

        return line_str

    def send_response(self, status: int, message: str = "") -> None:
        """
        Envía una linea de respuesta.
        """
        # mensaje de comando correcto
        if message:
            response = f"{status} {message}{EOL}"
        # mensaje de error
        else:
            response = f"{status} {error_messages.get(status, 'UNKNOWN')}{EOL}"
        # envio de mensaje
        try:
            self.sock.send(response.encode('ascii'))
        except (BrokenPipeError, ConnectionResetError):
            # La conexión fue cerrada por el cliente, ignorar
            pass

    def send_error(self, status: int) -> None:
        """
        Envia un error.
        """
        # funcion auxiliar para enfatizar que se envia un error
        self.send_response(status)

    def handle_get_slice(self, args: list[str]) -> None:
        # validar que lleguen exactamente 3 o 4 argumentos
        if len(args) != 3 and len(args) != 4 :
            self.send_error(INVALID_ARGUMENTS)
            return

        # validar cuarto argumento para modo raw.
        is_raw = False
        if len(args) == 4:
            # se extrae el cuarto argumento en minuscula para compararlo con "raw"
            if args[3].lower() == "raw":
                is_raw = True
            else:
                # si el cuarto argumento no es "raw"
                self.send_error(INVALID_ARGUMENTS)
                return


        filename = args[0]
        try:
            # convertir argumentos a enteros ya que del socket vienen como strings
            offset = int(args[1])
            size = int(args[2])
            if offset < 0 or size < 0:
                raise ValueError
        except ValueError:
            self.send_error(INVALID_ARGUMENTS)
            return

        # unir el directorio base con el nombre del archivo para tener la ruta real
        filepath = os.path.join(self.dir, filename)

        if not os.path.isfile(filepath):
            self.send_error(FILE_NOT_FOUND)
            return


        file_size = os.path.getsize(filepath)
        if offset + size > file_size:
            # error si intentan leer mas alla del final del archivo
            self.send_error(BAD_OFFSET)
            return

        try:
            # abrir archivo en modo 'rb' (read binary) para no romper datos no-ascii
            with open(filepath, 'rb') as file:
               file.seek(offset) # mover el puntero del archivo hasta la posicion inicial pedida
               data = file.read(size) # leer solo la cantidad de bytes solicitada

            # enviar linea de estado "0 ok" indicando exito
            self.send_response(CODE_OK, "OK")

            if is_raw:
                # -MODO RAW-

                # cabecera content-length con el tamaño del bloque de datos + \r\n
                header =f"{CONTENT_LENGTH_PREFIX} {size}{EOL}"
                # linea vacia separcadora entre cabecera y cuerpo
                header += EOL
                # envio de cabecera + datos o N biyes del trozo de archivo.
                self.sock.send(header.encode('ascii'))
                self.sock.sendall(data)

            else:
                # -MODO BASE 64-

                # el protocolo exige codificar los bytes a base64 para enviarlos como texto
                encoded_data = b64encode(data)
                # convertir los bytes de base64 a string para poder sumarle el \r\n (eol)
                # y codificar todo junto a ascii para que el socket pueda mandarlo
                payload = encoded_data.decode('ascii') + EOL
                # sendall (en lugar de send) asegura que si el bloque Base64 es muy grande, se envíe completo antes de seguir
                self.sock.sendall(payload.encode('ascii'))

        except (BrokenPipeError, ConnectionResetError):
            # El cliente cerró la conexión
            pass
        except Exception:
            self.send_error(INTERNAL_ERROR)
            return

    def process_command(self, command: str) -> bool:
        """
        Procesa un comando. Devuelve False si debe cerrarse la conexion.
        """
        parts = command.split()

        # comando no valido
        if not parts:
            self.send_error(BAD_REQUEST)
            return True

        # comando y argumentos
        cmd = parts[0]
        args = parts[1:]

        if cmd == "quit":
            return self.handle_quit(args)
        elif cmd == "help":
            self.handle_help()
            return True
        elif cmd == "get_file_listing":
            self.handle_get_file_listing()
            return True
        elif cmd == "get_metadata":
            self.handle_get_metadata(args)
            return True
        elif cmd == "get_slice":
             self.handle_get_slice(args)
             return True
        else:
            self.send_error(INVALID_COMMAND)
            return True


    def handle_quit(self, args: list[str]) -> bool:
        """
        Maneja el comando quit. Devuelve False para cerrar la conexion.
        """
        # Validar que quit no tenga argumentos
        if args:
            self.send_error(INVALID_ARGUMENTS)
            return True

        self.send_response(CODE_OK, "OK")

        print("Closing connection...")

        return False

    def handle_help(self) -> None:
        """
        Maneja el comando help.
        """
        try:
            self.send_response(CODE_OK, "OK")

            # enviamos los comandos
            for cmd in COMMANDS:
                self.sock.send(f"{cmd}{EOL}".encode('ascii'))

            self.sock.send(EOL.encode('ascii'))

            print("Request: help")
        except (BrokenPipeError, ConnectionResetError):
            pass

    def handle_get_file_listing(self) -> None:
        """
        Maneja el comando get_file_listing.
        """

        try:
            files = []
            # buscamos los archivos
            for f in os.listdir(self.dir):
                if os.path.isfile(os.path.join(self.dir, f)):
                    files.append(f)

            self.send_response(CODE_OK, "OK")

            # enviamos los nombres de los archivos
            for f in files:
                self.sock.send(f"{f}{EOL}".encode('ascii'))

            self.sock.send(EOL.encode('ascii'))

            print("Request: get_file_listing")

        # En caso de error OSError
        except OSError:
            self.send_error(INTERNAL_ERROR)
        # El cliente cerró la conexión, ignorar
        except (BrokenPipeError, ConnectionResetError):
            pass


    def handle_get_metadata(self, args: list[str]) -> None:
        """
        Maneja el comando get_metadata.
        """

        # 201 La cantidad de argumentos no corresponde.
        if len(args) != 1:
            self.send_error(INVALID_ARGUMENTS)
            return

        filename = args[0]
        # unir el directorio base con el nombre del archivo para tener la ruta real
        filepath = os.path.join(self.dir, filename)

        # 202 El pedido se refiere a un archivo inexistente.
        if not os.path.isfile(filepath):
            self.send_error(FILE_NOT_FOUND)
            return

        try:
            # obtenemos el tamaño
            size = os.path.getsize(filepath)

            self.send_response(CODE_OK, "OK")

            self.sock.send(f"{size}{EOL}".encode('ascii'))

            print(f"Request: get_metadata {filename}")

        # En caso de error OSError
        except OSError:
            self.send_error(INTERNAL_ERROR)
        # El cliente cerró la conexión, ignorar
        except (BrokenPipeError, ConnectionResetError):
            pass
