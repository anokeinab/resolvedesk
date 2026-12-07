"""Interactive local utility for creating an administrator without hardcoding credentials. Run with python -m backend.scripts.create_admin."""

import sqlite3
import warnings
from getpass import getpass, GetPassWarning

from backend.app.database.connection import db, init_db
from backend.app.core.security import hash_password


def create_admin():
    """Prompt for account details, validate hidden password input, and insert an active administrator."""
    print("\n=== ResolveDesk Administrator Setup ===\n")

    username = input("Username: ").strip()
    full_name = input("Full name: ").strip()
    email = input("Email address: ").strip().lower()

    if not username or not full_name or not email:
        print("All fields are required.")
        return

    # Basic format check only; this does not verify ownership of the address.
    if "@" not in email:
        print("Invalid email address.")
        return

    # Prevent passwords from being displayed
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)

            password = getpass("Password: ")
            confirmation = getpass("Confirm password: ")

    except GetPassWarning:
        print("Secure password input unavailable.")
        return

    if not 15 <= len(password) <= 128:
        print("Password must contain 15 to 128 characters.")
        return

    if password != confirmation:
        print("Passwords do not match.")
        return

    # Store only the derived hash, never the entered password.
    password_hash = hash_password(password)

    try:
        with db() as conn:
            conn.execute(
                """
                INSERT INTO users (
                    username,
                    full_name,
                    email,
                    password_hash,
                    role,
                    is_active
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    username,
                    full_name,
                    email,
                    password_hash,
                    "admin",
                    1,
                ),
            )

        print("\nAdministrator created successfully.")
        print(f"Username: {username}")
        print("Role: admin")

    # The database enforces username and email uniqueness.
    except sqlite3.IntegrityError:
        print("Account creation failed: check for duplicate username or email.")


# Running as a module initializes missing tables before prompting.
if __name__ == "__main__":
    init_db()
    create_admin()
