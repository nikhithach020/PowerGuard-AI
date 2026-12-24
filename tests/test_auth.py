import sys
from pathlib import Path
import uuid

# Add PowerGuard-AI project root to Python path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from database.auth import (
    register_user,
    authenticate_user
)

from database.db import get_connection


test_email = f"test_{uuid.uuid4().hex[:8]}@example.com"
test_password = "PowerGuard@123"

print("\n===== POWERGUARD AI AUTH TEST =====")

try:

    # Test 1: Registration
    success, message = register_user(
        "Test Customer",
        test_email,
        test_password
    )

    print("\nRegistration:", message)

    if not success:
        raise Exception("Registration test failed.")

    # Test 2: Correct password login
    user = authenticate_user(
        test_email,
        test_password
    )

    if user:
        print("\nLogin: SUCCESS")
        print("User:", user["full_name"])
        print("Role:", user["role"])
    else:
        raise Exception("Login test failed.")

    # Test 3: Incorrect password
    wrong_login = authenticate_user(
        test_email,
        "WrongPassword123"
    )

    if wrong_login is None:
        print("\nIncorrect password: REJECTED")
    else:
        raise Exception("Incorrect password was accepted.")

    print("\nALL AUTHENTICATION TESTS PASSED!")

finally:

    # Remove temporary test account
    connection = get_connection()

    connection.execute(
        "DELETE FROM users WHERE email = ?",
        (test_email,)
    )

    connection.commit()
    connection.close()