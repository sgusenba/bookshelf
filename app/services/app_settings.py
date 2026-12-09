"""Runtime settings changed in the UI (stored in the app_settings table)."""

from typing import Any

from sqlalchemy.orm import Session

from app.models import AppSetting

DEFAULTS: dict[str, Any] = {
    "gemini_enabled": False,
    "auto_accept_matches": False,
    # On by default: it only does something once the model is installed (install.sh does that).
    "local_enabled": True,
}


def get(db: Session, key: str) -> Any:
    row = db.get(AppSetting, key)
    return row.value if row is not None else DEFAULTS.get(key)


def set_value(db: Session, key: str, value: Any) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value = value
    db.commit()
