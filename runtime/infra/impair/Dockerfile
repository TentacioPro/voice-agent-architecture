# Fault-injection sidecar. It joins the LiveKit container's network namespace
# and applies iptables and tc rules to media ports only.
FROM alpine:3.20@sha256:d9e853e87e55526f6b2917df91a2115c36dd7c696a35be12163d44e6e2a4b6bc
RUN apk add --no-cache iproute2 iptables
COPY fault.sh /usr/local/bin/fault
RUN chmod 0755 /usr/local/bin/fault
CMD ["sleep", "infinity"]
