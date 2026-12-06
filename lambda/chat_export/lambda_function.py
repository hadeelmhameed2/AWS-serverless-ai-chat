import json
import os
import re
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config

table = boto3.resource("dynamodb").Table(os.environ.get("TABLE_NAME", "chat-history"))
s3 = boto3.client("s3", region_name="us-east-1", config=Config(signature_version="s3v4"))
BUCKET = os.environ["BUCKET_NAME"]
URL_EXPIRES_SECONDS = 3600            # download link is valid for 1 hour
FONT_DIR = os.environ.get("FONT_DIR", "/opt/fonts")   # fonts come from the pdf-layer

USER_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
SUPPORTED_FORMATS = ("txt", "pdf")

HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
}


def build_response(status_code, body):
    return {"statusCode": status_code, "headers": HEADERS, "body": json.dumps(body)}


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
def build_txt(user_id, items):
    lines = [
        "Academic Chat - Conversation History",
        f"User: {user_id}",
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
def build_pdf(user_id, items):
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
    pdf.cell(0, 6, f"User: {user_id}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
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
    print("event =", event)

    try:
        body = json.loads(event.get("body") or "{}")
    except (json.JSONDecodeError, TypeError):
        return build_response(400, {"error": "Request body must be valid JSON"})
    if not isinstance(body, dict):
        return build_response(400, {"error": "Request body must be a JSON object"})

    user_id = body.get("user_id")
    if not isinstance(user_id, str) or not USER_ID_PATTERN.match(user_id):
        return build_response(400, {"error": "Missing or invalid 'user_id'"})

    file_format = str(body.get("format", "txt")).lower()
    if file_format not in SUPPORTED_FORMATS:
        return build_response(400, {"error": "Unsupported format. Use 'txt' or 'pdf'"})

    items = get_full_history(user_id)
    if not items:
        return build_response(404, {"error": "No chat history found for this user"})

    # Build the file and save it in S3 (all files are kept for future use)
    file_type = FILE_TYPES[file_format]
    content = file_type["builder"](user_id, items)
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

    # Temporary private download link
    download_url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": BUCKET, "Key": file_key},
        ExpiresIn=URL_EXPIRES_SECONDS,
    )
    print(f"Exported {len(items)} messages as {file_format.upper()} to s3://{BUCKET}/{file_key}")

    return build_response(200, {
        "download_url": download_url,
        "file_key": file_key,
        "format": file_format,
        "messages": len(items),
    })
