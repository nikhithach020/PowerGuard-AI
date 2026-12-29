SIMULATOR_METADATA_KEYS = {
    "scenario",
    "scenario_id",
    "scenario_label"
}


def remove_simulator_metadata(value):
    if isinstance(value, dict):
        return {
            key: remove_simulator_metadata(item)
            for key, item in value.items()
            if str(key).lower() not in SIMULATOR_METADATA_KEYS
        }

    if isinstance(value, list):
        return [
            remove_simulator_metadata(item)
            for item in value
        ]

    if isinstance(value, tuple):
        return tuple(
            remove_simulator_metadata(item)
            for item in value
        )

    return value
