"""Create the first admin account (users row plus SQL Server login).

Uses the same server-only, locked Admin setup as the desktop application.
"""
import getpass

import pyodbc

from backend.models.user import User
from backend.services.auth_service import AuthService
from backend.utils.exceptions import DuplicateUsernameError


def ask_password() -> str:
    password = getpass.getpass("Password: ")
    again = getpass.getpass("Repeat password: ")
    if password != again:
        raise ValueError("The two passwords do not match.")
    return password


def main() -> None:
    auth = AuthService()
    try:
        if not auth.needs_setup():
            print("An Admin already exists or setup is unavailable on this computer.")
            return
        username = input("Admin username: ").strip()
        full_name = input("Full name: ").strip()
        password = ask_password()
        auth.create_first_account(User(username, "", "admin", full_name), password)
        print(f"Admin '{username}' created. You can log in now.")
    except (ValueError, PermissionError, DuplicateUsernameError, pyodbc.Error) as error:
        print(f"Could not create the admin: {error}")


if __name__ == "__main__":
    main()
