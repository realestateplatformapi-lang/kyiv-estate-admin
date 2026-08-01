"""KYIV ESTATE Admin — protected operations console for Block 3 and Google Sheets."""
import json
import os
import secrets
from functools import wraps
from urllib.parse import quote

import requests
from flask import Flask, jsonify, redirect, render_template, request, session, url_for
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import service_account

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY") or secrets.token_urlsafe(32)

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
CATEGORY_TABS = {
    "apartments": "SHEETS_TABS_APARTMENTS",
    "houses": "SHEETS_TABS_HOUSES",
    "commercial": "SHEETS_TABS_COMMERCIAL",
}


def configured():
    return bool(os.getenv("GOOGLE_SHEETS_ID") and os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON"))


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if session.get("admin"):
            return view(*args, **kwargs)
        if request.path.startswith("/api/"):
            return jsonify(error="Unauthenticated"), 401
        return redirect(url_for("login"))
    return wrapped


def tabs(category):
    raw = os.getenv(CATEGORY_TABS[category], "")
    return [value.strip() for value in raw.split(",") if value.strip()]


def google_headers():
    try:
        info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
        credentials = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
        credentials.refresh(GoogleRequest())
        return {"Authorization": f"Bearer {credentials.token}"}
    except (KeyError, json.JSONDecodeError, ValueError) as error:
        raise RuntimeError("Google Sheets credentials are not configured correctly.") from error


def sheets_request(method, path, **kwargs):
    if not configured():
        raise RuntimeError("Google Sheets is not configured. Add GOOGLE_SHEETS_ID and GOOGLE_SERVICE_ACCOUNT_JSON.")
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{os.environ['GOOGLE_SHEETS_ID']}{path}"
    response = requests.request(method, url, headers=google_headers(), timeout=25, **kwargs)
    if not response.ok:
        raise RuntimeError(f"Google Sheets error: {response.text[:400]}")
    return response.json() if response.content else {}


def normalize_key(key):
    return str(key or "").strip().lower().replace(" ", "_")


def listing_from_row(tab, row_number, headers, values):
    record = {normalize_key(key): str(values[index]).strip() if index < len(values) else "" for index, key in enumerate(headers)}
    record["_tab"] = tab
    record["_row"] = row_number
    record["id"] = record.get("id") or record.get("internal_id") or f"{tab}-{row_number}"
    record["title"] = record.get("title") or record.get("ai_title") or "Без назви"
    record["property_type"] = record.get("property_type") or "—"
    record["price"] = record.get("price_usd") or record.get("price_uah") or record.get("price_eur") or "—"
    record["status"] = record.get("status") or "new"
    record["photo_url"] = record.get("photo_url") or ""
    return record


def sheet_listings(category):
    if not configured():
        raise RuntimeError("Google Sheets is not configured. Add GOOGLE_SHEETS_ID and GOOGLE_SERVICE_ACCOUNT_JSON.")
    output = []
    for tab in tabs(category):
        data = sheets_request("GET", f"/values/{quote(tab + '!A1:ZZ', safe='')}").get("values", [])
        if not data:
            continue
        headers = data[0]
        output.extend(listing_from_row(tab, index, headers, row) for index, row in enumerate(data[1:], start=2))
    return output


def find_column(tab, column_name):
    values = sheets_request("GET", f"/values/{quote(tab + '!1:1', safe='')}").get("values", [[]])
    headers = [normalize_key(value) for value in (values[0] if values else [])]
    try:
        return headers.index(normalize_key(column_name)) + 1
    except ValueError as error:
        raise RuntimeError(f"Column '{column_name}' is missing in sheet '{tab}'.") from error


def column_letter(column):
    result = ""
    while column:
        column, remainder = divmod(column - 1, 26)
        result = chr(65 + remainder) + result
    return result


@app.get("/login")
def login():
    return render_template("login.html", error=request.args.get("error"))


@app.post("/login")
def login_submit():
    valid = bool(os.getenv("ADMIN_USERNAME") and os.getenv("ADMIN_PASSWORD"))
    if valid and secrets.compare_digest(request.form.get("username", ""), os.environ["ADMIN_USERNAME"]) and secrets.compare_digest(request.form.get("password", ""), os.environ["ADMIN_PASSWORD"]):
        session.clear()
        session["admin"] = True
        return redirect(url_for("dashboard"))
    return redirect(url_for("login", error="Невірний логін або пароль."))


@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/")
@login_required
def dashboard():
    return render_template("index.html")


@app.get("/api/health")
@login_required
def health():
    block3 = os.getenv("BLOCK3_API_URL", "").rstrip("/")
    service = {"configured": bool(block3), "ok": False}
    if block3:
        try:
            response = requests.get(f"{block3}/health", timeout=10)
            service["ok"] = response.ok
            service["details"] = response.json() if response.ok else {"status": response.status_code}
        except requests.RequestException:
            service["details"] = {"status": "unreachable"}
    return jsonify(sheets={"configured": configured()}, block3=service)


@app.get("/api/listings")
@login_required
def listings():
    category = request.args.get("category", "apartments")
    if category not in CATEGORY_TABS:
        return jsonify(error="Unknown category"), 400
    query = request.args.get("q", "").strip().lower()
    status = request.args.get("status", "all").lower()
    try:
        records = sheet_listings(category)
        if query:
            records = [item for item in records if query in " ".join(str(value).lower() for value in item.values())]
        if status != "all":
            records = [item for item in records if item["status"].lower() == status]
        records.sort(key=lambda item: item.get("updated_at") or item.get("created_at") or "", reverse=True)
        return jsonify(items=records, total=len(records))
    except RuntimeError as error:
        return jsonify(error=str(error)), 503


@app.patch("/api/listings/status")
@login_required
def update_status():
    payload = request.get_json(silent=True) or {}
    tab, row, status = str(payload.get("tab", "")), payload.get("row"), str(payload.get("status", "")).strip()
    allowed_tabs = {tab_name for category in CATEGORY_TABS for tab_name in tabs(category)}
    if tab not in allowed_tabs or not isinstance(row, int) or row < 2 or not status:
        return jsonify(error="Invalid update request"), 400
    try:
        letter = column_letter(find_column(tab, "status"))
        target = quote(f"{tab}!{letter}{row}", safe="")
        sheets_request("PUT", f"/values/{target}?valueInputOption=USER_ENTERED", json={"range": f"{tab}!{letter}{row}", "majorDimension": "ROWS", "values": [[status]]})
        return jsonify(ok=True, status=status)
    except RuntimeError as error:
        return jsonify(error=str(error)), 503


@app.post("/api/block3/publish")
@login_required
def block3_publish():
    base = os.getenv("BLOCK3_API_URL", "").rstrip("/")
    if not base:
        return jsonify(error="BLOCK3_API_URL is not configured."), 503
    payload = request.get_json(silent=True) or {}
    if not payload.get("url"):
        return jsonify(error="A listing URL is required."), 400
    headers = {"Content-Type": "application/json"}
    if os.getenv("BLOCK3_API_TOKEN"):
        headers["X-Kyiv-Estate-Admin"] = os.environ["BLOCK3_API_TOKEN"]
    try:
        extracted = requests.post(f"{base}/api/extract", json={"url": payload["url"]}, headers=headers, timeout=90)
        extracted.raise_for_status()
        listing = extracted.json()
        publication = requests.post(f"{base}/api/publish", json={**listing, "language": payload.get("language", "uk"), "include_title": True, "text": listing.get("ai_description") or listing.get("description", ""), "title": listing.get("title", "")}, headers=headers, timeout=180)
        publication.raise_for_status()
        return jsonify(publication.json())
    except requests.RequestException as error:
        return jsonify(error=f"Block 3 request failed: {error}"), 502


@app.errorhandler(413)
def too_large(_error):
    return jsonify(error="Request is too large."), 413


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8080")), debug=True)
