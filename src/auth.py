"""One-time login: opens the browser, saves token.json, then makes one test API call."""

import json

import requests
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = [
    "https://www.googleapis.com/auth/googlehealth.activity_and_fitness.readonly",
    "https://www.googleapis.com/auth/googlehealth.health_metrics_and_measurements.readonly",
    "https://www.googleapis.com/auth/googlehealth.sleep.readonly",
]

if __name__ == "__main__":
    creds = InstalledAppFlow.from_client_secrets_file("client_secret.json", SCOPES).run_local_server(port=0)
    with open("token.json", "w") as f:
        f.write(creds.to_json())
    print("Saved token.json")

    r = requests.get(
        "https://health.googleapis.com/v4/users/me/identity",
        headers={"Authorization": f"Bearer {creds.token}"},
        timeout=30,
    )
    print(r.status_code, json.dumps(r.json(), indent=2) if r.content else "")
