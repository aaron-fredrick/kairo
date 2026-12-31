//! Settings, read from environment variables or files in `/run/secrets`.

use std::{env, fs, net::SocketAddr, path::Path, str::FromStr, time::Duration};

use anyhow::{Context, Result, bail, ensure};

const SECRETS_DIR: &str = "/run/secrets";
const MIN_SECRET_LENGTH: usize = 32;
/// A connection's presence entry must be renewed well before it expires.
const MAX_RECHECK_SECONDS: f64 = 45.0;

pub struct Config {
    pub address: SocketAddr,
    pub core_url: String,
    pub redis_url: String,
    pub internal_secret: String,
    pub recheck_interval: Duration,
    pub log_level: String,
    /// Unset: readable lines in a terminal, otherwise JSON.
    pub log_json: Option<bool>,
}

impl Config {
    pub fn load() -> Result<Self> {
        Self::from_source(|name| {
            env::var(name).ok().or_else(|| {
                fs::read_to_string(Path::new(SECRETS_DIR).join(name.to_lowercase())).ok()
            })
        })
    }

    fn from_source(source: impl Fn(&str) -> Option<String>) -> Result<Self> {
        let find = |name: &str| {
            source(name)
                .map(|value| value.trim().to_owned())
                .filter(|value| !value.is_empty())
        };
        let require = |name: &str| find(name).with_context(|| format!("{name} is required"));

        let internal_secret = require("INTERNAL_SECRET")?;
        ensure!(
            internal_secret.len() >= MIN_SECRET_LENGTH,
            "INTERNAL_SECRET must be at least {MIN_SECRET_LENGTH} characters and match core's"
        );
        let recheck_seconds = parse_or(
            find("ACCESS_RECHECK_SECONDS"),
            "ACCESS_RECHECK_SECONDS",
            30.0,
        )?;
        if !(recheck_seconds > 0.0 && recheck_seconds <= MAX_RECHECK_SECONDS) {
            bail!("ACCESS_RECHECK_SECONDS must be above 0 and at most {MAX_RECHECK_SECONDS}");
        }

        Ok(Self {
            address: SocketAddr::new(
                parse_or(find("HOST"), "HOST", [127, 0, 0, 1].into())?,
                parse_or(find("PORT"), "PORT", 8100)?,
            ),
            core_url: require("CORE_URL")?.trim_end_matches('/').to_owned(),
            redis_url: require("REDIS_URL")?,
            internal_secret,
            recheck_interval: Duration::from_secs_f64(recheck_seconds),
            log_level: find("LOG_LEVEL").unwrap_or_else(|| "info".to_owned()),
            log_json: find("LOG_JSON")
                .map(|value| parse_or(Some(value), "LOG_JSON", false))
                .transpose()?,
        })
    }
}

fn parse_or<T: FromStr>(value: Option<String>, name: &str, default: T) -> Result<T> {
    match value {
        None => Ok(default),
        // The value is left out of the message, in case a secret ended up in the wrong variable.
        Some(text) => text
            .to_lowercase()
            .parse()
            .ok()
            .with_context(|| format!("{name} has an invalid value")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SECRET: &str = "a-secret-that-is-long-enough-to-use";

    fn load(changes: &[(&str, &str)]) -> Result<Config> {
        Config::from_source(|name| {
            let changed = changes.iter().find(|(key, _)| *key == name);
            let value = match (changed, name) {
                (Some((_, value)), _) => value,
                (None, "CORE_URL") => "http://core:8000/",
                (None, "REDIS_URL") => "redis://redis",
                (None, "INTERNAL_SECRET") => SECRET,
                (None, _) => return None,
            };
            Some(value.to_owned())
        })
    }

    #[test]
    fn defaults_are_local() {
        let config = load(&[]).expect("valid settings");
        assert_eq!(config.address.to_string(), "127.0.0.1:8100");
        assert_eq!(config.core_url, "http://core:8000");
    }

    #[test]
    fn secrets_from_files_may_end_with_a_newline() {
        let secret = format!("{SECRET}\n");
        let config = load(&[("INTERNAL_SECRET", &secret)]).expect("valid settings");
        assert_eq!(config.internal_secret, SECRET);
    }

    #[test]
    fn mistakes_are_refused_without_repeating_the_value() {
        for (name, value) in [
            ("INTERNAL_SECRET", "short"),
            ("CORE_URL", ""),
            ("REDIS_URL", " "),
            ("PORT", "eighty"),
            ("HOST", "localhost!"),
            ("ACCESS_RECHECK_SECONDS", "60"),
            ("ACCESS_RECHECK_SECONDS", "0"),
            ("ACCESS_RECHECK_SECONDS", "NaN"),
        ] {
            let error = load(&[(name, value)])
                .err()
                .expect("must be refused")
                .to_string();
            assert!(error.contains(name), "{error}");
            assert!(
                value.trim().is_empty() || !error.contains(value) || value.len() < 3,
                "{error}"
            );
        }
    }
}
