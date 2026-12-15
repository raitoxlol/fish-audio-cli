"""The model header, human labels and aliases used by both entry points."""

import re

MODEL_NAMES = {
    "s3-pro-free": "S3 Free",
    "s3-pro": "S3 Pro",
    "drama-3": "Drama 3",
    "s2.1-pro-free": "S2.1 Free",
    "s2.1-pro": "S2.1 Pro",
    "s2-pro": "S2 Pro",
    "s1": "S1",
}
MODELS = tuple(MODEL_NAMES)
DEFAULT_MODEL = "s3-pro-free"


def _key(value: str) -> str:
    return re.sub(r"[\s_-]+", "", value.lower())


ALIASES = {
    _key(name): model for model, label in MODEL_NAMES.items() for name in (model, label)
}
ALIASES["s3"] = DEFAULT_MODEL


def model_id(value: str) -> str:
    """Only a recognized ID can reach Fish, which falls back on unknown models."""
    return ALIASES.get(_key(value), value.strip().lower())


def model_choices(value: str) -> list[str]:
    """An exact 'S3 Pro' match must win over the 's3-pro-free' prefix."""
    key = _key(value)
    if key in ALIASES and key != "s3":
        return [ALIASES[key]]
    return [
        model
        for model in MODELS
        if _key(model).startswith(key) or _key(MODEL_NAMES[model]).startswith(key)
    ]


def billing(model: str) -> str:
    return "Free" if model.endswith("-free") else "API credit"
