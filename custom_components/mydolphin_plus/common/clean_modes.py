import logging
from enum import StrEnum

_LOGGER = logging.getLogger(__name__)


class CleanModes(StrEnum):
    REGULAR = "all"
    FAST_MODE = "short"
    FLOOR_ONLY = "floor"
    WATER_LINE = "water"
    ULTRA_CLEAN = "ultra"
    FULL_COVERAGE = "stairs"
    PICKUP = "pickup"


# ID of the features API entry that lists the clean modes
CLEANING_MODE_FEATURE = "2"

# Clean modes by the ID the features API gives them. The app shows these
# names, while the robot uses the values of CleanModes. None marks a mode the
# app hides, so Home Assistant leaves it out too.
CLEAN_MODE_FEATURES = {
    "291": CleanModes.REGULAR,
    "22": CleanModes.FAST_MODE,
    "23": CleanModes.FLOOR_ONLY,
    "211": CleanModes.FULL_COVERAGE,
    "292": None,  # Tic tac
}

# An AW6 (M600) lists 24 and 25 and cleans in ultra. Which is which is a guess:
# 22 and 23 are Fast mode and Floor only, the second and third modes in
# CleanModes, so 24 and 25 are likely the next two. Map them only when the robot
# lists both, which gives the same modes either way. A robot that lists one of
# them gets every mode, as for any unknown ID.
CLEAN_MODE_FEATURE_PAIR = {
    "24": CleanModes.WATER_LINE,
    "25": CleanModes.ULTRA_CLEAN,
}

# Keys of the cycle time presets for each clean mode, which older versions
# created as entities and kept in storage
LEGACY_CYCLE_TIME_KEYS = (
    "cycle_time_all",
    "cycle_time_short",
    "cycle_time_floor",
    "cycle_time_water",
    "cycle_time_ultra",
    "cycle_time_pickup",
)


def supported_clean_modes(features: object) -> list[CleanModes] | None:
    """
    Return the clean modes the features API lists.

    Return None when the API lists no clean modes, or one this integration
    doesn't know, so the caller can offer every mode instead.
    """
    if not isinstance(features, list):
        return None

    # The API sends IDs as text. Comparing them as text means an ID sent as a
    # number still maps, and one sent as a list can't raise a TypeError that
    # stops setup.
    by_id = {
        str(feature.get("id")): feature
        for feature in features
        if isinstance(feature, dict)
    }
    subs = (by_id.get(CLEANING_MODE_FEATURE) or {}).get("subFeatures")
    if not isinstance(subs, list):
        return None

    entries = [sub for sub in subs if isinstance(sub, dict)]
    ids = [str(sub.get("id")) for sub in entries]

    known = CLEAN_MODE_FEATURES
    if CLEAN_MODE_FEATURE_PAIR.keys() <= set(ids):
        known = CLEAN_MODE_FEATURES | CLEAN_MODE_FEATURE_PAIR

    unknown = [
        sub for sub, sub_id in zip(entries, ids, strict=True) if sub_id not in known
    ]
    if unknown:
        # Log the whole entries, which hold the names the app shows, so the IDs
        # can be added to CLEAN_MODE_FEATURES
        _LOGGER.warning(
            "Robot lists unknown clean modes, offering all of them: %s", unknown
        )
        return None

    modes = [mode for sub_id in ids if (mode := known[sub_id])]
    return modes or None
