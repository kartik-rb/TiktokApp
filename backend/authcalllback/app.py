import os, json, requests
from dotenv import load_dotenv
from flask import Flask, request, redirect

load_dotenv()

APP_KEY = os.environ["APP_KEY"]
APP_SECRET = os.environ["APP_SECRET"]
AUTH_URL = os.environ["AUTH_URL"]

app = Flask(__name__)

@app.route("/")
def home():
    return "OK"

@app.route("/login")
def login():
    return redirect(AUTH_URL)

@app.route("/callback")
def callback():
    code = request.args.get("code")
    if not code:
        return "No code received", 400

    r = requests.get(
        "https://auth.tiktok-shops.com/api/v2/token/get",
        params={
            "app_key": APP_KEY,
            "app_secret": APP_SECRET,
            "auth_code": code,
            "grant_type": "authorized_code",
        },
        timeout=30,
    )
    data = r.json()
    with open("tokens.json", "w") as f:
        json.dump(data, f, indent=2)
    return "Authorization complete. You can close this tab."

if __name__ == "__main__":
    # cert = os.environ.get("SSL_CERT", "fullchain.pem")
    # key = os.environ.get("SSL_KEY", "privkey.pem")
    # app.run(host="0.0.0.0", port=443, ssl_context=(cert, key))
    app.run(host="127.0.0.1", port=5000)
