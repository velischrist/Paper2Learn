"""Pinned source cache and local learning-session preparation for the optional study.

No model is called directly here. Creating/retrying a real Paper2Learn session asks
its backend to generate the initial guide, using the existing budget guard.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import sys
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

HERE = Path(__file__).resolve().parent
DEFAULT_CACHE = HERE / "paper-cache"
MAX_PDF_BYTES = 20 * 1024 * 1024
SOURCES = {
    "attention": {"url": "https://arxiv.org/pdf/1706.03762v7", "filename": "attention-1706.03762v7.pdf",
                  "sha256": "bdfaa68d8984f0dc02beaca527b76f207d99b666d31d1da728ee0728182df697"},
    "resnet": {"url": "https://arxiv.org/pdf/1512.03385v1", "filename": "resnet-1512.03385v1.pdf",
               "sha256": "1e0651b6810ecba34a3dbc5b5b0209226f889004607c1f203540a48d64e5a93a"},
}


class PreparationError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise PreparationError("The local learning service redirected the request. Check its address.")


def local_base(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
            or not parsed.port or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in ("", "/")):
        raise PreparationError("Learning services must use a local http address with an explicit port.")
    return url.rstrip("/")


def verified_pdf(paper_id, cache_dir=DEFAULT_CACHE):
    source = SOURCES.get(paper_id)
    if source is None:
        raise PreparationError(f"No pinned source is configured for paper '{paper_id}'.")
    path = Path(cache_dir) / source["filename"]
    try:
        if path.stat().st_size > MAX_PDF_BYTES:
            raise PreparationError("The cached PDF is larger than the allowed upload size.")
        data = path.read_bytes()
    except FileNotFoundError:
        raise PreparationError("A study PDF is missing. Restart ./human_study/study.sh to prepare the paper cache.") from None
    if not data.startswith(b"%PDF-") or hashlib.sha256(data).hexdigest() != source["sha256"]:
        raise PreparationError("A cached paper did not match the pinned study source. Remove that cached PDF and restart ./human_study/study.sh.")
    return path, data


def prepare_papers(cache_dir=DEFAULT_CACHE):
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    for paper_id, source in SOURCES.items():
        target = cache / source["filename"]
        if target.exists():
            verified_pdf(paper_id, cache)
            print(f"Ready: {source['filename']}", flush=True)
            continue
        request = Request(source["url"], headers={"User-Agent": "Paper2Learn-study/1.0"})
        with build_opener().open(request, timeout=90) as response:
            data = response.read(MAX_PDF_BYTES + 1)
        if (len(data) > MAX_PDF_BYTES or not data.startswith(b"%PDF-")
                or hashlib.sha256(data).hexdigest() != source["sha256"]):
            raise PreparationError(f"Downloaded {paper_id} did not match the pinned PDF. No cached paper was replaced.")
        temporary = cache / (source["filename"] + "." + secrets.token_hex(6) + ".tmp")
        try:
            temporary.write_bytes(data)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        print(f"Ready: {source['filename']}", flush=True)


def learner_background(background):
    fields = {"computer_science": "Computer science / AI", "nontechnical": "No technical background", "other": "Another background"}
    experience = {0: "None", 1: "Introductory exposure", 2: "Coursework or regular use", 3: "Advanced study or work"}
    frequency = {0: "Never", 1: "Occasionally", 2: "Weekly", 3: "Daily or almost daily"}
    descriptions = []
    field = background.get("field")
    if field:
        descriptions.append("Background: " + fields.get(field, field))
    for key, label, values in (("cs_experience", "Computer science / AI experience", experience),
                                ("ai_frequency", "Use of AI tools for learning", frequency)):
        if background.get(key) in values:
            descriptions.append(label + ": " + values[background[key]])
    return ". ".join(descriptions)


def request_json(url, method="GET", data=None, content_type="application/json", timeout=30):
    headers = {"Content-Type": content_type}
    if os.environ.get("PAPER2LEARN_STUDY_CONTROL_TOKEN"):
        headers["X-Paper2Learn-Study-Control"] = os.environ["PAPER2LEARN_STUDY_CONTROL_TOKEN"]
    request = Request(url, data=data, method=method, headers=headers)
    # Local services must never receive proxy credentials or redirect uploads elsewhere.
    with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=timeout) as response:
        result = json.load(response)
    if not isinstance(result, dict):
        raise PreparationError("The learning service returned an unexpected response.")
    return result


def upload_pdf(base, condition, filename, data, background):
    boundary = "p2lstudy" + secrets.token_hex(16)
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"background\"\r\n\r\n{background}\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
            "Content-Type: application/pdf\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
    path = "/api/sessions" if condition == "baseline" else "/sessions"
    return request_json(base + path, "POST", body, f"multipart/form-data; boundary={boundary}")


class Preparation:
    """Durable per-paper mapping; browser reloads never create extra model requests."""
    def __init__(self, study, backend_url, cache_dir=DEFAULT_CACHE):
        self.study = study
        self.server_module = sys.modules[type(study).__module__]
        self.backend_url = local_base(backend_url)
        self.cache_dir = Path(cache_dir)
        self.lock = threading.RLock()
        for condition in ("baseline", "paper2learn"):
            local_base(study.config["conditions"][condition]["base_url"])
        for paper in study.config["papers"]:
            if paper["id"] not in SOURCES:
                raise PreparationError(f"Automatic preparation has no pinned source for {paper['id']}.")
            expected = SOURCES[paper["id"]]["url"].rsplit("v", 1)[0]
            if paper["source_url"] not in (expected, SOURCES[paper["id"]]["url"]):
                raise PreparationError("The configured paper source does not match the pinned automatic-preparation source.")
        with study.connect() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS preparations (token TEXT NOT NULL, paper_index INTEGER NOT NULL, record TEXT NOT NULL, PRIMARY KEY(token, paper_index))")
            # An interrupted POST may already have created a paid session. Never repeat it silently.
            for token, index, raw in conn.execute("SELECT token,paper_index,record FROM preparations").fetchall():
                record = json.loads(raw)
                if record.get("status") == "creating":
                    record.update(status="error", can_retry=False, message="Preparation was interrupted while uploading. Ask the person who invited you to recover the existing learning session before retrying.")
                    conn.execute("UPDATE preparations SET record=? WHERE token=? AND paper_index=?", (json.dumps(record), token, index))

    def state(self, token, revision=None):
        StudyError = self.server_module.StudyError
        with self.study.connect() as conn:
            state = self.study.load(conn, token)
        if state["stage"] != "ready":
            raise StudyError("Learning preparation is available only after this paper's prequiz.", 409, self.study.public_state(state))
        if revision is not None and (type(revision) is not int or revision != state["revision"]):
            raise StudyError("This step changed in another tab. The latest step has been restored.", 409, self.study.public_state(state))
        return state

    def read(self, token, index):
        with self.study.connect() as conn:
            row = conn.execute("SELECT record FROM preparations WHERE token=? AND paper_index=?", (token, index)).fetchone()
        return json.loads(row[0]) if row else None

    def save(self, token, index, record):
        with self.study.connect() as conn:
            conn.execute("INSERT INTO preparations VALUES (?,?,?) ON CONFLICT(token,paper_index) DO UPDATE SET record=excluded.record", (token, index, json.dumps(record)))

    def public(self, record):
        if not record:
            return {"status": "idle", "message": "Your learning page will be prepared after the prequiz.", "can_retry": False}
        result = {"status": "preparing" if record["status"] == "creating" else record["status"],
                  "message": record.get("message", "Preparing your learning page. Your timer has not started."),
                  "can_retry": record.get("can_retry", False)}
        if record["status"] == "ready":
            result["app_url"] = record["app_url"]
        return result

    def start(self, payload):
        StudyError, object_value = self.server_module.StudyError, self.server_module.object_value
        object_value(payload, "Request")
        if type(payload.get("revision")) is not int:
            raise StudyError("A current study revision is required.")
        if type(payload.get("retry", False)) is not bool:
            raise StudyError("Retry must be true or false.")
        with self.lock:
            state = self.state(payload.get("token"), payload["revision"])
            token, index = state["token"], state["paper_index"]
            record = self.read(token, index)
            if record and not (payload.get("retry") and record["status"] == "error" and record.get("can_retry")):
                return self.public(record)
            condition = state["order"][index]["condition"]
            if record is None:
                paper_id = state["order"][index]["paper_id"]
                record = {"paper_id": paper_id, "condition": condition, "source": SOURCES[paper_id], "created_at": self.study.clock()}
            record.update(status="creating", can_retry=False, message="Preparing your learning page. Your timer has not started.")
            self.save(token, index, record)
            threading.Thread(target=self.work, args=(state, record.copy()), daemon=True).start()
            return self.public(record)

    def base(self, condition):
        return self.backend_url if condition == "paper2learn" else local_base(self.study.config["conditions"]["baseline"]["base_url"])

    def bind_access(self, state, record):
        if not self.study.config.get("enforce_learning_deadline"):
            return
        backend = HERE.parent / "backend"
        if str(backend) not in sys.path:
            sys.path.insert(0, str(backend))
        from app.study_access import bind_session
        bind_session(record["condition"], record["app_session_id"],
                     study_db=self.study.db, token=state["token"], paper_index=state["paper_index"],
                     return_url=self.study.base_url)

    def check_mode(self, condition):
        configuration = request_json(self.base(condition) + ("/budget" if condition == "paper2learn" else "/api/config"), timeout=5)
        if type(configuration.get("mock")) is not bool or configuration["mock"] != self.study.demo:
            raise PreparationError("The learning app mode does not match this study. Restart all services with ./human_study/study.sh (real study) or ./human_study/study.sh --mock (practice).")

    def update_from_app(self, record, app):
        if app.get("mock") is not self.study.demo:
            raise PreparationError("The linked learning session has the wrong real/practice mode.")
        if app.get("id") != record["app_session_id"]:
            raise PreparationError("The learning service returned a different session.")
        status = "ready" if record["condition"] == "baseline" else app.get("status")
        if status == "ready":
            record.update(status="ready", can_retry=False, message="Your learning page is ready. Open it, then start your ten minutes.")
        elif status in ("failed", "interrupted"):
            record.update(status="error", can_retry=True, message="The learning page could not finish preparing. You can retry preparation; the ten-minute timer has not started.")
        elif status == "preparing":
            record.update(status="preparing", can_retry=False, message="Preparing your learning page. Your timer has not started.")
        else:
            raise PreparationError("The learning service returned an unexpected preparation status.")

    def work(self, state, record):
        token, index = state["token"], state["paper_index"]
        condition = record["condition"]
        sent = False
        try:
            self.check_mode(condition)
            if record.get("app_session_id"):
                # Explicit retry reuses the original session and its existing budget history.
                sent = True
                app = request_json(self.base(condition) + "/sessions/" + record["app_session_id"] + "/retry", "POST", b"{}")
            else:
                path, data = verified_pdf(record["paper_id"], self.cache_dir)
                # If the participant stopped while prerequisites were checked, make no new request.
                self.state(token, state["revision"])
                sent = True
                app = upload_pdf(self.base(condition), condition, path.name, data, learner_background(state["background"]))
                session_id = app.get("id")
                if not isinstance(session_id, str) or not re.fullmatch(r"[a-f0-9]{32}", session_id):
                    raise PreparationError("The learning service did not return a valid session identifier.")
                record.update(app_session_id=session_id, app_url=local_base(self.study.config["conditions"][condition]["base_url"]) + "/?session=" + session_id)
                # Persist the ID before inspecting guide state so all future requests reuse it.
                self.save(token, index, record)
            self.bind_access(state, record)
            self.update_from_app(record, app)
        except Exception as exc:
            # Do not echo backend/model messages: those can contain private inputs or credentials.
            known_rejection = isinstance(exc, HTTPError) and 400 <= exc.code < 500
            retry = not sent or known_rejection or bool(record.get("app_session_id"))
            message = str(exc) if isinstance(exc, PreparationError) else "The learning service is unavailable. Keep the launcher running and retry preparation."
            if sent and not record.get("app_session_id") and not known_rejection:
                retry = False
                message = "The upload response was interrupted. A learning session may already exist. Ask the person who invited you to recover it before trying again."
            record.update(status="error", can_retry=retry, message=message)
        with self.lock:
            self.save(token, index, record)

    def get(self, token):
        with self.lock:
            state = self.state(token)
            index = state["paper_index"]
            record = self.read(token, index)
            if record and record.get("app_session_id") and record["status"] in ("preparing", "ready", "error"):
                self.bind_access(state, record)
                path = ("/api/sessions/" if record["condition"] == "baseline" else "/sessions/") + record["app_session_id"]
                try:
                    app = request_json(self.base(record["condition"]) + path, timeout=5)
                    self.update_from_app(record, app)
                    self.save(token, index, record)
                except (OSError, ValueError, PreparationError) as exc:
                    return {"status": "error", "can_retry": False, "message": "Cannot reach the learning page. Keep the launcher running, then choose Check again."}
            return self.public(record)

    def require_ready(self, state, app_url):
        StudyError = self.server_module.StudyError
        record = self.read(state["token"], state["paper_index"])
        if not record or record["status"] != "ready" or record.get("app_url") != app_url:
            raise StudyError("Wait for your assigned learning page to finish preparing, then use its Open learning page button.", 409)
        self.bind_access(state, record)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare-papers"])
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    args = parser.parse_args()
    try:
        prepare_papers(args.cache_dir)
    except (OSError, ValueError, PreparationError) as exc:
        parser.exit(1, f"Could not prepare study papers: {exc}\n")


if __name__ == "__main__":
    main()
