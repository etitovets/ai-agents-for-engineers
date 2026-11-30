ARG BUILDER_PLATFORM=linux/amd64
ARG RUNNER_PLATFORM=linux/amd64

FROM --platform=$BUILDER_PLATFORM golang:1.27.2 AS builder

WORKDIR /src

COPY go.mod ./
COPY *.go ./

RUN CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o /out/bus-catcher .

FROM --platform=$RUNNER_PLATFORM alpine:3.22

RUN adduser -D -H -u 65532 app

USER app

COPY --from=builder /out/bus-catcher /usr/local/bin/bus-catcher

EXPOSE 9099

ENTRYPOINT ["/usr/local/bin/bus-catcher"]
