# Build from this folder:
#   docker build -t kairo-gateway apps/gateway

FROM rust:1-slim-bookworm AS build
WORKDIR /build
COPY Cargo.toml Cargo.lock ./
# Compile the dependencies on their own, so a change in src does not repeat that.
RUN mkdir src && echo 'fn main() {}' > src/main.rs && cargo build --release --locked
COPY src ./src
RUN touch src/main.rs && cargo build --release --locked

FROM gcr.io/distroless/cc-debian12:nonroot
COPY --from=build /build/target/release/kairo-gateway /kairo-gateway
ENV HOST=0.0.0.0
EXPOSE 8100
# The image has no shell for a HEALTHCHECK; let the platform ask /health/ready.
ENTRYPOINT ["/kairo-gateway"]
