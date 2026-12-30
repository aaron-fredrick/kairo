//! Who is online, shared with core and the other gateways through Redis.
//!
//! Core reads the same entries, so their format is part of the contract between the two:
//! one sorted set of `<user id>:<connection id>`, scored by expiry time.

use std::time::{Duration, SystemTime, UNIX_EPOCH};

use redis::{RedisResult, aio::ConnectionManager};

/// A gateway that crashes cannot say goodbye, so entries expire unless renewed.
const TTL: Duration = Duration::from_secs(90);
const KEY: &str = "presence";

#[derive(Clone)]
pub struct Presence {
    redis: ConnectionManager,
}

impl Presence {
    pub fn new(redis: ConnectionManager) -> Self {
        Self { redis }
    }

    pub async fn renew(&self, user_id: i64, connection_id: &str) -> RedisResult<()> {
        let now = unix_seconds();
        redis::pipe()
            .atomic()
            .zadd(KEY, member(user_id, connection_id), now + TTL.as_secs_f64())
            .zrembyscore(KEY, "-inf", now)
            .expire(KEY, TTL.as_secs() as i64)
            .exec_async(&mut self.redis.clone())
            .await
    }

    /// Remove a connection; return whether the user has no others.
    pub async fn leave(&self, user_id: i64, connection_id: &str) -> RedisResult<bool> {
        let (online,): (Vec<String>,) = redis::pipe()
            .atomic()
            .zrem(KEY, member(user_id, connection_id))
            .ignore()
            .zrangebyscore(KEY, unix_seconds(), "+inf")
            .query_async(&mut self.redis.clone())
            .await?;
        let prefix = format!("{user_id}:");
        Ok(!online.iter().any(|entry| entry.starts_with(&prefix)))
    }
}

fn member(user_id: i64, connection_id: &str) -> String {
    format!("{user_id}:{connection_id}")
}

fn unix_seconds() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs_f64()
}
