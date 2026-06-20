FROM debian:bookworm AS build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    ca-certificates \
    cmake \
    git \
    ninja-build \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace
COPY projects/distributed-runtime/cpp /workspace/cpp

RUN cmake -S /workspace/cpp -B /workspace/build -G Ninja -DBUILD_TESTING=OFF \
    && cmake --build /workspace/build --target runtime

FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    iproute2 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=build /workspace/build/runtime /usr/local/bin/runtime
COPY projects/distributed-runtime/scenarios /runtime/scenarios
COPY projects/distributed-runtime/docker/entrypoint.sh /runtime/entrypoint.sh

RUN chmod +x /runtime/entrypoint.sh

ENTRYPOINT ["/runtime/entrypoint.sh"]
