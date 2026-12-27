import re


class InvalidPhoneError(ValueError):
    pass


def normalize_phone_pe(raw: str) -> str:
    """Heuristic Peru E.164 normalizer (+51 9XXXXXXXX), not a full libphonenumber-level
    validator — Peru mobiles are 9 digits; WhatsApp's `wa_id`/`from` already arrives as
    digits-only with the country code (e.g. "51987654321"), which this also accepts.
    """
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 9:
        candidate = "51" + digits
    elif digits.startswith("51") and len(digits) == 11:
        candidate = digits
    else:
        candidate = None
    if not candidate:
        raise InvalidPhoneError(f"'{raw}' no es un teléfono peruano válido. Usa el formato 9XXXXXXXX o +51 9XXXXXXXX.")
    return "+" + candidate
