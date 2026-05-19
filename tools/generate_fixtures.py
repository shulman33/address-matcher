"""Synthesize the benchmark dataset.

Writes fixtures/benchmark.json with one request body per workload:
  A: 10 candidates per request
  B: 100 candidates per request
  C: 1000 candidates per request

Each candidate list mixes (a) varied renderings of the query target
and (b) realistic NYC/Newark-area distractor addresses. Variation
covers: abbreviation differences (St vs Street), state code vs full
name, unit prefix variants (Apt, Unit, #, Apt.), reordered/missing
unit. Seeded RNG so the dataset is reproducible.
"""

import argparse
import json
import random
from pathlib import Path

_STREETS_NY = [
    "Main St", "Broadway", "Atlantic Ave", "Bedford Ave", "Court St",
    "Flatbush Ave", "Smith St", "5th Ave", "7th Ave", "Ocean Pkwy",
    "Eastern Pkwy", "Bay Ridge Ave", "Kings Hwy", "Coney Island Ave",
    "Park Pl", "Union St", "Henry St", "Clinton St", "Hicks St", "Pacific St",
]
_STREETS_NJ = [
    "Market St", "Broad St", "Halsey St", "Mulberry St", "Springfield Ave",
    "Branford Pl", "Washington St", "Bergen St", "Frelinghuysen Ave",
    "Clinton Ave", "Central Ave", "Park Ave", "Grove St", "Newark Ave",
    "Communipaw Ave",
]
_CITIES = [
    ("Brooklyn", "NY", ["11201", "11215", "11217", "11231", "11238"]),
    ("Queens", "NY", ["11101", "11103", "11354", "11375", "11691"]),
    ("Manhattan", "NY", ["10001", "10002", "10011", "10014", "10025"]),
    ("Newark", "NJ", ["07101", "07102", "07104", "07105", "07107"]),
    ("Jersey City", "NJ", ["07302", "07304", "07305", "07306", "07307"]),
]
_STREET_ABBREV = {
    "St": "Street", "Ave": "Avenue", "Blvd": "Boulevard", "Rd": "Road",
    "Dr": "Drive", "Ln": "Lane", "Ct": "Court", "Pl": "Place",
    "Pkwy": "Parkway", "Hwy": "Highway",
}
_STATE_FULL = {"NY": "New York", "NJ": "New Jersey"}
_UNIT_PREFIXES = ["Apt", "Apt.", "Unit", "Suite", "Ste", "#"]


def _gen_address(rng: random.Random) -> dict:
    city, state, zips = rng.choice(_CITIES)
    streets = _STREETS_NY if state == "NY" else _STREETS_NJ
    return {
        "house": str(rng.randint(1, 9999)),
        "street": rng.choice(streets),
        "city": city,
        "state": state,
        "zip": rng.choice(zips),
        "unit": str(rng.randint(1, 999)) if rng.random() < 0.3 else None,
    }


def _vary(addr: dict, rng: random.Random) -> str:
    street = addr["street"]
    if rng.random() < 0.5:
        for short, long in _STREET_ABBREV.items():
            if street.endswith(" " + short):
                street = street[: -len(short)] + long
                break
    state = _STATE_FULL[addr["state"]] if rng.random() < 0.3 else addr["state"]
    parts = [f"{addr['house']} {street}"]
    if addr["unit"] is not None and rng.random() < 0.8:
        prefix = rng.choice(_UNIT_PREFIXES)
        parts.append(f"{prefix} {addr['unit']}")
    parts.append(addr["city"])
    parts.append(f"{state} {addr['zip']}")
    return ", ".join(parts)


def _build_request(rng: random.Random, n_candidates: int) -> dict:
    target = _gen_address(rng)
    query = _vary(target, rng)
    candidates = [_vary(target, rng)]
    for _ in range(n_candidates - 1):
        candidates.append(_vary(_gen_address(rng), rng))
    rng.shuffle(candidates)
    return {"query": query, "candidates": candidates}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=20260518)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    bench = {
        "A": _build_request(rng, 10),
        "B": _build_request(rng, 100),
        "C": _build_request(rng, 1000),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(bench, indent=2))
    sizes = ", ".join(f"{k}={len(v['candidates'])}" for k, v in bench.items())
    print(f"wrote {args.output} ({sizes})")


if __name__ == "__main__":
    main()
