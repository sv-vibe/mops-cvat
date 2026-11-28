# Permit the dedicated test service through the normal outbound proxy.
lakefs_ip_addr="$(getent hosts lakefs | head -1 | awk '{ print $1 }')"
export SMOKESCREEN_OPTS="$SMOKESCREEN_OPTS --allow-address=\"$lakefs_ip_addr\""
