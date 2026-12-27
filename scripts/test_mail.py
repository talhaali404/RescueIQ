"""Read one-time signup codes emitted by the explicitly enabled test mail adapter."""
import json
import os
import re
import time


def verification_code(path, email, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with open(path, encoding="utf-8") as source:
                for line in source:
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if record.get("email") == email:
                        return record["code"]
        except FileNotFoundError:
            pass
        time.sleep(0.05)
    raise TimeoutError(f"No test verification code was captured for {email}")


def verify_signup(session, base_url, email, headers=None, otp_path=None):
    headers = headers or {}
    otp_path = otp_path or os.environ.get("RESCUEIQ_TEST_EMAIL_OTP_FILE")
    if not otp_path:
        raise RuntimeError("Test OTP capture path is not configured.")
    code = verification_code(otp_path, email)
    page = session.get(base_url + "/verify-email", params={"email": email},
                       headers=headers, timeout=30)
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', page.text)
    if page.status_code != 200 or not match:
        raise AssertionError(f"Verification page failed for {email}: {page.status_code}")
    response = session.post(
        base_url + "/verify-email", headers=headers, allow_redirects=False, timeout=30,
        data={"csrf_token": match.group(1), "email": email, "code": code},
    )
    return response.status_code
