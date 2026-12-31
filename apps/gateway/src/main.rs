//! Kairo gateway: holds live connections, delivers events and tracks who is online.
//!
//! It saves nothing and decides nothing: core does both.

mod config;
mod connection;
mod core_client;
mod events;
mod presence;
mod telemetry;

use std::time::Duration;

use anyhow::{Context, Result};
use axum::{
    Json, Router,
    extract::{Query, State, WebSocketUpgrade},
    http::{HeaderMap, StatusCode},
    response::{IntoResponse, Response},
    routing::get,
};
use redis::aio::ConnectionManager;
use serde::Deserialize;
use serde_json::json;
use tokio::{net::TcpListener, time::timeout};
use tokio_util::{sync::CancellationToken, task::TaskTracker};
use tracing::{Instrument, info, info_span, warn};

use crate::{
    config::Config,
    connection::LiveConnection,
    core_client::{CoreClient, CoreError},
    events::EventHub,
    presence::Presence,
    telemetry::Telemetry,
};

/// Messages are at most 4000 characters; files go to core over HTTP.
const MAX_MESSAGE_BYTES: usize = 64 * 1024;
const HEALTH_TIMEOUT: Duration = Duration::from_secs(3);
const GOODBYE_TIMEOUT: Duration = Duration::from_secs(10);

/// What every connection shares.
#[derive(Clone)]
struct Gateway {
    core: CoreClient,
    events: EventHub,
    presence: Presence,
    redis: ConnectionManager,
    recheck_interval: Duration,
    connections: TaskTracker,
    stopping: CancellationToken,
}

#[tokio::main]
async fn main() -> Result<()> {
    let config = Config::load()?;
    let telemetry = Telemetry::start(&config)?;

    let redis_client = redis::Client::open(config.redis_url.as_str())
        .map_err(|_| anyhow::anyhow!("REDIS_URL has an invalid value"))?;
    let redis = redis_client
        .get_connection_manager()
        .await
        .context("cannot connect to Redis")?;
    let gateway = Gateway {
        core: CoreClient::new(config.core_url, config.internal_secret)?,
        events: EventHub::start(redis_client),
        presence: Presence::new(redis.clone()),
        redis,
        recheck_interval: config.recheck_interval,
        connections: TaskTracker::new(),
        stopping: CancellationToken::new(),
    };

    let listener = TcpListener::bind(config.address)
        .await
        .with_context(|| format!("cannot listen on {}", config.address))?;
    info!(address = %config.address, "gateway started");
    axum::serve(listener, routes(gateway.clone()))
        .with_graceful_shutdown(stop_requested(gateway.stopping.clone()))
        .await?;

    gateway.connections.close();
    if timeout(GOODBYE_TIMEOUT, gateway.connections.wait())
        .await
        .is_err()
    {
        warn!(
            remaining = gateway.connections.len(),
            "stopped before every connection ended"
        );
    }
    info!("gateway stopped");
    tokio::task::spawn_blocking(move || telemetry.stop()).await?;
    Ok(())
}

fn routes(gateway: Gateway) -> Router {
    Router::new()
        .route("/ws", get(connect))
        .route("/health/live", get(is_alive))
        .route("/health/ready", get(is_ready))
        .with_state(gateway)
}

/// Resolve when the process is asked to stop, and tell every connection.
async fn stop_requested(stopping: CancellationToken) {
    #[cfg(unix)]
    {
        use tokio::signal::unix::{SignalKind, signal};
        match signal(SignalKind::terminate()) {
            Ok(mut terminate) => {
                tokio::select! {
                    _ = tokio::signal::ctrl_c() => {}
                    _ = terminate.recv() => {}
                }
            }
            Err(_) => drop(tokio::signal::ctrl_c().await),
        }
    }
    #[cfg(windows)]
    {
        use tokio::signal::windows;
        match windows::ctrl_break() {
            Ok(mut ctrl_break) => {
                tokio::select! {
                    _ = tokio::signal::ctrl_c() => {}
                    _ = ctrl_break.recv() => {}
                }
            }
            Err(_) => drop(tokio::signal::ctrl_c().await),
        }
    }
    info!("stopping");
    stopping.cancel();
}

#[derive(Deserialize)]
struct ConnectQuery {
    #[serde(default)]
    token: String,
}

async fn connect(
    State(gateway): State<Gateway>,
    Query(query): Query<ConnectQuery>,
    headers: HeaderMap,
    upgrade: WebSocketUpgrade,
) -> Response {
    // Ends when the client is let in: a connection stays open for hours.
    let span = info_span!("GET /ws", otel.kind = "server");
    telemetry::continue_trace(&span, &headers);
    accept(gateway, query.token, upgrade).instrument(span).await
}

async fn accept(gateway: Gateway, token: String, upgrade: WebSocketUpgrade) -> Response {
    let member = match gateway.core.authorize(&token).await {
        Ok(member) => member,
        Err(CoreError::SessionEnded | CoreError::Refused(_)) => {
            return StatusCode::FORBIDDEN.into_response();
        }
        Err(CoreError::Unavailable(reason)) => {
            warn!(reason, "could not authorize a connection");
            return StatusCode::SERVICE_UNAVAILABLE.into_response();
        }
    };

    // Subscribed before the client is let in: what it fetches after connecting
    // and what it receives live then leave no gap in between.
    let connections = gateway.connections.clone();
    let connection = match LiveConnection::open(gateway, member).await {
        Ok(connection) => connection,
        Err(error) => {
            warn!(%error, "could not open a connection");
            return StatusCode::SERVICE_UNAVAILABLE.into_response();
        }
    };

    upgrade
        .max_message_size(MAX_MESSAGE_BYTES)
        .on_upgrade(move |socket| connections.track_future(connection.run(socket)))
}

/// Whether the process runs. Says nothing about the services it depends on.
async fn is_alive() -> Json<serde_json::Value> {
    Json(json!({ "status": "ok" }))
}

/// Whether new connections can be served; load balancers should use this one.
async fn is_ready(State(gateway): State<Gateway>) -> Response {
    let mut redis = gateway.redis.clone();
    let (redis, core) = tokio::join!(
        timeout(HEALTH_TIMEOUT, async move {
            redis::cmd("PING")
                .query_async::<String>(&mut redis)
                .await
                .is_ok()
        }),
        timeout(HEALTH_TIMEOUT, gateway.core.is_ready()),
    );
    let (redis, core) = (redis.unwrap_or(false), core.unwrap_or(false));
    let is_ready = redis && core && !gateway.stopping.is_cancelled();
    let label = |passed| if passed { "ok" } else { "failed" };
    let body = json!({
        "status": if is_ready { "ok" } else { "unavailable" },
        "checks": { "redis": label(redis), "core": label(core) },
    });
    let status = if is_ready {
        StatusCode::OK
    } else {
        StatusCode::SERVICE_UNAVAILABLE
    };
    (status, Json(body)).into_response()
}
