//! The gateway as its users see it: the real program and a real Redis, with a stand-in for core.
//!
//! Needs `KAIRO_TEST_REDIS_URL`, so run it with `cargo test --test component -- --ignored`.
#![allow(clippy::unwrap_used)]

use std::{
    env,
    net::TcpListener as PortFinder,
    process::{Child, Command},
    sync::{Arc, Mutex},
    time::Duration,
};

use axum::{
    Json, Router,
    extract::State,
    http::{HeaderMap, StatusCode},
    response::{IntoResponse, Response},
    routing::{get, post},
};
use futures_util::{SinkExt, StreamExt};
use redis::AsyncCommands;
use serde_json::{Value, json};
use tokio::{
    net::{TcpListener, TcpStream},
    time::{sleep, timeout},
};
use tokio_tungstenite::{
    MaybeTlsStream, WebSocketStream, connect_async,
    tungstenite::{Error, Message},
};

const SECRET: &str = "a-secret-that-is-long-enough-to-use";
const PATIENCE: Duration = Duration::from_secs(10);

type Socket = WebSocketStream<MaybeTlsStream<TcpStream>>;

/// Answers the way core would. Tests change what it says, and look at what it was sent.
#[derive(Default)]
struct Core {
    room_id: i64,
    has_failed: bool,
    has_ended_session: bool,
    messages: Vec<Value>,
}

type SharedCore = Arc<Mutex<Core>>;

/// A free port stays free only until someone takes it, so gateways start one after another.
static ONE_AT_A_TIME: tokio::sync::Mutex<()> = tokio::sync::Mutex::const_new(());

fn check(core: &Core, headers: &HeaderMap) -> Result<(), StatusCode> {
    match headers.get("X-Internal-Secret") {
        Some(secret) if secret == SECRET => {}
        _ => return Err(StatusCode::FORBIDDEN),
    }
    if core.has_failed {
        return Err(StatusCode::INTERNAL_SERVER_ERROR);
    }
    if core.has_ended_session {
        return Err(StatusCode::UNAUTHORIZED);
    }
    Ok(())
}

async fn authorize(
    State(core): State<SharedCore>,
    headers: HeaderMap,
    Json(body): Json<Value>,
) -> Result<Json<Value>, StatusCode> {
    let core = core.lock().unwrap();
    check(&core, &headers)?;
    if body["token"] != "valid" {
        return Err(StatusCode::UNAUTHORIZED);
    }
    let user = json!({ "id": 7, "username": "mia", "is_guest": false, "pfp_urls": null });
    Ok(Json(
        json!({ "session_id": "session", "user": user, "room_ids": [core.room_id] }),
    ))
}

async fn recheck(
    State(core): State<SharedCore>,
    headers: HeaderMap,
) -> Result<Json<Value>, StatusCode> {
    let core = core.lock().unwrap();
    check(&core, &headers)?;
    Ok(Json(json!({ "room_ids": [core.room_id] })))
}

async fn take_message(
    State(core): State<SharedCore>,
    headers: HeaderMap,
    Json(body): Json<Value>,
) -> Response {
    let mut core = core.lock().unwrap();
    if let Err(status) = check(&core, &headers) {
        return status.into_response();
    }
    if body["message"]["content"] == "" {
        let detail = json!({ "detail": "A message needs a text" });
        return (StatusCode::UNPROCESSABLE_ENTITY, Json(detail)).into_response();
    }
    core.messages.push(body);
    Json(json!({ "earlier_event": null })).into_response()
}

async fn is_ready(State(core): State<SharedCore>) -> StatusCode {
    if core.lock().unwrap().has_failed {
        StatusCode::SERVICE_UNAVAILABLE
    } else {
        StatusCode::OK
    }
}

struct Gateway {
    process: Child,
    address: String,
    core: SharedCore,
    redis: redis::aio::MultiplexedConnection,
    _turn: tokio::sync::MutexGuard<'static, ()>,
}

impl Drop for Gateway {
    fn drop(&mut self) {
        let _ = self.process.kill();
        let _ = self.process.wait();
    }
}

impl Gateway {
    async fn start(room_id: i64) -> Self {
        let turn = ONE_AT_A_TIME.lock().await;
        let redis_url = env::var("KAIRO_TEST_REDIS_URL").expect("KAIRO_TEST_REDIS_URL is not set");
        let core = SharedCore::new(Mutex::new(Core {
            room_id,
            ..Core::default()
        }));
        let routes = Router::new()
            .route("/internal/authorize", post(authorize))
            .route("/internal/recheck", post(recheck))
            .route("/internal/messages", post(take_message))
            .route("/health/ready", get(is_ready))
            .with_state(core.clone());
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let core_address = listener.local_addr().unwrap();
        tokio::spawn(async move { axum::serve(listener, routes).await });

        let port = PortFinder::bind("127.0.0.1:0")
            .and_then(|finder| finder.local_addr())
            .unwrap()
            .port();
        let process = Command::new(env!("CARGO_BIN_EXE_kairo-gateway"))
            .env("PORT", port.to_string())
            .env("CORE_URL", format!("http://{core_address}"))
            .env("REDIS_URL", &redis_url)
            .env("INTERNAL_SECRET", SECRET)
            .env("ACCESS_RECHECK_SECONDS", "0.2")
            .env("LOG_LEVEL", "warn")
            .spawn()
            .unwrap();
        let mut gateway = Self {
            process,
            address: format!("127.0.0.1:{port}"),
            core,
            redis: redis::Client::open(redis_url)
                .unwrap()
                .get_multiplexed_async_connection()
                .await
                .unwrap(),
            _turn: turn,
        };
        timeout(PATIENCE, async {
            while gateway.health().await != Some(200) {
                let exit = gateway.process.try_wait().unwrap();
                assert!(exit.is_none(), "the gateway stopped: {exit:?}");
                sleep(Duration::from_millis(50)).await;
            }
        })
        .await
        .expect("the gateway did not start");
        gateway
    }

    async fn health(&self) -> Option<u16> {
        let answer = reqwest::get(format!("http://{}/health/ready", self.address)).await;
        answer.ok().map(|answer| answer.status().as_u16())
    }

    async fn connect(&self, token: &str) -> Result<Socket, u16> {
        match connect_async(format!("ws://{}/ws?token={token}", self.address)).await {
            Ok((socket, _)) => Ok(socket),
            Err(Error::Http(answer)) => Err(answer.status().as_u16()),
            Err(error) => panic!("{error}"),
        }
    }
}

/// The next event of this kind. Others, such as who comes online, are skipped.
async fn hear(socket: &mut Socket, kind: &str) -> Value {
    let search = async {
        loop {
            if let Message::Text(text) = socket.next().await.unwrap().unwrap() {
                let event: Value = serde_json::from_str(&text).unwrap();
                if event["event"] == kind {
                    return event;
                }
            }
        }
    };
    timeout(PATIENCE, search)
        .await
        .expect("the event never came")
}

async fn say(socket: &mut Socket, body: Value) {
    socket.send(Message::text(body.to_string())).await.unwrap();
}

#[tokio::test]
#[ignore = "needs KAIRO_TEST_REDIS_URL"]
async fn events_of_visible_rooms_are_delivered() {
    let mut gateway = Gateway::start(101).await;
    let mut socket = gateway.connect("valid").await.unwrap();
    for (room_id, content) in [(999, "hidden"), (101, "visible")] {
        let event = json!({ "event": "new_message", "content": content });
        let channel = format!("room:{room_id}:events");
        let _: () = gateway
            .redis
            .publish(channel, event.to_string())
            .await
            .unwrap();
    }
    assert_eq!(hear(&mut socket, "new_message").await["content"], "visible");
}

#[tokio::test]
#[ignore = "needs KAIRO_TEST_REDIS_URL"]
async fn messages_are_passed_to_core_and_refusals_back() {
    let gateway = Gateway::start(102).await;
    let mut socket = gateway.connect("valid").await.unwrap();
    for content in ["hello", ""] {
        let body = json!({
            "event": "send_message", "room_id": 102, "content": content, "nonce": content,
        });
        say(&mut socket, body).await;
    }
    let refusal = hear(&mut socket, "error").await;
    assert_eq!(refusal["detail"], "A message needs a text", "{refusal}");
    assert_eq!(
        (&refusal["nonce"], &refusal["retry"]),
        (&json!(""), &json!(false))
    );

    let core = gateway.core.lock().unwrap();
    let [message] = core.messages.as_slice() else {
        panic!("core got {:?}", core.messages);
    };
    assert_eq!(message["session_id"], "session");
    assert_eq!(message["user_id"], 7);
    assert_eq!(message["message"]["content"], "hello");
}

#[tokio::test]
#[ignore = "needs KAIRO_TEST_REDIS_URL"]
async fn people_stay_connected_while_core_is_down_but_nobody_new_comes_in() {
    let gateway = Gateway::start(103).await;
    let mut socket = gateway.connect("valid").await.unwrap();
    gateway.core.lock().unwrap().has_failed = true;
    assert_eq!(gateway.health().await, Some(503));
    assert_eq!(gateway.connect("valid").await.unwrap_err(), 503);

    sleep(Duration::from_millis(500)).await; // long enough for a few rechecks
    let body = json!({ "event": "send_message", "room_id": 103, "content": "hi", "nonce": "n" });
    say(&mut socket, body).await;
    assert_eq!(hear(&mut socket, "error").await["retry"], true);
}

#[tokio::test]
#[ignore = "needs KAIRO_TEST_REDIS_URL"]
async fn a_wrong_token_is_refused_and_an_ended_session_disconnected() {
    let gateway = Gateway::start(104).await;
    assert_eq!(gateway.connect("wrong").await.unwrap_err(), 403);

    let mut socket = gateway.connect("valid").await.unwrap();
    gateway.core.lock().unwrap().has_ended_session = true;
    let end = timeout(PATIENCE, async {
        loop {
            if let Message::Close(Some(frame)) = socket.next().await.unwrap().unwrap() {
                return u16::from(frame.code);
            }
        }
    });
    assert_eq!(end.await.expect("the connection stayed open"), 1008);
}
