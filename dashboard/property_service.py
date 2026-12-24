
from database.db import get_connection


VALID_PROPERTY_TYPES = [
    "Residential",
    "Agriculture",
    "Commercial",
    "Industrial"
]


def add_property(user_id, property_name, property_type, location):

    property_name = property_name.strip()
    location = location.strip()

    if not property_name:
        return False, "Property name is required."

    if property_type not in VALID_PROPERTY_TYPES:
        return False, "Invalid property type."

    if not user_id:
        return False, "Invalid user account."

    connection = get_connection()

    try:
        connection.execute(
            """
            INSERT INTO properties
            (user_id, property_name, property_type, location)
            VALUES (?, ?, ?, ?)
            """,
            (
                user_id,
                property_name,
                property_type,
                location
            )
        )

        connection.commit()

        return True, "Property registered successfully!"

    except Exception:
        return False, "Unable to register property."

    finally:
        connection.close()


def get_user_properties(user_id):

    connection = get_connection()

    try:
        properties = connection.execute(
            """
            SELECT property_id,
                   property_name,
                   property_type,
                   location,
                   created_at
            FROM properties
            WHERE user_id = ?
            ORDER BY property_id DESC
            """,
            (user_id,)
        ).fetchall()

        return [dict(property) for property in properties]

    finally:
        connection.close()


def delete_property(user_id, property_id):

    connection = get_connection()

    try:
        cursor = connection.execute(
            """
            DELETE FROM properties
            WHERE property_id = ?
            AND user_id = ?
            """,
            (property_id, user_id)
        )

        connection.commit()

        if cursor.rowcount > 0:
            return True, "Property deleted successfully."

        return False, "Property not found or access denied."

    finally:
        connection.close()
