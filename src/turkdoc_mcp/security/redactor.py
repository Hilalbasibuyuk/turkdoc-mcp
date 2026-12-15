import re
from dataclasses import dataclass, field

_IBAN_RE = re.compile(r"(?i)\bTR\d{2}(?:[\s\-]?\d{4}){5}[\s\-]?\d{2}\b")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_CARD_RE = re.compile(r"(?<!\d)(?:\d{4}[\s\-]?){3}\d{4}(?!\d)")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+90|0090|0)[\s\-]?\(?[2-5]\d{2}\)?[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2}(?!\d)"
)
_TCKN_RE = re.compile(r"(?<!\d)[1-9]\d{10}(?!\d)")


def is_valid_tckn(number: str) -> bool:
    """Resmi 10. ve 11. hane kuraliyla T.C. Kimlik Numarasi dogrulamasi."""
    if len(number) != 11 or not number.isdigit() or number[0] == "0":
        return False
    digits = [int(ch) for ch in number]
    odd_sum = sum(digits[0:9:2])
    even_sum = sum(digits[1:8:2])
    if ((odd_sum * 7) - even_sum) % 10 != digits[9]:
        return False
    return sum(digits[:10]) % 10 == digits[10]


def is_valid_tr_iban(raw: str) -> bool:
    """ISO 7064 Mod-97 algoritmasiyla TR IBAN dogrulamasi."""
    cleaned = re.sub(r"[\s\-]+", "", raw).upper()
    if len(cleaned) != 26 or not cleaned.startswith("TR") or not cleaned[2:].isdigit():
        return False
    rearranged = cleaned[4:] + cleaned[:4]
    numeric = "".join(str(ord(ch) - 55) if ch.isalpha() else ch for ch in rearranged)
    return int(numeric) % 97 == 1


def is_valid_luhn(raw: str) -> bool:
    """Luhn algoritmasiyla 16 haneli kart numarasi dogrulamasi."""
    digits = [int(ch) for ch in raw if ch.isdigit()]
    if len(digits) != 16:
        return False
    total = 0
    for idx, digit in enumerate(reversed(digits)):
        if idx % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


@dataclass(slots=True)
class RedactionResult:
    text: str
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def total_masked(self) -> int:
        return sum(self.counts.values())


class TurkishPIIRedactor:
    """Dis LLM'e veri cikmadan once KVKK kapsamindaki verileri maskeler."""

    def redact(self, text: str) -> RedactionResult:
        if not text:
            return RedactionResult(text=text)

        counts: dict[str, int] = {}
        token_maps: dict[str, dict[str, str]] = {}

        def _placeholder(label: str, canonical_value: str) -> str:
            mapping = token_maps.setdefault(label, {})
            if canonical_value not in mapping:
                mapping[canonical_value] = f"<{label}_{len(mapping) + 1}>"
            counts[label] = counts.get(label, 0) + 1
            return mapping[canonical_value]

        # 1. TR IBAN
        def _sub_iban(match: re.Match[str]) -> str:
            raw = match.group(0)
            if not is_valid_tr_iban(raw):
                return raw
            return _placeholder("IBAN", re.sub(r"[\s\-]+", "", raw).upper())

        # 2. E-posta
        def _sub_email(match: re.Match[str]) -> str:
            raw = match.group(0)
            return _placeholder("EMAIL", raw.lower())

        # 3. Kredi Karti
        def _sub_card(match: re.Match[str]) -> str:
            raw = match.group(0)
            if not is_valid_luhn(raw):
                return raw
            return _placeholder("KART", re.sub(r"\D", "", raw))

        # 4. Telefon
        def _sub_phone(match: re.Match[str]) -> str:
            raw = match.group(0)
            return _placeholder("TELEFON", re.sub(r"\D", "", raw))

        # 5. T.C. Kimlik No
        def _sub_tckn(match: re.Match[str]) -> str:
            raw = match.group(0)
            if not is_valid_tckn(raw):
                return raw
            return _placeholder("TCKN", raw)

        masked = _IBAN_RE.sub(_sub_iban, text)
        masked = _EMAIL_RE.sub(_sub_email, masked)
        masked = _CARD_RE.sub(_sub_card, masked)
        masked = _PHONE_RE.sub(_sub_phone, masked)
        masked = _TCKN_RE.sub(_sub_tckn, masked)

        return RedactionResult(text=masked, counts=counts)