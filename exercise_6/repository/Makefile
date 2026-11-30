IMAGE := download.aivp.io:8443/bus-catcher:latest
PLATFORM := linux/amd64

.PHONY: build
build:
	docker build --platform $(PLATFORM) -f Dockerfile -t $(IMAGE) .
