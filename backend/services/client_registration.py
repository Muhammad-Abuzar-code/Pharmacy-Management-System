"""One cashier-only request over TLS. SQL provisioning stays on the store server."""
import json
import socket
import socketserver
import ssl
from threading import Thread

import pyodbc

from backend.config.settings import Settings
from backend.models.user import User
from backend.services.auth_service import AuthService
from backend.utils.exceptions import DuplicateUsernameError, InactiveUserError, InvalidCredentialsError


def address():
    if not Settings.REGISTRATION_HOST:
        raise ValueError("Set REGISTRATION_HOST to the pharmacy server's certificate hostname.")
    return Settings.REGISTRATION_HOST, int(Settings.REGISTRATION_PORT)


def approve(data):
    if data.get("database") != Settings.DB_NAME or data.get("role") != "cashier":
        return "Only cashier registration for this store is allowed."
    try:
        name = data["full_name"].strip()
        if not 1 <= len(name) <= 100:
            return "Enter a full name up to 100 characters."
        user = User(data["username"], "", "cashier", name)
        AuthService().authorize_cashier(data["admin"], data["approval"], user, data["password"])
    except (PermissionError, InvalidCredentialsError, InactiveUserError):
        return "Authorization requires a valid, active Admin account."
    except DuplicateUsernameError:
        return "Username already in use."
    except (ValueError, pyodbc.Error):
        return "Registration failed. Check the username, password policy and server connection."
    return ""


class CashierRequest(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(8)
        try:
            with self.server.context.wrap_socket(self.request, server_side=True) as channel:
                with channel.makefile("rb") as stream:
                    data = json.loads(stream.readline(4096))
                    if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
                        return
                    channel.sendall(json.dumps(approve(data)).encode() + b"\n")
        except (OSError, KeyError, ValueError):
            return


def start_registration():
    if Settings.APP_MODE != "server":
        raise PermissionError("Only server mode can accept cashier registrations.")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(Settings.REGISTRATION_CERT, Settings.REGISTRATION_KEY, password="")
    server = socketserver.TCPServer(address(), CashierRequest)
    server.context = context
    Thread(target=server.serve_forever, daemon=True).start()
    return server


def request_cashier(user, password, admin, approval):
    if not Settings.is_client() or user.role != "cashier":
        raise PermissionError("Client registration is for cashiers only.")
    AuthService().check_new_user(user, password)
    if not admin or not approval:
        raise ValueError("Enter the approving Admin's username and password.")
    data = dict(database=Settings.DB_NAME, role="cashier", username=user.username, full_name=user.full_name,
                password=password, admin=admin, approval=approval)
    try:
        context = ssl.create_default_context(cafile=Settings.REGISTRATION_CA or None)
        with socket.create_connection(address(), timeout=10) as sock:
            with context.wrap_socket(sock, server_hostname=Settings.REGISTRATION_HOST) as channel:
                channel.sendall(json.dumps(data).encode() + b"\n")
                with channel.makefile("rb") as stream:
                    error = json.loads(stream.readline(4096))
    except ssl.SSLCertVerificationError:
        raise ValueError("The registration server certificate could not be verified.")
    except (OSError, json.JSONDecodeError):
        raise ValueError("Cannot confirm registration. Check the server app and try signing in before retrying.")
    if error:
        raise ValueError(error)
