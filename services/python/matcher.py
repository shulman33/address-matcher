import re

from models import Address, Band, CandidateScore, FieldMatches, MatchResponse

_ZIP_RE = re.compile(r"\b(\d{5})(?:-\d{4})?\b")
_STATE_RE = re.compile(
    r"\b(NY|NJ|New York|New Jersey)\b\s*,?\s*$",
    re.IGNORECASE,
)
_UNIT_RE = re.compile(
    r"(?i)(?:apt|apartment|unit|suite|ste|#)\s*([a-z0-9]+)",
)
_HOUSE_RE = re.compile(r"^\s*(\d+[a-z]?)", re.IGNORECASE)

_STATE_LOOKUP = {
    "ny": "NY",
    "new york": "NY",
    "nj": "NJ",
    "new jersey": "NJ",
}

_ABBREV = {
    "st": "street",
    "ave": "avenue",
    "blvd": "boulevard",
    "rd": "road",
    "dr": "drive",
    "ln": "lane",
    "ct": "court",
    "pl": "place",
    "n": "north",
    "s": "south",
    "e": "east",
    "w": "west",
}

_PUNCT_RE = re.compile(r"[.,#]")
_WS_RE = re.compile(r"\s+")

_WEIGHTS: dict[str, int] = {
    "house_number": 25,
    "street": 30,
    "zip": 15,
    "city": 15,
    "state": 10,
    "unit": 5,
}


def parse(raw: str) -> Address:
    """Parse a raw address string into an Address. Tolerates partial parses."""
    s = raw.replace(".", "")

    zip_code: str | None = None
    zip_matches = list(_ZIP_RE.finditer(s))
    if zip_matches:
        m = zip_matches[-1]
        zip_code = m.group(1)
        s = s[: m.start()] + s[m.end() :]

    state_code: str | None = None
    state_match = _STATE_RE.search(s)
    if state_match:
        state_code = _STATE_LOOKUP[state_match.group(1).lower()]
        s = s[: state_match.start()] + s[state_match.end() :]

    unit: str | None = None
    unit_match = _UNIT_RE.search(s)
    if unit_match:
        unit = unit_match.group(1)
        s = s[: unit_match.start()] + s[unit_match.end() :]

    house_number: str | None = None
    house_match = _HOUSE_RE.match(s)
    if house_match:
        house_number = house_match.group(1)
        s = s[house_match.end() :]

    street: str | None = None
    city: str | None = None
    if "," in s:
        street_part, rest = s.split(",", 1)
        street = street_part.strip() or None
        city = rest.replace(",", " ").strip() or None
    else:
        street = s.strip() or None

    return Address(
        house_number=house_number,
        street=street,
        unit=unit,
        city=city,
        state=state_code,
        zip=zip_code,
    )


def _normalize_field(value: str | None) -> str | None:
    if value is None:
        return None
    s = value.lower()
    s = _PUNCT_RE.sub("", s)
    s = _WS_RE.sub(" ", s).strip()
    if not s:
        return None
    tokens = [_ABBREV.get(t, t) for t in s.split(" ")]
    return " ".join(tokens)


def normalize(addr: Address) -> Address:
    return Address(
        house_number=_normalize_field(addr.house_number),
        street=_normalize_field(addr.street),
        unit=_normalize_field(addr.unit),
        city=_normalize_field(addr.city),
        state=addr.state,
        zip=addr.zip,
    )


def _band_for(score_value: float) -> Band:
    if score_value >= 0.85:
        return Band.HIGH
    if score_value >= 0.50:
        return Band.MEDIUM
    return Band.LOW


def score(query: Address, candidate: Address) -> tuple[int, FieldMatches]:
    """Return (points_awarded, field_matches) for a query/candidate pair.

    Both Address instances must already be normalized.
    """
    matches: dict[str, bool] = {}
    points = 0
    for field, weight in _WEIGHTS.items():
        q = getattr(query, field)
        c = getattr(candidate, field)
        is_match = q is not None and c is not None and q == c
        matches[field] = is_match
        if is_match:
            points += weight
    return points, FieldMatches(**matches)


def match_query(query_raw: str, candidates_raw: list[str]) -> MatchResponse:
    """Run the full match pipeline: parse, normalize, score every candidate, pick best."""
    query_addr = normalize(parse(query_raw))

    all_scores: list[CandidateScore] = []
    best_idx = 0
    best_points = -1
    for i, cand_raw in enumerate(candidates_raw):
        cand_addr = normalize(parse(cand_raw))
        points, field_matches = score(query_addr, cand_addr)
        score_value = points / 100
        all_scores.append(
            CandidateScore(
                candidate=cand_raw,
                score=score_value,
                band=_band_for(score_value),
                field_matches=field_matches,
            )
        )
        if points > best_points:
            best_points = points
            best_idx = i

    best = all_scores[best_idx]
    return MatchResponse(
        best_match=best.candidate,
        best_score=best.score,
        best_band=best.band,
        all_scores=all_scores,
    )
