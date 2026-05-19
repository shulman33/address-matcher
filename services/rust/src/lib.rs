pub fn greet() -> &'static str {
    "hello from rust"
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn greet_returns_hello() {
        assert!(greet().contains("hello"));
    }
}
