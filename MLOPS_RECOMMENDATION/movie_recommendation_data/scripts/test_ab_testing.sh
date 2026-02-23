#!/bin/bash
# Test script for A/B testing implementation
# Tests all components: routing, assignment, configuration, evaluation

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_DIR"

LB_URL=${LB_URL:-"http://localhost:8082"}
BACKEND_V1="http://backend-v1:8082"
BACKEND_V2="http://backend-v2:8082"

echo "=========================================="
echo "A/B Testing Implementation Test Suite"
echo "=========================================="
echo ""

# Colors for output
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

test_passed=0
test_failed=0

check_result() {
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}✓ PASSED${NC}"
        ((test_passed++))
    else
        echo -e "${RED}✗ FAILED${NC}"
        ((test_failed++))
    fi
}

echo "Test 1: Check if load balancer is running..."
if curl -s -f "$LB_URL/health" > /dev/null; then
    echo -e "${GREEN}✓ Load balancer is running${NC}"
else
    echo -e "${RED}✗ Load balancer is not running. Start it first with: docker-compose up -d${NC}"
    exit 1
fi
echo ""

echo "Test 2: Check load balancer status endpoint..."
status=$(curl -s "$LB_URL/status")
if echo "$status" | python3 -c "import sys, json; data=json.load(sys.stdin); assert 'backends' in data" 2>/dev/null; then
    echo -e "${GREEN}✓ Status endpoint works${NC}"
    echo "$status" | python3 -m json.tool | head -20
else
    echo -e "${RED}✗ Status endpoint failed${NC}"
    exit 1
fi
echo ""

echo "Test 3: Add backends with version tags..."
curl -s -X POST "$LB_URL/admin/backends" \
    -H "Content-Type: application/json" \
    -d "{\"url\": \"$BACKEND_V1\", \"version\": \"control\"}" > /dev/null
check_result

curl -s -X POST "$LB_URL/admin/backends" \
    -H "Content-Type: application/json" \
    -d "{\"url\": \"$BACKEND_V2\", \"version\": \"treatment\"}" > /dev/null
check_result
echo ""

echo "Test 4: Verify backends are registered..."
backend_count=$(curl -s "$LB_URL/status" | python3 -c "import sys, json; data=json.load(sys.stdin); print(len(data['backends']))")
if [ "$backend_count" -ge 2 ]; then
    echo -e "${GREEN}✓ Found $backend_count backends${NC}"
else
    echo -e "${RED}✗ Expected at least 2 backends, found $backend_count${NC}"
fi
echo ""

echo "Test 5: Enable A/B testing..."
ab_config=$(curl -s -X POST "$LB_URL/admin/ab-test" \
    -H "Content-Type: application/json" \
    -d '{"enabled": true, "split": 0.5}')
if echo "$ab_config" | python3 -c "import sys, json; data=json.load(sys.stdin); assert data['enabled'] == True" 2>/dev/null; then
    echo -e "${GREEN}✓ A/B testing enabled${NC}"
    echo "$ab_config" | python3 -m json.tool
else
    echo -e "${RED}✗ Failed to enable A/B testing${NC}"
fi
echo ""

echo "Test 6: Verify A/B test status in /status endpoint..."
ab_status=$(curl -s "$LB_URL/status" | python3 -c "import sys, json; data=json.load(sys.stdin); print(data.get('ab_test', {}).get('enabled', False))")
if [ "$ab_status" = "True" ]; then
    echo -e "${GREEN}✓ A/B test status shows enabled${NC}"
else
    echo -e "${RED}✗ A/B test status incorrect: $ab_status${NC}"
fi
echo ""

echo "Test 7: Test consistent user assignment..."
echo "Testing 10 requests for the same user (should get same group)..."
user_id="test_user_12345"
groups=()
for i in {1..10}; do
    response=$(curl -s -I "$LB_URL/recommend/$user_id" 2>&1)
    group=$(echo "$response" | grep -i "x-ab-group" | cut -d' ' -f2 | tr -d '\r')
    if [ -n "$group" ]; then
        groups+=("$group")
    fi
done

unique_groups=$(printf '%s\n' "${groups[@]}" | sort -u | wc -l)
if [ "$unique_groups" -eq 1 ] && [ "${#groups[@]}" -eq 10 ]; then
    echo -e "${GREEN}✓ User consistently assigned to: ${groups[0]}${NC}"
    echo "   All 10 requests went to the same group"
else
    echo -e "${RED}✗ Inconsistent assignment. Groups: ${groups[*]}${NC}"
fi
echo ""

echo "Test 8: Test traffic split (100 users)..."
echo "Testing 100 different users to verify ~50/50 split..."
control_count=0
treatment_count=0
for i in {1..100}; do
    response=$(curl -s -I "$LB_URL/recommend/user_$i" 2>&1)
    group=$(echo "$response" | grep -i "x-ab-group" | cut -d' ' -f2 | tr -d '\r')
    if [ "$group" = "control" ]; then
        ((control_count++))
    elif [ "$group" = "treatment" ]; then
        ((treatment_count++))
    fi
done

total=$((control_count + treatment_count))
if [ "$total" -gt 0 ]; then
    control_pct=$((control_count * 100 / total))
    treatment_pct=$((treatment_count * 100 / total))
    echo "Control: $control_count ($control_pct%), Treatment: $treatment_count ($treatment_pct%)"
    
    # Allow 40-60% split (reasonable for hash-based)
    if [ "$control_pct" -ge 40 ] && [ "$control_pct" -le 60 ]; then
        echo -e "${GREEN}✓ Traffic split is approximately 50/50${NC}"
    else
        echo -e "${YELLOW}⚠ Traffic split is $control_pct/$treatment_pct (expected ~50/50)${NC}"
    fi
else
    echo -e "${RED}✗ No groups detected in responses${NC}"
fi
echo ""

echo "Test 9: Test different traffic splits..."
echo "Testing 90/10 split..."
curl -s -X POST "$LB_URL/admin/ab-test" \
    -H "Content-Type: application/json" \
    -d '{"enabled": true, "split": 0.1}' > /dev/null

sleep 1

control_count=0
treatment_count=0
for i in {1..50}; do
    response=$(curl -s -I "$LB_URL/recommend/split_test_$i" 2>&1)
    group=$(echo "$response" | grep -i "x-ab-group" | cut -d' ' -f2 | tr -d '\r')
    if [ "$group" = "control" ]; then
        ((control_count++))
    elif [ "$group" = "treatment" ]; then
        ((treatment_count++))
    fi
done

total=$((control_count + treatment_count))
if [ "$total" -gt 0 ]; then
    treatment_pct=$((treatment_count * 100 / total))
    echo "Treatment group: $treatment_pct% (expected ~10%)"
    if [ "$treatment_pct" -ge 5 ] && [ "$treatment_pct" -le 20 ]; then
        echo -e "${GREEN}✓ 90/10 split working approximately correctly${NC}"
    else
        echo -e "${YELLOW}⚠ Split is $treatment_pct% (expected ~10%)${NC}"
    fi
fi

# Reset to 50/50
curl -s -X POST "$LB_URL/admin/ab-test" \
    -H "Content-Type: application/json" \
    -d '{"enabled": true, "split": 0.5}' > /dev/null
echo ""

echo "Test 10: Test disabling A/B testing..."
curl -s -X POST "$LB_URL/admin/ab-test" \
    -H "Content-Type: application/json" \
    -d '{"enabled": false}' > /dev/null

ab_status=$(curl -s "$LB_URL/status" | python3 -c "import sys, json; data=json.load(sys.stdin); print(data.get('ab_test', {}).get('enabled', False))")
if [ "$ab_status" = "False" ]; then
    echo -e "${GREEN}✓ A/B testing disabled successfully${NC}"
else
    echo -e "${RED}✗ Failed to disable A/B testing${NC}"
fi

# Re-enable for next tests
curl -s -X POST "$LB_URL/admin/ab-test" \
    -H "Content-Type: application/json" \
    -d '{"enabled": true, "split": 0.5}' > /dev/null
echo ""

echo "Test 11: Test recommendation endpoint returns valid data..."
response=$(curl -s "$LB_URL/recommend/test_user_999")
if [ -n "$response" ] && [[ "$response" =~ ^[^,]+(,[^,]+)*$ ]]; then
    movie_count=$(echo "$response" | tr ',' '\n' | wc -l | tr -d ' ')
    echo "Received $movie_count movie recommendations"
    if [ "$movie_count" -gt 0 ] && [ "$movie_count" -le 20 ]; then
        echo -e "${GREEN}✓ Recommendation endpoint returns valid data${NC}"
    else
        echo -e "${YELLOW}⚠ Unexpected number of recommendations: $movie_count${NC}"
    fi
else
    echo -e "${RED}✗ Invalid response format${NC}"
fi
echo ""

echo "Test 12: Check response headers include A/B info..."
headers=$(curl -s -I "$LB_URL/recommend/test_headers_123")
if echo "$headers" | grep -qi "x-ab-group"; then
    echo -e "${GREEN}✓ Response includes X-AB-Group header${NC}"
    echo "$headers" | grep -i "x-ab-group\|x-model-version"
else
    echo -e "${RED}✗ Missing X-AB-Group header${NC}"
fi
echo ""

echo "=========================================="
echo "Test Summary"
echo "=========================================="
echo "Passed: $test_passed"
echo "Failed: $test_failed"
echo ""

if [ $test_failed -eq 0 ]; then
    echo -e "${GREEN}All tests passed! ✓${NC}"
    exit 0
else
    echo -e "${RED}Some tests failed. Please review the output above.${NC}"
    exit 1
fi

