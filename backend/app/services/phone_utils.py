import re


def normalize_phone_number(phone_number: str) -> str:
    compact = re.sub(r"[\s().-]", "", phone_number.strip())
    if compact.startswith("+"):
        normalized = compact
    elif re.fullmatch(r"91[6-9]\d{9}", compact):
        normalized = f"+{compact}"
    elif re.fullmatch(r"0?[6-9]\d{9}", compact):
        normalized = f"+91{compact.removeprefix('0')}"
    else:
        raise ValueError("Phone number must be E.164 or a valid 10-digit Indian mobile number")

    if not re.fullmatch(r"\+[1-9]\d{7,14}", normalized):
        raise ValueError("Phone number must be a valid E.164 number")
    if normalized.startswith("+91") and not re.fullmatch(r"\+91[6-9]\d{9}", normalized):
        raise ValueError("Indian mobile numbers must contain 10 digits and start with 6-9")
    return normalized
