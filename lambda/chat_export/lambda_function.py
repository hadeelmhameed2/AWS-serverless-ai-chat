"""
chat_export - POST /export (protected by a Cognito authorizer)
Builds the signed-in user's full chat history as TXT or PDF, keeps it in S3,
and returns a short-lived presigned download link.

Security: the user comes ONLY from the Cognito token ("sub"), never from the
request body, so nobody can export another user's history.
"""
import json
import os
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config

table = boto3.resource("dynamodb").Table(os.environ.get("TABLE_NAME", "chat-history"))
s3 = boto3.client("s3", region_name="us-east-1", config=Config(signature_version="s3v4"))
BUCKET = os.environ["BUCKET_NAME"]
URL_EXPIRES_SECONDS = 300             # download link is valid for 5 minutes
FONT_DIR = os.environ.get("FONT_DIR", "/opt/fonts")   # fonts come from the pdf-layer
ALLOWED_ORIGIN = os.environ["ALLOWED_ORIGIN"]         # your Amplify URL, no trailing slash
SUPPORTED_FORMATS = ("txt", "pdf")

HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": ALLOWED_ORIGIN,
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
    "Access-Control-Allow-Methods": "POST,OPTIONS",
    "Vary": "Origin",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}


def build_response(status_code, body):
    return {"statusCode": status_code, "headers": HEADERS, "body": json.dumps(body)}


def get_user(event):
    """Return (user_id, display_name) from the verified Cognito token, or (None, None)."""
    claims = (event.get("requestContext") or {}).get("authorizer", {}).get("claims") or {}
    return claims.get("sub"), (claims.get("name") or claims.get("email") or "User")


def get_full_history(user_id):
    """Return ALL messages of the user, oldest first (handles pagination)."""
    items = []
    kwargs = {"KeyConditionExpression": Key("user_id").eq(user_id)}
    while True:
        result = table.query(**kwargs)
        items.extend(result["Items"])
        if "LastEvaluatedKey" not in result:
            return items
        kwargs["ExclusiveStartKey"] = result["LastEvaluatedKey"]


def format_time(ts_ns):
    return datetime.fromtimestamp(int(ts_ns) / 1e9, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def now_text():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


# ---------- TXT ----------
def build_txt(user_name, items):
    lines = [
        "Academic Chat - Conversation History",
        f"User: {user_name}",
        f"Exported: {now_text()}",
        f"Messages: {len(items)}",
        "=" * 50,
        "",
    ]
    for item in items:
        speaker = "You" if item["role"] == "user" else "AI"
        lines.append(f"[{format_time(item['ts'])}] {speaker}:")
        lines.append(item["content"])
        lines.append("")
    return "\n".join(lines).encode("utf-8")


# ---------- PDF (uses fpdf2 from the pdf-layer) ----------
def build_pdf(user_name, items):
    from fpdf import FPDF               # imported here so TXT works even without the layer
    from fpdf.enums import XPos, YPos

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_font("DejaVu", "", os.path.join(FONT_DIR, "DejaVuSans.ttf"))
    pdf.add_font("DejaVu", "B", os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf"))
    pdf.set_text_shaping(True)          # correct right-to-left text (Hebrew / Arabic)
    pdf.add_page()

    pdf.set_font("DejaVu", "B", 16)
    pdf.cell(0, 10, "Academic Chat - Conversation History", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("DejaVu", "", 10)
    pdf.cell(0, 6, f"User: {user_name}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.cell(0, 6, f"Exported: {now_text()}   |   Messages: {len(items)}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(4)

    for item in items:
        is_user = item["role"] == "user"
        pdf.set_font("DejaVu", "B", 11)
        if is_user:
            pdf.set_text_color(11, 125, 218)    # blue for the user
        else:
            pdf.set_text_color(60, 60, 60)      # gray for the AI
        speaker = "You" if is_user else "AI"
        pdf.cell(0, 7, f"{speaker}  ({format_time(item['ts'])})", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        pdf.set_font("DejaVu", "", 11)
        pdf.set_text_color(0, 0, 0)
        # drop characters the font cannot draw (some emojis) so the PDF never fails
        cmap = pdf.current_font.cmap
        text = "".join(ch for ch in item["content"] if ord(ch) in cmap or ch in "\n\t")
        pdf.multi_cell(0, 6, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(3)

    return bytes(pdf.output())


FILE_TYPES = {
    "txt": {"builder": build_txt, "content_type": "text/plain; charset=utf-8"},
    "pdf": {"builder": build_pdf, "content_type": "application/pdf"},
}


def lambda_handler(event, context):
    user_id, user_name = get_user(event)
    if not user_id:   # defense in depth: API Gateway should already block this
        return build_response(401, {"error": "Unauthorized"})

    try:
        body = json.loads(event.get("body") or "{}")
    except (json.JSONDecodeError, TypeError):
        return build_response(400, {"error": "Request body must be valid JSON"})
    if not isinstance(body, dict):
        return build_response(400, {"error": "Request body must be a JSON object"})

    file_format = str(body.get("format", "txt")).lower()
    if file_format not in SUPPORTED_FORMATS:
        return build_response(400, {"error": "Unsupported format. Use 'txt' or 'pdf'"})

    try:
        items = get_full_history(user_id)
        if not items:
            return build_response(404, {"error": "No chat history found"})

        # Build the file and keep it in S3 (all files are kept for future use)
        file_type = FILE_TYPES[file_format]
        content = file_type["builder"](user_name, items)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        file_name = f"chat-history-{timestamp}.{file_format}"
        file_key = f"exports/{user_id}/{file_name}"

        s3.put_object(
            Bucket=BUCKET,
            Key=file_key,
            Body=content,
            ContentType=file_type["content_type"],
            ContentDisposition=f'attachment; filename="{file_name}"',
        )

        # Short-lived private download link
        download_url = s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": BUCKET, "Key": file_key},
            ExpiresIn=URL_EXPIRES_SECONDS,
        )
    except Exception as e:
        print("Export error:", type(e).__name__)
        return build_response(500, {"error": "Could not create the file"})

    print(f"export: user={user_id} format={file_format} messages={len(items)}")
    return build_response(200, {"download_url": download_url, "format": file_format, "messages": len(items)})
