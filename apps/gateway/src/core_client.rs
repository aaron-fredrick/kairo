//! Core's internal API. Core decides who may see what; the gateway only asks.

use std::{
    collections::HashSet,
    time::{Duration, Instant},
};

use axum::http::StatusCode;
use reqwest::{Client, Response};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use tracing::{Instrument, field, info_span};

use crate::telemetry;

const TIMEOUT: Duration = Duration::from_secs(10);

/// A person, as everyone sees them.
#[derive(Debug, Deserialize, Serialize)]
pub struct User {
    pub id: i64,
    pub username: String,
    pub is_guest: bool,
    pub pfp_urls: Option<Value>,
}

/// The person behind a connection, and the rooms they may see at first.
#[derive(Debug, Deserialize)]
pub struct Member {
    pub session_id: String,
    pub user: User,
    pub room_ids: HashSet<i64>,
}

#[derive(Debug, thiserror::Error)]
pub enum CoreError {
    #[error("the session has ended")]
    SessionEnded,
    /// Core understood and said no. Asking again will not help.
    #[error("{0}")]
    Refused(String),
    /// Core could not be asked, or failed. Asking again may help.
    #[error("core is unavailable: {0}")]
    Unavailable(String),
}

#[derive(Clone)]
pub struct CoreClient {
    http: Client,
    base_url: String,
    secret: String,
}

#[derive(Serialize)]
struct SessionReference<'a> {
    session_id: &'a str,
    user_id: i64,
}

#[derive(Serialize)]
struct SendRequest<'a> {
    #[serde(flatten)]
    session: SessionReference<'a>,
    room_id: i64,
    message: &'a Map<String, Value>,
}

#[derive(Deserialize)]
struct VisibleRooms {
    room_ids: HashSet<i64>,
}

#[derive(Deserialize)]
struct SendResponse {
    earlier_event: Option<Value>,
}

#[derive(Deserialize)]
struct ErrorResponse {
    detail: String,
}

impl CoreClient {
    pub fn new(base_url: String, secret: String) -> reqwest::Result<Self> {
        let http = Client::builder().timeout(TIMEOUT).build()?;
        Ok(Self {
            http,
            base_url,
            secret,
        })
    }

    pub async fn authorize(&self, token: &str) -> Result<Member, CoreError> {
        let body = serde_json::json!({ "token": token });
        let response = self.post("authorize", &body).await?;
        response.json().await.map_err(unavailable)
    }

    /// Check that the member's session goes on; return the rooms they may see now.
    pub async fn recheck(&self, member: &Member) -> Result<HashSet<i64>, CoreError> {
        let session = SessionReference::of(member);
        let response = self.post("recheck", &session).await?;
        let body: VisibleRooms = response.json().await.map_err(unavailable)?;
        Ok(body.room_ids)
    }

    /// Send a message on the member's behalf.
    ///
    /// Core announces a new message to the whole room. If this one had been sent
    /// before, its event is returned instead, for the sender alone.
    pub async fn send_message(
        &self,
        member: &Member,
        room_id: i64,
        message: &Map<String, Value>,
    ) -> Result<Option<Value>, CoreError> {
        let session = SessionReference::of(member);
        let request = SendRequest {
            session,
            room_id,
            message,
        };
        let response = self.post("messages", &request).await?;
        let body: SendResponse = response.json().await.map_err(unavailable)?;
        Ok(body.earlier_event)
    }

    pub async fn is_ready(&self) -> bool {
        let url = format!("{}/health/ready", self.base_url);
        matches!(self.http.get(url).send().await, Ok(response) if response.status().is_success())
    }

    async fn post(&self, action: &str, body: &impl Serialize) -> Result<Response, CoreError> {
        let span = info_span!(
            "POST",
            otel.name = format!("POST /internal/{action}"),
            otel.kind = "client",
            otel.status_code = field::Empty,
            http.request.method = "POST",
            http.response.status_code = field::Empty,
        );
        let mut request = self
            .http
            .post(format!("{}/internal/{action}", self.base_url))
            .header("X-Internal-Secret", &self.secret);
        for (name, value) in telemetry::trace_headers(&span) {
            request = request.header(name, value);
        }
        let started = Instant::now();
        let result = request.json(body).send().instrument(span.clone()).await;
        let status = result.as_ref().ok().map(|answer| answer.status().as_u16());
        telemetry::record_core_request(action, status, started.elapsed());
        if let Some(status) = status {
            span.record("http.response.status_code", status);
        }
        if status.is_none_or(|status| status >= 400) {
            span.record("otel.status_code", "ERROR");
        }
        let response = result.map_err(unavailable)?;

        match response.status() {
            status if status.is_success() => Ok(response),
            StatusCode::UNAUTHORIZED => Err(CoreError::SessionEnded),
            // The internal API answers 403 only when the gateway's own secret is wrong.
            StatusCode::FORBIDDEN => Err(CoreError::Unavailable(
                "INTERNAL_SECRET does not match core's".to_owned(),
            )),
            status if status.is_client_error() => {
                let detail = response
                    .json::<ErrorResponse>()
                    .await
                    .map(|body| body.detail);
                Err(CoreError::Refused(
                    detail.unwrap_or_else(|_| "Request refused".to_owned()),
                ))
            }
            status => Err(CoreError::Unavailable(format!("status {status}"))),
        }
    }
}

fn unavailable(error: reqwest::Error) -> CoreError {
    CoreError::Unavailable(error.without_url().to_string())
}

impl<'a> SessionReference<'a> {
    fn of(member: &'a Member) -> Self {
        Self {
            session_id: &member.session_id,
            user_id: member.user.id,
        }
    }
}
