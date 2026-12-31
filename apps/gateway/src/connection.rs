//! One live connection, carrying every room its user may see.

use std::{
    collections::HashSet,
    pin::Pin,
    sync::{Mutex, MutexGuard, PoisonError},
    time::{Duration, Instant},
};

use anyhow::Result;
use axum::{
    body::Bytes,
    extract::ws::{CloseFrame, Message, Utf8Bytes, WebSocket, close_code},
};
use futures_util::{
    SinkExt, Stream, StreamExt,
    future::{join_all, try_join_all},
    stream::{self, SplitSink, SplitStream},
};
use redis::AsyncCommands;
use serde::Deserialize;
use serde_json::{Map, Value, json};
use tokio::{
    sync::{Notify, broadcast::error::RecvError, mpsc},
    time::{interval, sleep, timeout},
};
use tokio_stream::{
    StreamMap,
    wrappers::{BroadcastStream, errors::BroadcastStreamRecvError},
};
use tracing::{Instrument, debug, info_span, warn};
use uuid::Uuid;

use crate::{
    Gateway,
    core_client::{CoreError, Member},
    events::Events,
    telemetry::CountedConnection,
};

const USERS_CHANNEL: &str = "users:events";
const PING_INTERVAL: Duration = Duration::from_secs(20);
/// A connection that stays silent this long, even to pings, is gone.
const SILENCE_LIMIT: Duration = Duration::from_secs(50);
const WRITE_TIMEOUT: Duration = Duration::from_secs(10);
/// Shorter than what the whole gateway waits for when it stops.
const GOODBYE_TIMEOUT: Duration = Duration::from_secs(5);
/// Answers waiting to be written. Reading pauses when it is full.
const MAX_ANSWERS: usize = 16;
const TYPING_INTERVAL: Duration = Duration::from_secs(2);
/// How soon to ask again when something changed but core could not be reached.
const RECHECK_RETRY: Duration = Duration::from_secs(2);

/// Why a connection ended.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum End {
    /// The other side left or went silent; there is nobody to tell.
    Gone,
    AccessRevoked,
    TooSlow,
    /// Events may have been missed, or this gateway is stopping. The client should reconnect.
    Restart,
}

impl End {
    fn close_code(self) -> Option<u16> {
        match self {
            Self::Gone => None,
            Self::AccessRevoked => Some(close_code::POLICY),
            Self::TooSlow => Some(close_code::AGAIN),
            Self::Restart => Some(close_code::RESTART),
        }
    }
}

/// What the writing side is told by the others.
enum Command {
    Answer(Value),
    Follow(i64, Events),
    Unfollow(i64),
}

/// The part of an event about people that the gateway acts on.
#[derive(Deserialize)]
struct ServerChanged {
    event: String,
    /// Null if it concerns everyone.
    user_id: Option<i64>,
}

pub struct LiveConnection {
    session: Session,
    users: Events,
    rooms: RoomStreams,
}

/// What reading, writing and checking access share.
struct Session {
    gateway: Gateway,
    member: Member,
    id: String,
    room_ids: Mutex<HashSet<i64>>,
    server_changed: Notify,
}

impl LiveConnection {
    /// Subscribe to everything the member may see.
    pub async fn open(gateway: Gateway, member: Member) -> Result<Self> {
        let users = gateway.events.subscribe(USERS_CHANNEL.to_owned()).await?;
        let subscriptions = member.room_ids.iter().map(|&room_id| {
            let events = gateway.events.subscribe(room_channel(room_id));
            async move { anyhow::Ok((room_id, events.await?)) }
        });
        let mut rooms = RoomStreams::default();
        for (room_id, events) in try_join_all(subscriptions).await? {
            rooms.follow(room_id, events);
        }
        let session = Session {
            id: Uuid::new_v4().simple().to_string(),
            room_ids: Mutex::new(member.room_ids.clone()),
            server_changed: Notify::new(),
            gateway,
            member,
        };
        Ok(Self {
            session,
            users,
            rooms,
        })
    }

    /// Serve the connection until either side ends it.
    pub async fn run(self, socket: WebSocket) {
        let Self {
            session,
            users,
            rooms,
        } = self;
        let _counted = CountedConnection::start();
        session.renew_presence().await;
        session.announce(true).await;

        let (mut sink, mut stream) = socket.split();
        let (commands, inbox) = mpsc::channel(MAX_ANSWERS);
        let end = tokio::select! {
            end = session.receive(&mut stream, commands.clone()) => end,
            end = session.write(&mut sink, users, rooms, inbox) => end,
            end = session.keep_checking_access(commands) => end,
            () = session.gateway.stopping.cancelled() => End::Restart,
        };
        debug!(user_id = session.member.user.id, ?end, "connection ended");

        if let Some(code) = end.close_code() {
            let frame = CloseFrame {
                code,
                reason: Utf8Bytes::default(),
            };
            // The other side may be gone already, and then needs no goodbye.
            let _ = timeout(GOODBYE_TIMEOUT, async {
                sink.send(Message::Close(Some(frame))).await?;
                // Hanging up before the client answers would discard the goodbye on its way.
                while let Some(Ok(_)) = stream.next().await {}
                Ok::<_, axum::Error>(())
            })
            .await;
        }
        session.leave().await;
    }
}

impl Session {
    // -- From the client ----------------------------------------------------------------------

    async fn receive(
        &self,
        stream: &mut SplitStream<WebSocket>,
        commands: mpsc::Sender<Command>,
    ) -> End {
        let mut last_typing: Option<Instant> = None;
        loop {
            let text = match timeout(SILENCE_LIMIT, stream.next()).await {
                Ok(Some(Ok(Message::Text(text)))) => text,
                Ok(Some(Ok(Message::Ping(_) | Message::Pong(_)))) => continue,
                Ok(Some(Ok(Message::Binary(_)))) => Utf8Bytes::default(),
                Ok(Some(Ok(Message::Close(_)) | Err(_)) | None) | Err(_) => return End::Gone,
            };
            let answer = match self.handle(&text, &mut last_typing).await {
                Ok(answer) => answer,
                Err(end) => return end,
            };
            if let Some(answer) = answer
                && commands.send(Command::Answer(answer)).await.is_err()
            {
                return End::Gone;
            }
        }
    }

    /// Handle what the client sent; return the answer meant for this client alone.
    async fn handle(
        &self,
        text: &str,
        last_typing: &mut Option<Instant>,
    ) -> Result<Option<Value>, End> {
        let Ok(body) = serde_json::from_str::<Map<String, Value>>(text) else {
            return Ok(Some(error_event("Expected a JSON object", None, false)));
        };
        let room_id = body.get("room_id").and_then(Value::as_i64);
        match body.get("event").and_then(Value::as_str) {
            Some("ping") => Ok(Some(json!({ "event": "pong" }))),
            Some("typing") => {
                if last_typing.is_none_or(|last| last.elapsed() >= TYPING_INTERVAL)
                    && let Some(room_id) = room_id
                    && self.room_ids().contains(&room_id)
                {
                    *last_typing = Some(Instant::now());
                    self.announce_typing(room_id).await;
                }
                Ok(None)
            }
            // Each message is a trace of its own.
            Some("send_message") => {
                let span = info_span!("send_message", otel.kind = "server");
                self.send_message(room_id, &body).instrument(span).await
            }
            _ => {
                let nonce = body.get("nonce").cloned();
                Ok(Some(error_event("Unknown event", nonce, false)))
            }
        }
    }

    async fn send_message(
        &self,
        room_id: Option<i64>,
        body: &Map<String, Value>,
    ) -> Result<Option<Value>, End> {
        let nonce = body.get("nonce").cloned();
        let Some(room_id) = room_id else {
            let detail = "room_id must be a number";
            return Ok(Some(error_event(detail, nonce, false)));
        };
        match self
            .gateway
            .core
            .send_message(&self.member, room_id, body)
            .await
        {
            Ok(earlier_event) => Ok(earlier_event),
            Err(CoreError::SessionEnded) => Err(End::AccessRevoked),
            Err(CoreError::Refused(detail)) => Ok(Some(error_event(&detail, nonce, false))),
            Err(CoreError::Unavailable(reason)) => {
                warn!(reason, "could not pass on a message");
                let detail = "The server is temporarily unavailable";
                Ok(Some(error_event(detail, nonce, true)))
            }
        }
    }

    // -- To the client ------------------------------------------------------------------------

    async fn write(
        &self,
        sink: &mut SplitSink<WebSocket, Message>,
        mut users: Events,
        mut rooms: RoomStreams,
        mut commands: mpsc::Receiver<Command>,
    ) -> End {
        let mut ping = interval(PING_INTERVAL);
        loop {
            let message = tokio::select! {
                event = users.recv() => match event {
                    Ok(event) => match self.take_user_event(event) {
                        Some(event) => Message::Text(event),
                        None => continue,
                    },
                    Err(RecvError::Lagged(_)) => return End::TooSlow,
                    Err(RecvError::Closed) => return End::Restart,
                },
                event = rooms.next() => match event {
                    Ok(event) => Message::Text(event),
                    Err(end) => return end,
                },
                Some(command) = commands.recv() => match command {
                    Command::Answer(answer) => Message::Text(answer.to_string().into()),
                    Command::Follow(room_id, events) => {
                        rooms.follow(room_id, events);
                        continue;
                    }
                    Command::Unfollow(room_id) => {
                        rooms.unfollow(room_id);
                        continue;
                    }
                },
                _ = ping.tick() => Message::Ping(Bytes::new()),
            };
            match timeout(WRITE_TIMEOUT, sink.send(message)).await {
                Ok(Ok(())) => {}
                Ok(Err(_)) => return End::Gone,
                Err(_) => return End::TooSlow,
            }
        }
    }

    /// Return the event if it goes to the client as it is.
    fn take_user_event(&self, event: Utf8Bytes) -> Option<Utf8Bytes> {
        match serde_json::from_str::<ServerChanged>(&event) {
            Ok(change) if change.event == "server_changed" => {
                if change.user_id.is_none_or(|id| id == self.member.user.id) {
                    // Passed on after access is checked, so new rooms are connected by then.
                    self.server_changed.notify_one();
                }
                None
            }
            _ => Some(event),
        }
    }

    // -- Access and presence ------------------------------------------------------------------

    /// Check again regularly, and at once when something changed on the server.
    async fn keep_checking_access(&self, commands: mpsc::Sender<Command>) -> End {
        let mut has_changed = false;
        loop {
            let pause = if has_changed {
                RECHECK_RETRY
            } else {
                self.gateway.recheck_interval
            };
            tokio::select! {
                () = self.server_changed.notified() => has_changed = true,
                () = sleep(pause) => {}
            }
            match self.gateway.core.recheck(&self.member).await {
                Ok(room_ids) => {
                    if let Err(end) = self.follow_rooms(room_ids, &commands).await {
                        return end;
                    }
                    if has_changed {
                        let event = json!({ "event": "server_changed" });
                        if commands.send(Command::Answer(event)).await.is_err() {
                            return End::Gone;
                        }
                        has_changed = false;
                    }
                }
                Err(CoreError::SessionEnded | CoreError::Refused(_)) => return End::AccessRevoked,
                // Nobody can lose access while core is down, so people stay connected.
                Err(CoreError::Unavailable(reason)) => warn!(reason, "could not recheck access"),
            }
            self.renew_presence().await;
        }
    }

    async fn follow_rooms(
        &self,
        room_ids: HashSet<i64>,
        commands: &mpsc::Sender<Command>,
    ) -> Result<(), End> {
        let followed = self.room_ids().clone();
        for &room_id in followed.difference(&room_ids) {
            let unfollow = Command::Unfollow(room_id);
            commands.send(unfollow).await.map_err(|_| End::Gone)?;
        }
        let added = room_ids.difference(&followed).map(|&room_id| async move {
            let events = self.gateway.events.subscribe(room_channel(room_id)).await;
            (room_id, events)
        });
        for (room_id, events) in join_all(added).await {
            let events = events.map_err(|_| End::Restart)?;
            let follow = Command::Follow(room_id, events);
            commands.send(follow).await.map_err(|_| End::Gone)?;
        }
        *self.room_ids() = room_ids;
        Ok(())
    }

    fn room_ids(&self) -> MutexGuard<'_, HashSet<i64>> {
        self.room_ids.lock().unwrap_or_else(PoisonError::into_inner)
    }

    async fn renew_presence(&self) {
        let presence = &self.gateway.presence;
        if let Err(error) = presence.renew(self.member.user.id, &self.id).await {
            warn!(%error, "could not renew presence");
        }
    }

    async fn leave(&self) {
        let presence = &self.gateway.presence;
        match presence.leave(self.member.user.id, &self.id).await {
            Ok(true) => self.announce(false).await,
            Ok(false) => {}
            // The entry expires by itself.
            Err(error) => warn!(%error, "could not remove presence"),
        }
    }

    async fn announce(&self, is_online: bool) {
        let event = json!({
            "event": "presence_update",
            "user": self.member.user,
            "is_online": is_online,
        });
        self.publish(USERS_CHANNEL, event).await;
    }

    async fn announce_typing(&self, room_id: i64) {
        let event = json!({
            "event": "typing",
            "room_id": room_id,
            "user_id": self.member.user.id,
        });
        self.publish(&room_channel(room_id), event).await;
    }

    async fn publish(&self, channel: &str, event: Value) {
        let mut redis = self.gateway.redis.clone();
        let published: redis::RedisResult<()> = redis.publish(channel, event.to_string()).await;
        if let Err(error) = published {
            warn!(%error, "could not publish an event");
        }
    }
}

type RoomStream = Pin<Box<dyn Stream<Item = Result<Utf8Bytes, End>> + Send>>;

/// The events of all followed rooms as one stream.
#[derive(Default)]
struct RoomStreams(StreamMap<i64, RoomStream>);

impl RoomStreams {
    fn follow(&mut self, room_id: i64, events: Events) {
        let events = BroadcastStream::new(events).map(|event| {
            // Skipping events would leave a silent gap; after reconnecting the client catches up.
            event.map_err(|BroadcastStreamRecvError::Lagged(_)| End::TooSlow)
        });
        // Without this, a stream that closes would vanish from the map unnoticed.
        let end = stream::once(async { Err(End::Restart) });
        self.0.insert(room_id, Box::pin(events.chain(end)));
    }

    fn unfollow(&mut self, room_id: i64) {
        self.0.remove(&room_id);
    }

    async fn next(&mut self) -> Result<Utf8Bytes, End> {
        match self.0.next().await {
            Some((_, event)) => event,
            None => std::future::pending().await, // no rooms at the moment
        }
    }
}

fn room_channel(room_id: i64) -> String {
    format!("room:{room_id}:events")
}

fn error_event(detail: &str, nonce: Option<Value>, retry: bool) -> Value {
    json!({ "event": "error", "detail": detail, "nonce": nonce, "retry": retry })
}

#[cfg(test)]
mod tests {
    use super::*;
    use tokio::sync::broadcast;

    #[test]
    fn clients_are_told_why_a_connection_ended() {
        assert_eq!(End::Restart.close_code(), Some(1012));
        assert_eq!(End::TooSlow.close_code(), Some(1013));
        assert_eq!(End::AccessRevoked.close_code(), Some(1008));
    }

    #[tokio::test]
    async fn missed_events_end_the_connection_so_the_client_catches_up() {
        let (sender, events) = broadcast::channel(2);
        let mut rooms = RoomStreams::default();
        rooms.follow(1, events);
        for _ in 0..4 {
            let _ = sender.send(Utf8Bytes::from("{}"));
        }
        assert_eq!(rooms.next().await, Err(End::TooSlow));
    }

    #[tokio::test]
    async fn a_closed_room_stream_ends_the_connection() {
        let (sender, events) = broadcast::channel::<Utf8Bytes>(2);
        let mut rooms = RoomStreams::default();
        rooms.follow(1, events);
        drop(sender);
        assert_eq!(rooms.next().await, Err(End::Restart));
    }

    #[tokio::test]
    async fn an_unfollowed_room_is_silent() {
        let (sender, events) = broadcast::channel(2);
        let (other_sender, other_events) = broadcast::channel(2);
        let mut rooms = RoomStreams::default();
        rooms.follow(1, events);
        rooms.follow(2, other_events);
        rooms.unfollow(1);
        let _ = sender.send(Utf8Bytes::from("hidden"));
        let _ = other_sender.send(Utf8Bytes::from("visible"));
        assert_eq!(rooms.next().await, Ok(Utf8Bytes::from("visible")));
    }
}
