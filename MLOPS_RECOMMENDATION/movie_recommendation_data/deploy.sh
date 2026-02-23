#!/bin/bash
# Deployment script for zero-downtime updates
# Usage: ./deploy.sh [version] [backend-url]

set -e

VERSION=${1:-"v$(date +%Y%m%d-%H%M%S)"}
BACKEND_URL=${2:-"http://localhost:8083"}
LB_URL=${LB_URL:-"http://localhost:8082"}

echo "=== Deploying version $VERSION ==="
echo "Backend URL: $BACKEND_URL"
echo "Load Balancer URL: $LB_URL"

# Check if load balancer is running
if ! curl -f -s "$LB_URL/health" > /dev/null; then
    echo "ERROR: Load balancer is not responding at $LB_URL"
    exit 1
fi

# Add new backend to load balancer
echo "Adding new backend to load balancer..."
curl -X POST "$LB_URL/admin/backends" \
    -H "Content-Type: application/json" \
    -d "{\"url\": \"$BACKEND_URL\", \"version\": \"$VERSION\"}" \
    || { echo "ERROR: Failed to add backend"; exit 1; }

echo "Waiting for backend to become healthy..."
for i in {1..30}; do
    STATUS=$(curl -s "$LB_URL/status" | python3 -c "import sys, json; data=json.load(sys.stdin); print('healthy' if any(b['url']=='$BACKEND_URL' and b['healthy'] for b in data['backends']) else 'unhealthy')")
    if [ "$STATUS" = "healthy" ]; then
        echo "Backend is healthy!"
        break
    fi
    sleep 2
done

if [ "$STATUS" != "healthy" ]; then
    echo "WARNING: Backend did not become healthy, but continuing..."
fi

# Optionally remove old backends (commented out for safety)
# echo "Removing old backends..."
# OLD_BACKENDS=$(curl -s "$LB_URL/status" | python3 -c "import sys, json; data=json.load(sys.stdin); [print(b['url']) for b in data['backends'] if b['version'] != '$VERSION' and b['healthy']]")
# for old_url in $OLD_BACKENDS; do
#     echo "Removing: $old_url"
#     curl -X DELETE "$LB_URL/admin/backends/$old_url"
# done

echo "=== Deployment complete ==="
echo "Current backends:"
curl -s "$LB_URL/status" | python3 -m json.tool

