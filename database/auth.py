
import hashlib
import hmac
import secrets
import re

from database.db import get_connection


# Password hashing settings
ITERATIONS = 600_000


def hash_password(password):

    salt = secrets.token_bytes(16)

    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        ITERATIONS
    )

    return (
        salt.hex() + "$" + password_hash.hex()
    )


def verify_password(password, stored_hash):

    try:
        salt_hex, password_hash_hex = stored_hash.split("$")

        salt = bytes.fromhex(salt_hex)

        expected_hash = bytes.fromhex(password_hash_hex)

        actual_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            ITERATIONS
        )

        return hmac.compare_digest(
            actual_hash,
            expected_hash
        )

    except (ValueError, TypeError):
        return False


def register_user(full_name, email, password):

    full_name = full_name.strip()
    email = email.strip().lower()

    if not full_name:
        return False, "Full name is required."

    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return False, "Enter a valid email address."

    if len(password) < 8:
        return False, "Password must contain at least 8 characters."

    password_hash = hash_password(password)

    connection = get_connection()

    try:

        connection.execute(
            """
            INSERT INTO users
            (full_name, email, password_hash, role)
            VALUES (?, ?, ?, ?)
            """,
            (
                full_name,
                email,
                password_hash,
                "customer"
            )
        )

        connection.commit()

        return True, "Account created successfully!"

    except Exception as error:

        if "UNIQUE constraint failed" in str(error):
            return False, "This email is already registered."

        return False, "Registration failed. Please try again."

    finally:
        connection.close()


def authenticate_user(email, password):

    email = email.strip().lower()

    connection = get_connection()

    try:

        user = connection.execute(
            """
            SELECT user_id, full_name, email,
                   password_hash, role
            FROM users
            WHERE email = ?
            """,
            (email,)
        ).fetchone()

        if user is None:
            return None

        if not verify_password(
            password,
            user["password_hash"]
        ):
            return None

        return {
            "user_id": user["user_id"],
            "full_name": user["full_name"],
            "email": user["email"],
            "role": user["role"]
        }

    finally:
        connection.close()
