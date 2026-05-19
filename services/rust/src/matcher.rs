use std::collections::HashMap;
use std::sync::LazyLock;

use regex::Regex;
use serde::{Deserialize, Serialize};

static ZIP_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"\b(\d{5})(?:-\d{4})?\b").unwrap());
static STATE_RE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"(?i)\b(NY|NJ|New York|New Jersey)\b\s*,?\s*$").unwrap()
});
static UNIT_RE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"(?i)(?:apt|apartment|unit|suite|ste|#)\s*([a-z0-9]+)").unwrap()
});
static HOUSE_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"(?i)^\s*(\d+[a-z]?)").unwrap());
static PUNCT_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"[.,#]").unwrap());
static WS_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\s+").unwrap());

static ABBREV: LazyLock<HashMap<&'static str, &'static str>> = LazyLock::new(|| {
    HashMap::from([
        ("st", "street"),
        ("ave", "avenue"),
        ("blvd", "boulevard"),
        ("rd", "road"),
        ("dr", "drive"),
        ("ln", "lane"),
        ("ct", "court"),
        ("pl", "place"),
        ("n", "north"),
        ("s", "south"),
        ("e", "east"),
        ("w", "west"),
    ])
});

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "UPPERCASE")]
pub enum Band {
    High,
    Medium,
    Low,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, Default)]
pub struct Address {
    pub house_number: Option<String>,
    pub street: Option<String>,
    pub unit: Option<String>,
    pub city: Option<String>,
    pub state: Option<String>,
    pub zip: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct FieldMatches {
    pub house_number: bool,
    pub street: bool,
    pub unit: bool,
    pub city: bool,
    pub state: bool,
    pub zip: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CandidateScore {
    pub candidate: String,
    pub score: f64,
    pub band: Band,
    pub field_matches: FieldMatches,
}

#[derive(Debug, Clone, Deserialize)]
pub struct MatchRequest {
    pub query: String,
    pub candidates: Vec<String>,
}

#[derive(Debug, Clone, Serialize)]
pub struct MatchResponse {
    pub best_match: String,
    pub best_score: f64,
    pub best_band: Band,
    pub all_scores: Vec<CandidateScore>,
}

pub fn parse(raw: &str) -> Address {
    let mut s = raw.replace('.', "");

    let mut zip: Option<String> = None;
    let zip_match = ZIP_RE.captures_iter(&s).last();
    if let Some(captures) = zip_match {
        let group = captures.get(1).unwrap();
        zip = Some(group.as_str().to_string());
        let full = captures.get(0).unwrap();
        s = format!("{}{}", &s[..full.start()], &s[full.end()..]);
    }

    let mut state: Option<String> = None;
    if let Some(captures) = STATE_RE.captures(&s) {
        let group = captures.get(1).unwrap();
        state = Some(resolve_state(group.as_str()));
        let full = captures.get(0).unwrap();
        s = format!("{}{}", &s[..full.start()], &s[full.end()..]);
    }

    let mut unit: Option<String> = None;
    if let Some(captures) = UNIT_RE.captures(&s) {
        let group = captures.get(1).unwrap();
        unit = Some(group.as_str().to_string());
        let full = captures.get(0).unwrap();
        s = format!("{}{}", &s[..full.start()], &s[full.end()..]);
    }

    let mut house_number: Option<String> = None;
    if let Some(captures) = HOUSE_RE.captures(&s) {
        let group = captures.get(1).unwrap();
        house_number = Some(group.as_str().to_string());
        let full = captures.get(0).unwrap();
        s = s[full.end()..].to_string();
    }

    let (street, city) = match s.find(',') {
        Some(idx) => {
            let st = s[..idx].trim().to_string();
            let rest = s[idx + 1..].replace(',', " ");
            let city_str = rest.trim().to_string();
            (
                if st.is_empty() { None } else { Some(st) },
                if city_str.is_empty() { None } else { Some(city_str) },
            )
        }
        None => {
            let st = s.trim().to_string();
            (if st.is_empty() { None } else { Some(st) }, None)
        }
    };

    Address { house_number, street, unit, city, state, zip }
}

fn resolve_state(token: &str) -> String {
    match token.to_lowercase().as_str() {
        "ny" | "new york" => "NY".to_string(),
        "nj" | "new jersey" => "NJ".to_string(),
        other => panic!("state regex matched but lookup missed: {other}"),
    }
}

fn normalize_field(value: &Option<String>) -> Option<String> {
    let v = value.as_ref()?;
    let lowered = v.to_lowercase();
    let no_punct = PUNCT_RE.replace_all(&lowered, "");
    let collapsed = WS_RE.replace_all(&no_punct, " ");
    let trimmed = collapsed.trim();
    if trimmed.is_empty() {
        return None;
    }
    let expanded: Vec<&str> = trimmed
        .split(' ')
        .map(|t| ABBREV.get(t).copied().unwrap_or(t))
        .collect();
    Some(expanded.join(" "))
}

pub fn normalize(addr: &Address) -> Address {
    Address {
        house_number: normalize_field(&addr.house_number),
        street: normalize_field(&addr.street),
        unit: normalize_field(&addr.unit),
        city: normalize_field(&addr.city),
        state: addr.state.clone(),
        zip: addr.zip.clone(),
    }
}

pub fn band_for(score_value: f64) -> Band {
    if score_value >= 0.85 {
        Band::High
    } else if score_value >= 0.50 {
        Band::Medium
    } else {
        Band::Low
    }
}

fn fields_match(a: &Option<String>, b: &Option<String>) -> bool {
    matches!((a, b), (Some(x), Some(y)) if x == y)
}

pub fn score(query: &Address, candidate: &Address) -> (i32, FieldMatches) {
    let hn = fields_match(&query.house_number, &candidate.house_number);
    let st = fields_match(&query.street, &candidate.street);
    let zp = fields_match(&query.zip, &candidate.zip);
    let ct = fields_match(&query.city, &candidate.city);
    let sa = fields_match(&query.state, &candidate.state);
    let un = fields_match(&query.unit, &candidate.unit);

    let mut points = 0i32;
    if hn { points += 25; }
    if st { points += 30; }
    if zp { points += 15; }
    if ct { points += 15; }
    if sa { points += 10; }
    if un { points += 5; }

    (
        points,
        FieldMatches {
            house_number: hn,
            street: st,
            unit: un,
            city: ct,
            state: sa,
            zip: zp,
        },
    )
}

pub fn match_query(query_raw: &str, candidates_raw: &[String]) -> MatchResponse {
    let query_addr = normalize(&parse(query_raw));
    let mut all_scores: Vec<CandidateScore> = Vec::with_capacity(candidates_raw.len());
    let mut best_idx: usize = 0;
    let mut best_points: i32 = -1;

    for (i, cand_raw) in candidates_raw.iter().enumerate() {
        let cand_addr = normalize(&parse(cand_raw));
        let (points, field_matches) = score(&query_addr, &cand_addr);
        let score_value = points as f64 / 100.0;
        all_scores.push(CandidateScore {
            candidate: cand_raw.clone(),
            score: score_value,
            band: band_for(score_value),
            field_matches,
        });
        if points > best_points {
            best_points = points;
            best_idx = i;
        }
    }

    let best = &all_scores[best_idx];
    MatchResponse {
        best_match: best.candidate.clone(),
        best_score: best.score,
        best_band: best.band.clone(),
        all_scores,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn normalized(raw: &str) -> Address {
        normalize(&parse(raw))
    }

    #[test]
    fn parse_full_address_with_unit() {
        let a = parse("123 Main St, Apt 4, New York, NY 10001");
        assert_eq!(a.house_number.as_deref(), Some("123"));
        assert_eq!(a.street.as_deref(), Some("Main St"));
        assert_eq!(a.unit.as_deref(), Some("4"));
        assert_eq!(a.city.as_deref(), Some("New York"));
        assert_eq!(a.state.as_deref(), Some("NY"));
        assert_eq!(a.zip.as_deref(), Some("10001"));
    }

    #[test]
    fn parse_two_letter_state_code() {
        let a = parse("456 Broadway, NYC, NY 11201");
        assert_eq!(a.state.as_deref(), Some("NY"));
        assert_eq!(a.zip.as_deref(), Some("11201"));
    }

    #[test]
    fn parse_full_state_name() {
        let a = parse("789 Pine Rd, Newark, New Jersey 07102");
        assert_eq!(a.state.as_deref(), Some("NJ"));
        assert_eq!(a.city.as_deref(), Some("Newark"));
    }

    #[test]
    fn parse_zip_plus_four() {
        let a = parse("1 Main St, Brooklyn, NY 11201-1234");
        assert_eq!(a.zip.as_deref(), Some("11201"));
    }

    #[test]
    fn parse_no_unit() {
        let a = parse("123 Main St, Brooklyn, NY 11201");
        assert!(a.unit.is_none());
    }

    #[test]
    fn parse_no_comma_means_no_city() {
        let a = parse("123 Main St");
        assert_eq!(a.house_number.as_deref(), Some("123"));
        assert_eq!(a.street.as_deref(), Some("Main St"));
        assert!(a.city.is_none());
    }

    #[test]
    fn parse_unparseable_input() {
        let a = parse("totally bogus xyz");
        assert!(a.house_number.is_none());
        assert!(a.zip.is_none());
    }

    #[test]
    fn parse_period_in_unit_prefix() {
        let a = parse("123 Main St, Apt. 4B, Brooklyn, NY 11201");
        assert_eq!(a.unit.as_deref(), Some("4B"));
    }

    #[test]
    fn parse_hash_unit() {
        let a = parse("123 Main St #5, Brooklyn, NY 11201");
        assert_eq!(a.unit.as_deref(), Some("5"));
    }

    #[test]
    fn parse_state_in_street_name_does_not_steal() {
        let a = parse("123 New York Ave, Brooklyn, NY 11201");
        assert_eq!(a.state.as_deref(), Some("NY"));
        assert_eq!(a.street.as_deref(), Some("New York Ave"));
    }

    #[test]
    fn parse_house_number_with_letter_suffix() {
        let a = parse("123a Main St, Brooklyn, NY 11201");
        assert_eq!(a.house_number.as_deref(), Some("123a"));
    }

    #[test]
    fn normalize_lowercase_and_abbrev() {
        let a = Address { street: Some("Main St".into()), ..Default::default() };
        assert_eq!(normalize(&a).street.as_deref(), Some("main street"));
    }

    #[test]
    fn normalize_directional_expansion() {
        let a = Address { street: Some("N Main Ave".into()), ..Default::default() };
        assert_eq!(normalize(&a).street.as_deref(), Some("north main avenue"));
    }

    #[test]
    fn normalize_state_preserved() {
        let a = Address { state: Some("NY".into()), ..Default::default() };
        assert_eq!(normalize(&a).state.as_deref(), Some("NY"));
    }

    #[test]
    fn normalize_punctuation_stripped() {
        let a = Address { city: Some("New York,".into()), ..Default::default() };
        assert_eq!(normalize(&a).city.as_deref(), Some("new york"));
    }

    #[test]
    fn normalize_whitespace_collapsed() {
        let a = Address { street: Some("Main    St".into()), ..Default::default() };
        assert_eq!(normalize(&a).street.as_deref(), Some("main street"));
    }

    #[test]
    fn normalize_none_stays_none() {
        let a = Address::default();
        let n = normalize(&a);
        assert!(n.street.is_none());
        assert!(n.city.is_none());
    }

    #[test]
    fn score_exact_match() {
        let q = normalized("123 Main St, Brooklyn, NY 11201");
        let c = normalized("123 Main St, Brooklyn, NY 11201");
        let (points, matches) = score(&q, &c);
        assert_eq!(points, 95);
        assert!(matches.house_number);
        assert!(matches.street);
        assert!(matches.city);
        assert!(matches.state);
        assert!(matches.zip);
        assert!(!matches.unit);
    }

    #[test]
    fn score_abbreviation_difference_still_matches() {
        let q = normalized("123 Main St, Brooklyn, NY 11201");
        let c = normalized("123 Main Street, Brooklyn, NY 11201");
        let (points, _) = score(&q, &c);
        assert_eq!(points, 95);
    }

    #[test]
    fn score_full_state_name_matches_code() {
        let q = normalized("123 Main St, Brooklyn, NY 11201");
        let c = normalized("123 Main St, Brooklyn, New York 11201");
        let (points, _) = score(&q, &c);
        assert_eq!(points, 95);
    }

    #[test]
    fn score_wrong_house_number() {
        let q = normalized("123 Main St, Brooklyn, NY 11201");
        let c = normalized("456 Main St, Brooklyn, NY 11201");
        let (points, matches) = score(&q, &c);
        assert_eq!(points, 70);
        assert!(!matches.house_number);
    }

    #[test]
    fn score_completely_unrelated() {
        let q = normalized("123 Main St, Brooklyn, NY 11201");
        let c = normalized("999 Other Ave, Newark, NJ 07102");
        let (points, _) = score(&q, &c);
        assert_eq!(points, 0);
    }

    #[test]
    fn score_missing_unit_on_one_side_scores_zero() {
        let q = normalized("123 Main St Apt 4, Brooklyn, NY 11201");
        let c = normalized("123 Main St, Brooklyn, NY 11201");
        let (_, matches) = score(&q, &c);
        assert!(!matches.unit);
    }

    #[test]
    fn band_thresholds() {
        assert_eq!(band_for(0.85), Band::High);
        assert_eq!(band_for(0.95), Band::High);
        assert_eq!(band_for(0.50), Band::Medium);
        assert_eq!(band_for(0.84), Band::Medium);
        assert_eq!(band_for(0.49), Band::Low);
        assert_eq!(band_for(0.0), Band::Low);
    }

    #[test]
    fn match_picks_highest_score() {
        let r = match_query(
            "123 Main St, Brooklyn, NY 11201",
            &[
                "999 Other Ave, Newark, NJ 07102".to_string(),
                "123 Main Street, Brooklyn, NY 11201".to_string(),
            ],
        );
        assert_eq!(r.best_match, "123 Main Street, Brooklyn, NY 11201");
        assert_eq!(r.best_band, Band::High);
    }

    #[test]
    fn match_tie_breaks_to_first() {
        let r = match_query(
            "123 Main St, Brooklyn, NY 11201",
            &[
                "123 Main St, Brooklyn, NY 11201".to_string(),
                "123 Main Street, Brooklyn, NY 11201".to_string(),
            ],
        );
        assert_eq!(r.best_match, "123 Main St, Brooklyn, NY 11201");
    }

    #[test]
    fn match_unparseable_query_returns_first_candidate() {
        let r = match_query(
            "totally bogus xyz",
            &[
                "123 Main St, Brooklyn, NY 11201".to_string(),
                "456 Other Ave, NY 10001".to_string(),
            ],
        );
        assert_eq!(r.best_score, 0.0);
        assert_eq!(r.best_band, Band::Low);
        assert_eq!(r.best_match, "123 Main St, Brooklyn, NY 11201");
    }
}
