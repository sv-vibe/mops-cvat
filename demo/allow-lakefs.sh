# Sourced by CVAT before starting Smokescreen. Allow only the internal gateway.
lakefs_ip="$(getent ahostsv4 lakefs | awk 'NR==1 {print $1}')"
test -n "$lakefs_ip"
export SMOKESCREEN_OPTS="${SMOKESCREEN_OPTS:-} --allow-address=$lakefs_ip:8000"
