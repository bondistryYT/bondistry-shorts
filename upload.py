"""YouTube upload via the official Data API v3.

One-time setup: put client_secret.json (OAuth 'Desktop app' credentials) next to this file and run
    python upload.py --auth
A browser opens; approve once. token.json is saved and reused (and refreshed) after that.
"""
import argparse
import json
import os
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

HERE = Path(__file__).parent
SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.force-ssl",
          "https://www.googleapis.com/auth/yt-analytics.readonly"]


def get_service(name="youtube", version="v3"):
    token = HERE / "token.json"
    if os.environ.get("YT_TOKEN_JSON") and not token.exists():  # CI: token stored as a secret
        token.write_text(os.environ["YT_TOKEN_JSON"])
    creds = Credentials.from_authorized_user_file(str(token), SCOPES) if token.exists() else None
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token.write_text(creds.to_json())
    if not creds or not creds.valid:
        flow = InstalledAppFlow.from_client_secrets_file(str(HERE / "client_secret.json"), SCOPES)
        creds = flow.run_local_server(port=0)
        token.write_text(creds.to_json())
    return build(name, version, credentials=creds)


def upload(video_path, title, description, tags, category_id="17", privacy="public", publish_at=None):
    yt = get_service()
    status = {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}
    if publish_at:  # RFC3339, e.g. 2026-12-19T14:00:00Z ; video must be private until then
        status.update(privacyStatus="private", publishAt=publish_at)
    body = {
        "snippet": {"title": title[:100], "description": description, "tags": tags, "categoryId": category_id},
        "status": status,
    }
    media = MediaFileUpload(str(video_path), mimetype="video/mp4", chunksize=-1, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


def post_comment(video_id, text):
    yt = get_service()
    yt.commentThreads().insert(
        part="snippet",
        body={"snippet": {"videoId": video_id, "topLevelComment": {"snippet": {"textOriginal": text}}}}).execute()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--auth", action="store_true", help="run the one-time sign-in")
    ap.add_argument("--video")
    ap.add_argument("--title", default="Test")
    a = ap.parse_args()
    if a.auth:
        get_service()
        print("Signed in. token.json saved.")
    elif a.video:
        print("Uploaded:", upload(a.video, a.title, "", []))
