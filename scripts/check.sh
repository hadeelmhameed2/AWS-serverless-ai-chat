#!/usr/bin/env bash
# Final check for the Academic Chat homework. Run in AWS CloudShell: bash check.sh
API=YOUR_API_ID
POOL=YOUR_USER_POOL_ID
CLIENT=YOUR_APP_CLIENT_ID
APP=YOUR_AMPLIFY_APP_ID
SITE=https://staging.$APP.amplifyapp.com
BASE=https://$API.execute-api.us-east-1.amazonaws.com/prod

ok()  { echo "  OK    $1"; }
bad() { echo "  FIX   $1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1 (got: $2)"; fi; }

echo "== 1. Cognito =="
check "Self sign-up is disabled" "$(aws cognito-idp describe-user-pool --user-pool-id $POOL --query UserPool.AdminCreateUserConfig.AllowAdminCreateUserOnly --output text)" "True"
aws cognito-idp list-users --user-pool-id $POOL --query "Users[].[Attributes[?Name=='email'].Value|[0],Attributes[?Name=='name'].Value|[0],UserStatus]" --output text | sed 's/^/        /'
aws cognito-idp describe-user-pool-client --user-pool-id $POOL --client-id $CLIENT --query "UserPoolClient.[CallbackURLs[0],LogoutURLs[0],join(' ',AllowedOAuthScopes)]" --output text | sed 's/^/        /'

echo "== 2. API Gateway =="
for p in chat export history; do
  M=POST; [ "$p" = "history" ] && M=GET
  RID=$(aws apigateway get-resources --rest-api-id $API --query "items[?path=='/$p'].id" --output text)
  check "/$p $M requires sign-in" "$(aws apigateway get-method --rest-api-id $API --resource-id $RID --http-method $M --query authorizationType --output text)" "COGNITO_USER_POOLS"
done
if aws apigateway get-authorizers --rest-api-id $API --query "items[].providerARNs[0]" --output text | grep -q "$POOL"; then
  ok "Authorizer uses the correct user pool"
else
  bad "Authorizer is NOT using $POOL"
fi
RATE=$(aws apigateway get-stage --rest-api-id $API --stage-name prod --query 'methodSettings."*/*".throttlingRateLimit' --output text 2>/dev/null)
if [ -n "$RATE" ] && [ "$RATE" != "None" ]; then ok "Throttling is on ($RATE requests/second)"; else bad "No throttling on stage prod"; fi

echo "== 3. Attack tests (from the internet, without signing in) =="
for t in "POST chat" "POST export" "GET history"; do
  set -- $t
  CODE=$(curl -s -o /dev/null -w "%{http_code}" -X "$1" -H "Content-Type: application/json" \
         -d '{"user_id":"test-user-1","user_prompt":"hi","format":"txt"}' "$BASE/$2")
  check "$1 /$2 without a token is rejected (401)" "$CODE" "401"
done
CODE=$(curl -s -o /dev/null -w "%{http_code}" -H "Authorization: eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJoYWNrZXIifQ.fake" "$BASE/history")
check "GET /history with a forged token is rejected (401)" "$CODE" "401"

echo "== 4. Lambda =="
for f in chat-openai chat-export; do
  check "$f allows only the Amplify site (CORS)" "$(aws lambda get-function-configuration --function-name $f --query Environment.Variables.ALLOWED_ORIGIN --output text)" "$SITE"
done
FOUND=0
for f in $(aws lambda list-functions --query "Functions[].FunctionName" --output text); do
  if URL=$(aws lambda get-function-url-config --function-name "$f" --query FunctionUrl --output text 2>/dev/null); then
    bad "Public Function URL still exists: $f ($URL)"; FOUND=1
  fi
done
[ $FOUND = 0 ] && ok "No public Lambda Function URLs"

echo "== 5. Amplify site =="
check "Latest deployment" "$(aws amplify list-jobs --app-id $APP --branch-name staging --query 'jobSummaries[0].status' --output text)" "SUCCEED"
check "Site is online" "$(curl -s -o /dev/null -w '%{http_code}' $SITE/)" "200"

echo "== 6. Leftovers (should list only what you use) =="
echo "  APIs:       $(aws apigateway get-rest-apis --query 'items[].name' --output text)"
echo "  User pools: $(aws cognito-idp list-user-pools --max-results 20 --query 'UserPools[].Name' --output text)"
