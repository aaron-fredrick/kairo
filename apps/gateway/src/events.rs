//! Events from Redis, fanned out to the connections on this copy of the gateway.

use std::{collections::HashMap, time::Duration};

use anyhow::{Result, anyhow};
use axum::extract::ws::Utf8Bytes;
use futures_util::StreamExt;
use redis::{Client, Msg};
use tokio::{
    sync::{broadcast, mpsc, oneshot},
    time::{MissedTickBehavior, interval, sleep, timeout},
};
use tracing::{info, warn};

/// Events a connection may fall behind before it is closed.
const BACKLOG: usize = 256;
const SUBSCRIBE_TIMEOUT: Duration = Duration::from_secs(5);
const RETRY_DELAY: Duration = Duration::from_secs(1);
const SWEEP_INTERVAL: Duration = Duration::from_secs(30);

pub type Events = broadcast::Receiver<Utf8Bytes>;

struct Subscribe {
    channel: String,
    reply: oneshot::Sender<Events>,
}

/// Holds one Redis subscription per channel, however many connections listen to it.
#[derive(Clone)]
pub struct EventHub {
    commands: mpsc::Sender<Subscribe>,
}

impl EventHub {
    pub fn start(client: Client) -> Self {
        let (commands, receiver) = mpsc::channel(1024);
        tokio::spawn(run(client, receiver));
        Self { commands }
    }

    /// Listen to a channel. Events published after this returns are received.
    ///
    /// The stream closes when Redis is lost: events may be missing from then on,
    /// so connections must end and let their clients catch up.
    pub async fn subscribe(&self, channel: String) -> Result<Events> {
        let (reply, answer) = oneshot::channel();
        let subscribe = async {
            self.commands
                .send(Subscribe { channel, reply })
                .await
                .ok()?;
            answer.await.ok()
        };
        match timeout(SUBSCRIBE_TIMEOUT, subscribe).await {
            Ok(Some(events)) => Ok(events),
            _ => Err(anyhow!("cannot subscribe to events")),
        }
    }
}

async fn run(client: Client, mut commands: mpsc::Receiver<Subscribe>) {
    loop {
        match serve(&client, &mut commands).await {
            Ok(()) => return,
            Err(error) => {
                warn!(%error, "lost the connection to Redis");
                sleep(RETRY_DELAY).await;
            }
        }
    }
}

/// Serve until Redis fails, which closes every stream, or the gateway stops.
async fn serve(
    client: &Client,
    commands: &mut mpsc::Receiver<Subscribe>,
) -> redis::RedisResult<()> {
    let (mut subscriptions, mut messages) = client.get_async_pubsub().await?.split();
    info!("listening for events");
    let mut channels: HashMap<String, broadcast::Sender<Utf8Bytes>> = HashMap::new();
    let mut sweep = interval(SWEEP_INTERVAL);
    sweep.set_missed_tick_behavior(MissedTickBehavior::Delay);

    loop {
        tokio::select! {
            command = commands.recv() => {
                let Some(Subscribe { channel, reply }) = command else { return Ok(()) };
                let events = match channels.get(&channel) {
                    Some(sender) => sender.subscribe(),
                    None => {
                        subscriptions.subscribe(&channel).await?;
                        let (sender, events) = broadcast::channel(BACKLOG);
                        channels.insert(channel, sender);
                        events
                    }
                };
                // The connection may have given up waiting; the sweep cleans up after it.
                let _ = reply.send(events);
            }
            message = messages.next() => {
                let Some(message) = message else {
                    return Err(std::io::Error::from(std::io::ErrorKind::ConnectionReset).into());
                };
                forward(&channels, &message);
            }
            _ = sweep.tick() => {
                let unused: Vec<String> = channels
                    .iter()
                    .filter(|(_, sender)| sender.receiver_count() == 0)
                    .map(|(channel, _)| channel.clone())
                    .collect();
                for channel in unused {
                    subscriptions.unsubscribe(&channel).await?;
                    channels.remove(&channel);
                }
            }
        }
    }
}

fn forward(channels: &HashMap<String, broadcast::Sender<Utf8Bytes>>, message: &Msg) {
    let Some(sender) = channels.get(message.get_channel_name()) else {
        return;
    };
    match message.get_payload::<String>() {
        // Fails only when nobody listens any more, which is fine.
        Ok(event) => drop(sender.send(event.into())),
        Err(error) => warn!(%error, "ignored an unreadable event"),
    }
}
