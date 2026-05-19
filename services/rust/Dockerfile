FROM rust:1.82-slim-bookworm AS builder

WORKDIR /build
COPY Cargo.toml Cargo.lock ./
COPY services/rust services/rust
RUN cargo build --release --bin server

FROM debian:bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY --from=builder /build/target/release/server /app/server

ENV PORT=8002
EXPOSE 8002
CMD ["/app/server"]
