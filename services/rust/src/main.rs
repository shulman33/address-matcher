use std::net::SocketAddr;

use axum::{
    extract::Json,
    http::StatusCode,
    routing::{get, post},
    Router,
};
use serde_json::json;
use tokio::net::TcpListener;

use address_matcher::matcher::{match_query, MatchRequest, MatchResponse};

async fn health() -> Json<serde_json::Value> {
    Json(json!({"status": "ok"}))
}

async fn match_endpoint(
    Json(req): Json<MatchRequest>,
) -> Result<Json<MatchResponse>, (StatusCode, Json<serde_json::Value>)> {
    if req.candidates.is_empty() {
        return Err((
            StatusCode::BAD_REQUEST,
            Json(json!({"detail": "candidates must be non-empty"})),
        ));
    }
    Ok(Json(match_query(&req.query, &req.candidates)))
}

#[tokio::main]
async fn main() {
    let port: u16 = std::env::var("PORT")
        .ok()
        .and_then(|s| s.parse().ok())
        .unwrap_or(8002);

    let app = Router::new()
        .route("/health", get(health))
        .route("/match", post(match_endpoint));

    let addr = SocketAddr::from(([0, 0, 0, 0], port));
    let listener = TcpListener::bind(addr).await.expect("bind failed");
    eprintln!("rust address-matcher listening on {addr}");
    axum::serve(listener, app).await.expect("server crashed");
}
