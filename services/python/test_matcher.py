import sys

import pytest

from matcher import _band_for, match_query, normalize, parse, score
from models import Address, Band


class TestParse:
    def test_full_address_with_unit(self) -> None:
        addr = parse("123 Main St, Apt 4, New York, NY 10001")
        assert addr.house_number == "123"
        assert addr.street == "Main St"
        assert addr.unit == "4"
        assert addr.city == "New York"
        assert addr.state == "NY"
        assert addr.zip == "10001"

    def test_two_letter_state_code(self) -> None:
        addr = parse("456 Broadway, NYC, NY 11201")
        assert addr.state == "NY"
        assert addr.zip == "11201"

    def test_full_state_name(self) -> None:
        addr = parse("789 Pine Rd, Newark, New Jersey 07102")
        assert addr.state == "NJ"
        assert addr.city == "Newark"

    def test_zip_with_plus_four(self) -> None:
        addr = parse("1 Main St, Brooklyn, NY 11201-1234")
        assert addr.zip == "11201"

    def test_no_unit(self) -> None:
        addr = parse("123 Main St, Brooklyn, NY 11201")
        assert addr.unit is None

    def test_no_comma_means_no_city(self) -> None:
        addr = parse("123 Main St")
        assert addr.house_number == "123"
        assert addr.street == "Main St"
        assert addr.city is None

    def test_unparseable_input(self) -> None:
        addr = parse("totally bogus xyz")
        assert addr.house_number is None
        assert addr.zip is None

    def test_period_in_unit_prefix(self) -> None:
        addr = parse("123 Main St, Apt. 4B, Brooklyn, NY 11201")
        assert addr.unit == "4B"

    def test_hash_unit(self) -> None:
        addr = parse("123 Main St #5, Brooklyn, NY 11201")
        assert addr.unit == "5"

    def test_state_in_street_name_does_not_steal(self) -> None:
        addr = parse("123 New York Ave, Brooklyn, NY 11201")
        assert addr.state == "NY"
        assert addr.street == "New York Ave"

    def test_house_number_with_letter_suffix(self) -> None:
        addr = parse("123a Main St, Brooklyn, NY 11201")
        assert addr.house_number == "123a"


class TestNormalize:
    def test_lowercase(self) -> None:
        a = Address(street="Main St")
        assert normalize(a).street == "main street"

    def test_abbreviation_expansion(self) -> None:
        a = Address(street="Main St")
        assert normalize(a).street == "main street"

    def test_directional_expansion(self) -> None:
        a = Address(street="N Main Ave")
        assert normalize(a).street == "north main avenue"

    def test_state_preserved(self) -> None:
        a = Address(state="NY")
        assert normalize(a).state == "NY"

    def test_zip_preserved(self) -> None:
        a = Address(zip="10001")
        assert normalize(a).zip == "10001"

    def test_punctuation_stripped(self) -> None:
        a = Address(city="New York,")
        assert normalize(a).city == "new york"

    def test_whitespace_collapsed(self) -> None:
        a = Address(street="Main    St")
        assert normalize(a).street == "main street"

    def test_none_stays_none(self) -> None:
        a = Address()
        n = normalize(a)
        assert n.street is None
        assert n.city is None


class TestScore:
    def _normalized(self, raw: str) -> Address:
        return normalize(parse(raw))

    def test_exact_match(self) -> None:
        q = self._normalized("123 Main St, Brooklyn, NY 11201")
        c = self._normalized("123 Main St, Brooklyn, NY 11201")
        points, matches = score(q, c)
        assert points == 95
        assert matches.house_number
        assert matches.street
        assert matches.city
        assert matches.state
        assert matches.zip
        assert not matches.unit

    def test_abbreviation_difference_still_matches(self) -> None:
        q = self._normalized("123 Main St, Brooklyn, NY 11201")
        c = self._normalized("123 Main Street, Brooklyn, NY 11201")
        points, _ = score(q, c)
        assert points == 95

    def test_full_state_name_matches_code(self) -> None:
        q = self._normalized("123 Main St, Brooklyn, NY 11201")
        c = self._normalized("123 Main St, Brooklyn, New York 11201")
        points, _ = score(q, c)
        assert points == 95

    def test_wrong_house_number(self) -> None:
        q = self._normalized("123 Main St, Brooklyn, NY 11201")
        c = self._normalized("456 Main St, Brooklyn, NY 11201")
        points, matches = score(q, c)
        assert points == 70
        assert not matches.house_number

    def test_completely_unrelated(self) -> None:
        q = self._normalized("123 Main St, Brooklyn, NY 11201")
        c = self._normalized("999 Other Ave, Newark, NJ 07102")
        points, _ = score(q, c)
        assert points == 0

    def test_missing_unit_on_one_side_scores_zero(self) -> None:
        q = self._normalized("123 Main St Apt 4, Brooklyn, NY 11201")
        c = self._normalized("123 Main St, Brooklyn, NY 11201")
        _, matches = score(q, c)
        assert not matches.unit


class TestBand:
    def test_high_threshold(self) -> None:
        assert _band_for(0.85) == Band.HIGH
        assert _band_for(0.95) == Band.HIGH

    def test_medium_range(self) -> None:
        assert _band_for(0.50) == Band.MEDIUM
        assert _band_for(0.84) == Band.MEDIUM

    def test_low_range(self) -> None:
        assert _band_for(0.49) == Band.LOW
        assert _band_for(0.0) == Band.LOW


class TestMatchQuery:
    def test_picks_highest_score(self) -> None:
        r = match_query(
            "123 Main St, Brooklyn, NY 11201",
            [
                "999 Other Ave, Newark, NJ 07102",
                "123 Main Street, Brooklyn, NY 11201",
            ],
        )
        assert r.best_match == "123 Main Street, Brooklyn, NY 11201"
        assert r.best_band == Band.HIGH

    def test_tie_breaks_to_first(self) -> None:
        r = match_query(
            "123 Main St, Brooklyn, NY 11201",
            [
                "123 Main St, Brooklyn, NY 11201",
                "123 Main Street, Brooklyn, NY 11201",
            ],
        )
        assert r.best_match == "123 Main St, Brooklyn, NY 11201"

    def test_unparseable_query_returns_first_candidate(self) -> None:
        r = match_query(
            "totally bogus xyz",
            ["123 Main St, Brooklyn, NY 11201", "456 Other Ave, NY 10001"],
        )
        assert r.best_score == 0.0
        assert r.best_band == Band.LOW
        assert r.best_match == "123 Main St, Brooklyn, NY 11201"

    def test_field_matches_shape(self) -> None:
        r = match_query(
            "123 Main St, Brooklyn, NY 11201",
            ["123 Main St, Brooklyn, NY 11201"],
        )
        fm = r.all_scores[0].field_matches
        assert fm.house_number
        assert fm.street
        assert fm.city
        assert fm.state
        assert fm.zip
        assert not fm.unit


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
