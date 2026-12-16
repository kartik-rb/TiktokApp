"""Per-market defaults. A shop's currency/timezone come from its region and can be overridden in the DB."""

REGION_DEFAULTS: dict[str, tuple[str, str]] = {
    # SEA
    "ID": ("IDR", "Asia/Jakarta"),
    "MY": ("MYR", "Asia/Kuala_Lumpur"),
    "SG": ("SGD", "Asia/Singapore"),
    "PH": ("PHP", "Asia/Manila"),
    "TH": ("THB", "Asia/Bangkok"),
    "VN": ("VND", "Asia/Ho_Chi_Minh"),
    # Others (for later expansion)
    "US": ("USD", "America/Los_Angeles"),
    "GB": ("GBP", "Europe/London"),
    "UK": ("GBP", "Europe/London"),
    "MX": ("MXN", "America/Mexico_City"),
    "ES": ("EUR", "Europe/Madrid"),
    "DE": ("EUR", "Europe/Berlin"),
    "FR": ("EUR", "Europe/Paris"),
    "IT": ("EUR", "Europe/Rome"),
    "IE": ("EUR", "Europe/Dublin"),
    "JP": ("JPY", "Asia/Tokyo"),
    "BR": ("BRL", "America/Sao_Paulo"),
}


def region_defaults(region: str | None) -> tuple[str, str]:
    return REGION_DEFAULTS.get((region or "").upper(), ("USD", "UTC"))
