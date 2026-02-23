#!/bin/bash
# Test script for containerization setup
# Verifies that containers are working correctly

set -e

LB_URL=${LB_URL:-"http://localhost:8082"}

echo "=== Testing Containerization Setup ==="
echo ""

# Test 1: Load balancer health
echo "1. Testing load balancer health..."
if curl -f -s "$LB_URL/health" > /dev/null; then
    echo "   ✓ Load balancer is healthy"
else
    echo "   ✗ Load balancer is not responding"
    exit 1
fi

# Test 2: Load balancer status
echo "2. Testing load balancer status endpoint..."
STATUS=$(curl -s "$LB_URL/status")
if echo "$STATUS" | python3 -c "import sys, json; json.load(sys.stdin)" > /dev/null 2>&1; then
    echo "   ✓ Status endpoint returns valid JSON"
    BACKEND_COUNT=$(echo "$STATUS" | python3 -c "import sys, json; data=json.load(sys.stdin); print(len(data.get('backends', [])))")
    echo "   ✓ Found $BACKEND_COUNT backend(s)"
else
    echo "   ✗ Status endpoint failed"
    exit 1
fi

# Test 3: Recommendation endpoint
echo "3. Testing recommendation endpoint..."
REC_RESPONSE=$(curl -s "$LB_URL/recommend/12345")
if [ -n "$REC_RESPONSE" ]; then
    REC_COUNT=$(echo "$REC_RESPONSE" | tr ',' '\n' | wc -l | tr -d ' ')
    echo "   ✓ Recommendation endpoint responds"
    echo "   ✓ Returned $REC_COUNT recommendations"
else
    echo "   ✗ Recommendation endpoint failed"
    exit 1
fi

# Test 4: Multiple users get different recommendations
echo "4. Testing personalization..."
REC1=$(curl -s "$LB_URL/recommend/11111")
REC2=$(curl -s "$LB_URL/recommend/22222")
if [ "$REC1" != "$REC2" ]; then
    echo "   ✓ Different users get different recommendations"
else
    echo "   ⚠ Different users got same recommendations (may be expected for cold-start)"
fi

# Test 5: Backend health
echo "5. Checking backend health..."
HEALTHY_COUNT=$(echo "$STATUS" | python3 -c "import sys, json; data=json.load(sys.stdin); print(sum(1 for b in data.get('backends', []) if b.get('healthy', False)))")
if [ "$HEALTHY_COUNT" -gt 0 ]; then
    echo "   ✓ $HEALTHY_COUNT backend(s) are healthy"
else
    echo "   ✗ No healthy backends found"
    exit 1
fi

echo ""
echo "=== All Tests Passed ==="
echo ""
echo "Load balancer status:"
echo "$STATUS" | python3 -m json.tool

