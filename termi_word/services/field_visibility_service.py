"""按词书读取和保存 CSV 字段可见性。"""
from __future__ import annotations

import json


VISIBLE_FIELDS = ("zh", "en", "us", "c", "core", "ex", "exz")


def load_visible_fields(setting, deck_name: str) -> set[str]:
    """读取词书字段可见性；首次配置沿用旧的全局显示偏好。"""
    try:
        config = json.loads(getattr(setting, "csv_column_visibility", None) or "{}")
    except (json.JSONDecodeError, TypeError):
        config = {}

    if isinstance(config, dict) and deck_name in config:
        fields = config[deck_name]
        if isinstance(fields, list):
            return {field for field in fields if field in VISIBLE_FIELDS}

    visible = {"zh", "c", "core"}
    if getattr(setting, "show_us", True):
        visible.add("us")
    if getattr(setting, "show_en", True):
        visible.add("en")
    if getattr(setting, "show_examples", True):
        visible.update(("ex", "exz"))
    return visible


def save_visible_fields(setting, deck_name: str, visible_fields: set[str]) -> None:
    """保存当前词书字段集合，并保留其他词书的设置。"""
    try:
        config = json.loads(getattr(setting, "csv_column_visibility", None) or "{}")
    except (json.JSONDecodeError, TypeError):
        config = {}
    if not isinstance(config, dict):
        config = {}

    config[deck_name] = [field for field in VISIBLE_FIELDS if field in visible_fields]
    setting.csv_column_visibility = json.dumps(config, ensure_ascii=False)
