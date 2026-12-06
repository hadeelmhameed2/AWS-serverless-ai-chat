import json
import os
import time

import boto3
from boto3.dynamodb.conditions import Key
from openai import OpenAI

client = OpenAI(api_key=os.environ["OPENAI_API_KEY"].strip())
MODEL = os.environ.get("OPENAI_MODEL", "gpt-4.1-mini")
table = boto3.resource("dynamodb").Table(os.environ.get("TABLE_NAME", "chat-history"))

HISTORY_LIMIT = 6  # only the 6 most recent messages are sent to OpenAI

HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
}


def build_response(status_code, body):
    return {"statusCode": status_code, "headers": HEADERS, "body": json.dumps(body)}


def get_recent_history(user_id):
    """Return the user's 6 most recent messages, oldest first."""
    result = table.query(
        KeyConditionExpression=Key("user_id").eq(user_id),
        ScanIndexForward=False,   # newest first
        Limit=HISTORY_LIMIT,
    )
    items = list(reversed(result["Items"]))  # back to chronological order
    return [{"role": item["role"], "content": item["content"]} for item in items]


def save_message(user_id, role, content):
    table.put_item(Item={
        "user_id": user_id,
        "ts": time.time_ns(),
        "role": role,
        "content": content,
    })


def lambda_handler(event, context):
    print("event =", event)

    # 1. Read and validate the input
    try:
        body = json.loads(event.get("body") or "{}")
    except (json.JSONDecodeError, TypeError):
        return build_response(400, {"error": "Request body must be valid JSON"})
    if not isinstance(body, dict):
        return build_response(400, {"error": "Request body must be a JSON object"})

    user_prompt = body.get("user_prompt")
    user_id = body.get("user_id")

    if not isinstance(user_prompt, str) or not user_prompt.strip():
        return build_response(400, {"error": "Missing or empty 'user_prompt'"})
    if not isinstance(user_id, str) or not user_id.strip() or len(user_id) > 100:
        return build_response(400, {"error": "Missing or invalid 'user_id'"})

    user_prompt = user_prompt.strip()
    user_id = user_id.strip()

    # 2. Build the context: last 6 messages + the current prompt
    history = get_recent_history(user_id)
    input_messages = history + [{"role": "user", "content": user_prompt}]
    print(f"user_id={user_id}: sending {len(history)} history messages + current prompt")

    # 3. Call OpenAI (store=False: history is managed only by DynamoDB)
    try:
        response = client.responses.create(
            model=MODEL,
            input=input_messages,
            store=False,
        )
    except Exception as e:
        print("OpenAI error:", repr(e))
        return build_response(502, {"error": "Failed to get a response from the AI service"})

    ai_reply = response.output_text

    # 4. Save both the prompt and the reply
    save_message(user_id, "user", user_prompt)
    save_message(user_id, "assistant", ai_reply)

    return build_response(200, {"response": ai_reply})