#!/usr/bin/env python3
"""Local human-pilot runner. Assessment responses are never sent to a model.

Run ``python3 evaluation/human/server.py --help`` for the facilitator commands.
The participant flow hides answer keys and scores. Self-serve preparation is optional.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import secrets
import sqlite3
import statistics
import subprocess
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


HERE = Path(__file__).resolve().parent
RATINGS = ("confidence", "clarity", "ease", "enjoyment", "reuse", "background_fit")
FEATURES = ("guide", "chat", "glossary", "visuals", "practice_quiz", "equation", "picture", "primer", "linkup", "paper")
CONDITIONS = ("baseline", "paper2learn")
STAGES = ("paper_intro", "pre", "ready", "learning", "learning_notes", "post", "application", "survey")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
MAX_BODY = 65536


class StudyError(Exception):
    def __init__(self, message, status=400, state=None):
        super().__init__(message)
        self.status = status
        self.state = state


def now():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@contextmanager
def database(path):
    conn = sqlite3.connect(path, timeout=10)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def runtime_metadata():
    metadata = {"python": sys.version.split()[0]}
    try:
        metadata["app_git_revision"] = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=HERE, stderr=subprocess.DEVNULL, text=True).strip()
        metadata["app_git_worktree_dirty"] = bool(subprocess.check_output(
            ["git", "status", "--porcelain"], cwd=HERE, stderr=subprocess.DEVNULL, text=True).strip())
    except (OSError, subprocess.CalledProcessError):
        metadata["app_git_revision"] = None
        metadata["app_git_worktree_dirty"] = None
    return metadata


def object_value(value, label):
    if not isinstance(value, dict):
        raise StudyError(f"{label} must be an object.")
    return value


def text_value(value, label, limit=2000):
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > limit:
        raise StudyError(f"{label} must be text of at most {limit} characters.")
    return value.strip()


def rating(value, label, low=1, high=5):
    if value is None:
        return None
    if type(value) is not int or not low <= value <= high:
        raise StudyError(f"{label} must be {low}–{high}, or skipped.")
    return value


def choice(value, label, choices):
    if value is not None and value not in choices:
        raise StudyError(f"Invalid {label}.")
    return value


def local_origin(url):
    """Treat localhost spellings equivalently when checking assigned local apps."""
    parsed = urlsplit(url)
    if (parsed.scheme not in ("http", "https") or parsed.hostname not in LOCAL_HOSTS
            or parsed.port is None or parsed.username or parsed.password):
        raise ValueError("Not a local app URL")
    return f"{parsed.scheme}://localhost:{parsed.port}"


def validate_config(config):
    object_value(config, "Study configuration")
    for field in ("title", "version"):
        if not isinstance(config.get(field), str) or not config[field].strip():
            raise StudyError(f"Study configuration requires {field}.")
    seconds = config.get("learning_seconds")
    if type(seconds) is not int or not 1 <= seconds <= 3600:
        raise StudyError("learning_seconds must be an integer from 1 to 3600.")
    for field in ("require_complete_quizzes", "require_ratings", "require_final_preference", "enforce_learning_deadline"):
        if field in config and type(config[field]) is not bool:
            raise StudyError(f"{field} must be true or false.")
    papers = config.get("papers")
    if not isinstance(papers, list) or len(papers) != 2:
        raise StudyError("This pilot requires exactly two papers.")
    ids, application_counts = [], []
    for paper in papers:
        object_value(paper, "Paper")
        for field in ("id", "title", "source_url"):
            if not isinstance(paper.get(field), str) or not paper[field].strip():
                raise StudyError(f"Each paper requires {field}.")
        if paper["id"] in ids:
            raise StudyError("Paper IDs must be unique.")
        ids.append(paper["id"])
        if type(paper.get("reviewed")) is not bool:
            raise StudyError("Each paper requires reviewed: true or false.")
        questions = paper.get("questions")
        if not isinstance(questions, list) or len(questions) != 4:
            raise StudyError("Each paper needs four held-out questions.")
        application = paper.get("application_questions", [])
        if (not isinstance(application, list)
                or ("application_questions" in paper and not 1 <= len(application) <= 8)):
            raise StudyError("When provided, each paper needs 1–8 post-only application questions.")
        application_counts.append(len(application))
        question_ids = set()
        for q in questions + application:
            object_value(q, "Question")
            for field in ("id", "concept", "prompt", "source_note"):
                if not isinstance(q.get(field), str) or not q[field].strip():
                    raise StudyError(f"Each question requires {field}.")
            if q["id"] in question_ids:
                raise StudyError("Question IDs must be unique within a paper.")
            question_ids.add(q["id"])
            options = q.get("options")
            if not isinstance(options, list) or not 2 <= len(options) <= 8:
                raise StudyError("Questions need two to eight answer options.")
            option_ids = set()
            for option in options:
                object_value(option, "Option")
                if (not isinstance(option.get("id"), str) or not option["id"]
                        or option["id"] == "dont_know" or option["id"] in option_ids
                        or not isinstance(option.get("text"), str) or not option["text"].strip()):
                    raise StudyError("Answer options need unique IDs and text; dont_know is reserved.")
                option_ids.add(option["id"])
            if not isinstance(q.get("answer"), str) or q["answer"] not in option_ids:
                raise StudyError(f"Question {q['id']} needs a valid answer key.")
    if len(set(application_counts)) != 1:
        raise StudyError("Both papers must have the same number of post-only application questions.")
    conditions = object_value(config.get("conditions"), "Conditions")
    if set(conditions) != set(CONDITIONS):
        raise StudyError("Define baseline and paper2learn conditions.")
    for condition in conditions.values():
        object_value(condition, "Condition")
        if not isinstance(condition.get("label"), str) or not condition["label"].strip():
            raise StudyError("Every condition requires a label.")
        if condition.get("base_url") is not None:
            try:
                local_origin(condition["base_url"])
            except (ValueError, TypeError, AttributeError):
                raise StudyError("Condition base_url must be a local app URL with a port.") from None
    assignments = config.get("assignments")
    if not isinstance(assignments, dict) or not assignments:
        raise StudyError("Participant assignments are required.")
    for participant, order in assignments.items():
        if (not isinstance(participant, str) or not participant or len(participant) > 40
                or not isinstance(order, list) or len(order) != 2
                or any(not isinstance(x, dict) or not isinstance(x.get("paper_id"), str)
                       or not isinstance(x.get("condition"), str) for x in order)
                or sorted(x["paper_id"] for x in order) != sorted(ids)
                or sorted(x["condition"] for x in order) != sorted(CONDITIONS)):
            raise StudyError("Assign each participant both papers and both conditions exactly once using paper_id and condition.")
    return config


def configure_participants(config, count):
    """Generate a stable prefix of four paper/condition sequences without mutation."""
    if type(count) is not int or not 1 <= count <= 100:
        raise StudyError("Participant count must be an integer from 1 to 100.")
    result = json.loads(canonical(config))
    first, second = (paper["id"] for paper in result["papers"])
    sequences = (
        ((first, "baseline"), (second, "paper2learn")),
        ((first, "paper2learn"), (second, "baseline")),
        ((second, "baseline"), (first, "paper2learn")),
        ((second, "paper2learn"), (first, "baseline")),
    )
    result["assignments"] = {
        f"P{index + 1:02d}": [{"paper_id": paper, "condition": condition}
                              for paper, condition in sequences[index % 4]]
        for index in range(count)
    }
    return validate_config(result)


def assignment_extension(previous, current):
    """Only append participants; freeze questions, app conditions, and old plans."""
    previous_rest = {key: value for key, value in previous.items() if key != "assignments"}
    current_rest = {key: value for key, value in current.items() if key != "assignments"}
    old, new = previous["assignments"], current["assignments"]
    return (previous_rest == current_rest and set(old) < set(new)
            and all(new[participant] == order for participant, order in old.items()))


def allocation_balance(config, assignments=None):
    """Describe the actual schedule, including incomplete four-sequence cycles."""
    assignments = config["assignments"] if assignments is None else assignments
    paper_ids = [paper["id"] for paper in config["papers"]]
    paper_condition = {paper: {condition: 0 for condition in CONDITIONS} for paper in paper_ids}
    paper_first = {paper: 0 for paper in paper_ids}
    condition_first = {condition: 0 for condition in CONDITIONS}
    sequence_counts = {f"{paper}/{condition}": 0 for paper in paper_ids for condition in CONDITIONS}
    for order in assignments.values():
        paper_first[order[0]["paper_id"]] += 1
        condition_first[order[0]["condition"]] += 1
        sequence_counts[f"{order[0]['paper_id']}/{order[0]['condition']}"] += 1
        for assignment in order:
            paper_condition[assignment["paper_id"]][assignment["condition"]] += 1
    balanced = {
        "within_each_paper": all(len(set(counts.values())) == 1 for counts in paper_condition.values()),
        "paper_first": len(set(paper_first.values())) == 1,
        "condition_first": len(set(condition_first.values())) == 1,
        "four_sequences": len(set(sequence_counts.values())) == 1,
    }
    return {"participants": len(assignments), "paper_condition": paper_condition,
            "paper_first": paper_first, "condition_first": condition_first,
            "sequence_counts": sequence_counts, "balanced": balanced,
            "fully_balanced": all(balanced.values())}


def print_allocation(config):
    allocation = allocation_balance(config)
    print(f"Allocation: {allocation['participants']} participants; first paper {allocation['paper_first']}; first condition {allocation['condition_first']}.")
    print(f"Paper × condition counts: {allocation['paper_condition']}")
    if not allocation["fully_balanced"]:
        print("Allocation is not balanced across all four sequences. Multiples of four balance both paper and condition order; report the actual counts for other totals.")


def assessment_questions(paper, stage):
    return paper.get("application_questions", []) if stage == "application" else paper["questions"]


def public_paper(paper, stage=None):
    public = {key: paper[key] for key in ("id", "title", "source_url", "domain") if key in paper}
    if stage in ("pre", "post", "application"):
        public["questions"] = [
            {key: q[key] for key in ("id", "concept", "prompt", "options")}
            for q in assessment_questions(paper, stage)
        ]
    return public


class Study:
    def __init__(self, config, data_dir, demo=False, clock=now, *, self_serve=False,
                 backend_url="http://127.0.0.1:8000", paper_cache=None,
                 baseline_data_dir=None, backend_data_dir=None):
        self.config = validate_config(config)
        self.demo = demo
        self.self_serve = self_serve
        self.base_url = "http://127.0.0.1:8766"
        self.baseline_data_dir = Path(baseline_data_dir) if baseline_data_dir else None
        self.backend_data_dir = Path(backend_data_dir) if backend_data_dir else None
        self.clock = clock
        self.runtime = runtime_metadata()
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db = self.data_dir / "study.sqlite3"
        self.config_hash = hashlib.sha256(canonical(config).encode()).hexdigest()
        with self.connect() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, participant_id TEXT UNIQUE NOT NULL, state TEXT NOT NULL, config TEXT NOT NULL)")
            metadata = dict(conn.execute("SELECT key, value FROM metadata"))
            previous_session = conn.execute("SELECT config FROM sessions LIMIT 1").fetchone()
            if previous_session:
                if metadata.get("demo") != str(demo):
                    raise StudyError("This data folder belongs to a different mode. Use a separate data folder for demo and real responses.")
                if metadata.get("config_hash") != self.config_hash:
                    previous_config = json.loads(metadata.get("planned_config", previous_session[0]))
                    if not assignment_extension(previous_config, config):
                        raise StudyError("This data folder already contains responses. Only an assignment-only extension retaining every planned participant is allowed. Use a new folder for shrinking, reassignment, question, version, or other configuration changes.")
            # This public identifier scopes browser resume state to this database.
            # It is unrelated to credentials and survives restarts/plan expansion.
            conn.execute("INSERT OR IGNORE INTO metadata VALUES ('storage_id', ?)", (secrets.token_hex(16),))
            self.storage_id = conn.execute("SELECT value FROM metadata WHERE key='storage_id'").fetchone()[0]
            for key, value in (("config_hash", self.config_hash), ("demo", str(demo)), ("planned_config", canonical(config))):
                conn.execute("INSERT INTO metadata VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

        self.preparation = None
        if self_serve:
            from learning import Preparation, PreparationError, DEFAULT_CACHE
            try:
                self.preparation = Preparation(self, backend_url, paper_cache or DEFAULT_CACHE)
            except (PreparationError, KeyError, ValueError) as exc:
                raise StudyError(str(exc)) from None

    def connect(self):
        return database(self.db)

    @property
    def ready(self):
        return all(p["reviewed"] for p in self.config["papers"])

    def public_config(self):
        return {
            "title": self.config["title"], "version": self.config["version"],
            "demo": self.demo, "ready": self.ready, "self_serve": self.self_serve,
            "storage_id": self.storage_id,
            "participants": list(self.config["assignments"]),
            "assignments": self.config["assignments"],
            "conditions": {key: {field: value[field] for field in ("label", "description", "base_url") if field in value}
                           for key, value in self.config["conditions"].items()},
            "papers": [public_paper(p) for p in self.config["papers"]],
            "learning_seconds": self.config["learning_seconds"],
            **{field: self.config.get(field, False) for field in
               ("require_complete_quizzes", "require_ratings", "require_final_preference", "enforce_learning_deadline")},
            "allocation_balance": allocation_balance(self.config),
        }

    def paper(self, state):
        paper_id = state["order"][state["paper_index"]]["paper_id"]
        return next(p for p in self.config["papers"] if p["id"] == paper_id)

    def public_state(self, state):
        current = state["papers"][state["paper_index"]]
        learning = current.get("learning", {})
        return {
            "token": state["token"], "revision": state["revision"],
            "stage": state["stage"], "participant_id": state["participant_id"],
            "paper_index": state["paper_index"], "paper_count": len(state["order"]),
            "total_papers": len(state["order"]),
            "paper": public_paper(self.paper(state), state["stage"]),
            "condition": current["condition"],
            "condition_label": self.config["conditions"][current["condition"]]["label"],
            "learning_started_at": learning.get("started_at"),
            "learning_deadline": (datetime.fromisoformat(learning["started_at"]) + timedelta(seconds=self.config["learning_seconds"])).isoformat() if learning.get("started_at") else None,
            "server_now": self.clock(),
            "learning_seconds": self.config["learning_seconds"],
            "app_url": current.get("ready", {}).get("response", {}).get("app_url", ""),
            "demo": self.demo,
            "completed_papers": sum("survey" in p for p in state["papers"]),
        }

    def load(self, conn, token):
        if not isinstance(token, str) or len(token) > 200:
            raise StudyError("Session not found.", 404)
        row = conn.execute("SELECT state FROM sessions WHERE token=?", (token,)).fetchone()
        if not row:
            raise StudyError("Session not found. Use this browser's saved session or ask the facilitator.", 404)
        return json.loads(row[0])

    def get(self, token):
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            state = self.load(conn, token)
            self.expire_learning(conn, state)
            return self.public_state(state)

    def expire_learning(self, conn, state):
        """Finalize the fixed learning window even if the browser slept or closed."""
        if not self.config.get("enforce_learning_deadline") or state["stage"] != "learning":
            return False
        stamp = self.clock()
        current = state["papers"][state["paper_index"]]
        started = current["learning"]["started_at"]
        deadline = datetime.fromisoformat(started) + timedelta(seconds=self.config["learning_seconds"])
        if datetime.fromisoformat(stamp) < deadline:
            return False
        current["learning"] = {"started_at": started, "ended_at": deadline.isoformat(),
                               "submitted_at": stamp, "elapsed_seconds": self.config["learning_seconds"],
                               "ended_early": False, "timed_out": True,
                               "response": {"early_reason": "", "interruptions": ""}}
        state["stage"] = "learning_notes"
        state["revision"] += 1
        state["updated_at"] = stamp
        conn.execute("UPDATE sessions SET state=? WHERE token=?", (canonical(state), state["token"]))
        return True

    def prepare(self, payload):
        if not self.preparation:
            raise StudyError("Automatic learning preparation is not enabled.", 404)
        return self.preparation.start(payload)

    def preparation_status(self, token):
        if not self.preparation:
            raise StudyError("Automatic learning preparation is not enabled.", 404)
        return self.preparation.get(token)

    def start(self, payload):
        object_value(payload, "Request")
        participant = payload.get("participant_id")
        if not isinstance(participant, str) or participant not in self.config["assignments"]:
            raise StudyError("Choose an assigned participant code.")
        if payload.get("consent") is not True:
            raise StudyError("Participation agreement is required to begin.")
        if type(payload.get("quote_permission", False)) is not bool:
            raise StudyError("Quote permission must be true or false.")
        background = object_value(payload.get("background", {}), "Background")
        clean_background = {"field": text_value(background.get("field"), "Field", 200)}
        clean_background.update({key: rating(background.get(key), key, 0, 3)
                                 for key in ("cs_experience", "ai_frequency")})
        stamp = self.clock()
        state = {
            "token": secrets.token_urlsafe(32), "revision": 0,
            "participant_id": participant, "stage": "paper_intro", "paper_index": 0,
            "order": self.config["assignments"][participant], "demo": self.demo,
            "config_hash": self.config_hash, "created_at": stamp, "updated_at": stamp,
            "runtime": self.runtime,
            "consent": True, "quote_permission": payload.get("quote_permission", False),
            "background": clean_background,
            "papers": [dict(assignment) for assignment in self.config["assignments"][participant]],
        }
        try:
            with self.connect() as conn:
                conn.execute("INSERT INTO sessions VALUES (?, ?, ?, ?)",
                             (state["token"], participant, canonical(state), canonical(self.config)))
        except sqlite3.IntegrityError:
            raise StudyError("That participant code already has a session. Resume it in the original browser; do not overwrite it.", 409) from None
        return self.public_state(state)

    def clean_response(self, state, response):
        response = object_value(response, "Response")
        stage = state["stage"]
        if stage == "paper_intro":
            return {
                "prior_familiarity": rating(response.get("prior_familiarity"), "Prior familiarity", 0, 4),
                "read_before": choice(response.get("read_before"), "prior reading", ("yes", "no", "unsure")),
                "confidence": rating(response.get("confidence"), "Confidence"),
            }
        if stage in ("pre", "post", "application"):
            answers = object_value(response.get("answers", {}), "Answers")
            questions = assessment_questions(self.paper(state), stage)
            if set(answers) - {q["id"] for q in questions}:
                raise StudyError("An answer refers to a question outside this assessment.")
            clean = {}
            for q in questions:
                valid = [o["id"] for o in q["options"]] + ["dont_know"]
                clean[q["id"]] = choice(answers.get(q["id"]), "quiz answer", valid)
            if self.config.get("require_complete_quizzes") and any(answer is None for answer in clean.values()):
                raise StudyError("Answer every quiz question before continuing. Choose ‘I don’t know’ when you are unsure.")
            return {"answers": clean}
        if stage == "ready":
            app_url = text_value(response.get("app_url"), "Paper2Learn session URL")
            try:
                url = urlsplit(app_url)
                session = parse_qs(url.query).get("session", [""])[0]
                origin = local_origin(app_url)
                valid = bool(session) and len(session) <= 200
            except ValueError:
                valid = False
            if not valid:
                raise StudyError("Paste the assigned local learning-app session URL, including its port and ?session= value.")
            condition = self.config["conditions"][state["order"][state["paper_index"]]["condition"]]
            if condition.get("base_url") and origin != local_origin(condition["base_url"]):
                raise StudyError(f"This block uses {condition['label']}. Use a session URL from {condition['base_url']}.")
            if self.preparation:
                self.preparation.require_ready(state, app_url)
            return {"app_url": app_url, "app_session_id": session, "app_origin": origin}
        if stage == "learning":
            return {key: text_value(response.get(key), key) for key in ("early_reason", "interruptions")}
        if stage == "learning_notes":
            return {"interruptions": text_value(response.get("interruptions"), "Interruptions")}
        if stage == "survey":
            allowed_features = ("chat", "paper") if state["order"][state["paper_index"]]["condition"] == "baseline" else FEATURES
            features = response.get("features", [])
            if (not isinstance(features, list) or any(f not in allowed_features for f in features)
                    or len(features) != len(set(features))):
                raise StudyError("Choose only the listed features, once each.")
            result = {key: rating(response.get(key), key) for key in RATINGS}
            if self.config.get("require_ratings") and any(result[key] is None for key in RATINGS):
                raise StudyError("Choose a response for each of the six ratings before continuing. Written comments are optional.")
            result.update({
                "features": features,
                "most_helpful": choice(response.get("most_helpful"), "most helpful feature", allowed_features + ("none",)),
                "confusing": text_value(response.get("confusing"), "Confusing or inaccurate content"),
                "adaptation": text_value(response.get("adaptation"), "Adaptation preference"),
            })
            if result["most_helpful"] not in (None, "none") and result["most_helpful"] not in features:
                raise StudyError("The most helpful feature must also be marked as used.")
            return result
        if stage == "final":
            preferred = choice(response.get("preferred_approach"), "preferred approach", CONDITIONS + ("same", "unsure"))
            if self.config.get("require_final_preference") and preferred is None:
                raise StudyError("Choose a preferred approach, ‘No preference’, or ‘Not sure’ before finishing. Written comments are optional.")
            return {**{key: text_value(response.get(key), key) for key in ("comparison", "improvement")},
                    "preferred_approach": preferred}
        raise StudyError("This session has already ended.", 409)

    def advance(self, payload, stop=False):
        object_value(payload, "Request")
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            state = self.load(conn, payload.get("token"))
            if type(payload.get("revision")) is not int or payload["revision"] != state["revision"]:
                raise StudyError("This step was already saved or changed in another tab. The latest step has been restored.", 409, self.public_state(state))
            if state["stage"] in ("complete", "stopped"):
                raise StudyError("This session has already ended.", 409, self.public_state(state))
            if self.expire_learning(conn, state) and not stop:
                return self.public_state(state)
            stamp = self.clock()
            if stop:
                if state["stage"] == "learning":
                    learning = state["papers"][state["paper_index"]]["learning"]
                    elapsed = max(0, (datetime.fromisoformat(stamp) - datetime.fromisoformat(learning["started_at"])).total_seconds())
                    learning.update({"stopped_at": stamp,
                                     "elapsed_seconds": elapsed,
                                     "ended_early": elapsed < self.config["learning_seconds"],
                                     "response": {"early_reason": "Participant stopped the study.", "interruptions": ""}})
                state["stopped_at_stage"] = state["stage"]
                state["stage"] = "stopped"
                state["stopped_at"] = stamp
            else:
                response = self.clean_response(state, payload.get("response", {}))
                stage = state["stage"]
                current = state["papers"][state["paper_index"]]
                record = {"response": response, "submitted_at": stamp}
                if stage == "ready":
                    # A shared learning session would expose prior participants' chats.
                    for (raw,) in conn.execute("SELECT state FROM sessions"):
                        previous = json.loads(raw)
                        for paper in previous["papers"]:
                            used = paper.get("ready", {}).get("response", {})
                            if (used.get("app_session_id") == response["app_session_id"]
                                    and used.get("app_origin") == response["app_origin"]):
                                raise StudyError("That app session has already been used in this study. Prepare a fresh session in the assigned app for this participant and paper.", 409)
                    current["learning"] = {"started_at": stamp}
                if stage == "learning":
                    started = current["learning"]["started_at"]
                    elapsed = (datetime.fromisoformat(stamp) - datetime.fromisoformat(started)).total_seconds()
                    if elapsed < 0:
                        raise StudyError("The computer clock moved backwards. Ask the facilitator to correct it before continuing.")
                    early = elapsed < self.config["learning_seconds"]
                    if early and not response["early_reason"]:
                        raise StudyError("The learning period is not finished. To stop early, record a reason.")
                    record.update({"started_at": started, "ended_at": stamp, "elapsed_seconds": round(elapsed, 3), "ended_early": early})
                if stage == "final":
                    state["final"] = record
                    state["stage"] = "complete"
                    state["completed_at"] = stamp
                else:
                    current[stage] = record
                    if stage == "survey":
                        if state["paper_index"] + 1 < len(state["order"]):
                            state["paper_index"] += 1
                            state["stage"] = "paper_intro"
                        else:
                            state["stage"] = "final"
                    else:
                        state["stage"] = STAGES[STAGES.index(stage) + 1]
                        if state["stage"] == "application" and not self.paper(state).get("application_questions"):
                            state["stage"] = "survey"
            state["revision"] += 1
            state["updated_at"] = stamp
            conn.execute("UPDATE sessions SET state=? WHERE token=?", (canonical(state), state["token"]))
        return self.public_state(state)


def quiz_score(record, paper, stage="post"):
    questions = assessment_questions(paper, stage)
    if not record or not questions:
        return {"correct": None, "answered": 0, "total": len(questions), "score": None, "items": []}
    answers = record["response"]["answers"]
    items = [{"question_id": q["id"], "concept": q["concept"],
              "response": answers.get(q["id"]), "answer": q["answer"],
              "correct": None if answers.get(q["id"]) is None else answers[q["id"]] == q["answer"]}
             for q in questions]
    answered = sum(item["response"] is not None for item in items)
    correct = sum(item["correct"] is True for item in items)
    return {"correct": correct, "answered": answered, "total": len(items),
            "score": correct if answered == len(items) else None, "items": items}


def descriptives(values):
    values = [x for x in values if x is not None]
    return {"n": len(values), "mean": statistics.mean(values) if values else None,
            "median": statistics.median(values) if values else None,
            "min": min(values) if values else None, "max": max(values) if values else None}


def group_summary(group):
    paired = [r for r in group if r["gain_points"] is not None]
    return {
        "n_participants": len(group),
        "paired_scores": [{key: r[key] for key in ("participant_id", "condition", "pre_score", "post_score", "gain_points")} for r in paired],
        "gain_points": descriptives(r["gain_points"] for r in paired),
        "application_score": descriptives(r["application_score"] for r in group),
        "application_scores": [{key: r[key] for key in ("participant_id", "condition", "application_score", "application_correct", "application_answered", "application_total")}
                               for r in group if r["application_total"]],
        "ratings": {key: {**descriptives(r[key] for r in group),
                          "counts": {str(value): sum(r[key] == value for r in group) for value in range(1, 6)}}
                    for key in RATINGS},
        "learning_seconds": descriptives(r["learning_seconds"] for r in group),
    }


def read_paper2learn_export(path):
    """Read only the preference fields needed to link the separate app export."""
    if path is None:
        return {}, None
    path = Path(path)
    contents = path.read_bytes()
    try:
        source = object_value(json.loads(contents), "Paper2Learn export")
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise StudyError("Paper2Learn export must be a JSON file from backend/export_data.py.") from None
    sessions = source.get("sessions")
    if not isinstance(sessions, list):
        raise StudyError("Paper2Learn export requires a sessions list.")
    indexed = {}
    for session in sessions:
        object_value(session, "Paper2Learn session")
        session_id = session.get("session_id")
        if not isinstance(session_id, str) or not session_id or session_id in indexed:
            raise StudyError("Paper2Learn export requires unique, nonempty session_id values.")
        mock = session.get("mock")
        if mock is not None and type(mock) is not bool:
            raise StudyError("Paper2Learn session mock must be a boolean when supplied.")
        preferences = session.get("tools")
        if preferences is not None:
            object_value(preferences, "Paper2Learn tools")
            clean = {}
            for key in ("initial", "final"):
                value = preferences.get(key)
                if (not isinstance(value, list)
                        or any(not isinstance(tool, str) or not tool or len(tool) > 80 for tool in value)
                        or len(value) != len(set(value))):
                    raise StudyError(f"Paper2Learn tools.{key} must be a list of unique tool IDs.")
                clean[key] = value
            theme = preferences.get("theme")
            changes = preferences.get("changes")
            if not isinstance(theme, str) or not theme or len(theme) > 80:
                raise StudyError("Paper2Learn tools.theme must be a nonempty name.")
            if type(changes) is not int or changes < 0:
                raise StudyError("Paper2Learn tools.changes must be a nonnegative integer.")
            preferences = {**clean, "theme": theme, "changes": changes}
        indexed[session_id] = {"mock": mock, "preferences": preferences}
    return indexed, {"filename": path.name, "sha256": hashlib.sha256(contents).hexdigest()}


def export_data(data_dir, output_dir, include_demo=False, paper2learn_export=None):
    db = Path(data_dir) / "study.sqlite3"
    if not db.exists():
        raise StudyError(f"No study database at {db}.")
    with database(db) as conn:
        mode = conn.execute("SELECT value FROM metadata WHERE key='demo'").fetchone()
        demo = bool(mode and mode[0] == "True")
        if demo and not include_demo:
            raise StudyError("This is rehearsal data. Use --include-demo to export it with demo labels; never report it as participant results.")
        stored = conn.execute("SELECT state, config FROM sessions ORDER BY participant_id").fetchall()
        plan_row = conn.execute("SELECT value FROM metadata WHERE key='planned_config'").fetchone()
        planned_config = json.loads(plan_row[0]) if plan_row else (json.loads(stored[0][1]) if stored else None)
    app_sessions, app_source = read_paper2learn_export(paper2learn_export)
    linked_ids, unmatched_ids, unavailable_ids = set(), set(), set()
    matched_blocks = 0
    runs, rows = [], []
    paper_groups = {}
    for raw, raw_config in stored:
        state, config = json.loads(raw), json.loads(raw_config)
        state.pop("token", None)
        state["config"] = config
        runs.append(state)
        for index, block in enumerate(state["papers"]):
            if index > state["paper_index"]:
                continue
            paper = next(p for p in config["papers"] if p["id"] == block["paper_id"])
            pre, post = (quiz_score(block.get(stage), paper) for stage in ("pre", "post"))
            application = quiz_score(block.get("application"), paper, "application")
            block["assessment_scores"] = {"pre": pre, "post": post, "application": application}
            gain = post["score"] - pre["score"] if pre["score"] is not None and post["score"] is not None else None
            survey = block.get("survey", {}).get("response", {})
            intro = block.get("paper_intro", {}).get("response", {})
            learning = block.get("learning", {})
            app_session_id = block.get("ready", {}).get("response", {}).get("app_session_id")
            preferences = None
            if app_source is not None and block["condition"] == "paper2learn" and app_session_id:
                linked_ids.add(app_session_id)
                app_session = app_sessions.get(app_session_id)
                if app_session is None:
                    unmatched_ids.add(app_session_id)
                else:
                    if not demo and app_session["mock"] is True:
                        raise StudyError("A real study cannot be joined to a mock Paper2Learn session.")
                    preferences = app_session["preferences"]
                    if preferences is None:
                        unavailable_ids.add(app_session_id)
                    else:
                        matched_blocks += 1
            block["paper2learn_preferences"] = preferences
            row = {
                "participant_id": state["participant_id"], "paper_id": paper["id"],
                "paper_title": paper["title"], "paper_order": index + 1,
                "condition": block["condition"],
                "condition_label": config["conditions"][block["condition"]]["label"],
                "baseline_label": config["conditions"]["baseline"]["label"],
                "study_version": config["version"], "config_hash": state["config_hash"],
                "demo": demo, "participant_status": state["stage"],
                "paper_completed": "survey" in block, "quote_permission": state["quote_permission"],
                "field": state["background"]["field"],
                **{key: state["background"].get(key) for key in ("cs_experience", "ai_frequency")},
                **{key: intro.get(key) for key in ("prior_familiarity", "read_before")},
                "pre_confidence": intro.get("confidence"),
                "pre_score": pre["score"], "pre_correct": pre["correct"], "pre_answered": pre["answered"],
                "post_score": post["score"], "post_correct": post["correct"], "post_answered": post["answered"],
                "quiz_total": pre["total"], "gain_points": gain,
                "application_score": application["score"], "application_correct": application["correct"],
                "application_answered": application["answered"], "application_total": application["total"],
                "learning_seconds": learning.get("elapsed_seconds"),
                "target_learning_seconds": config["learning_seconds"],
                "ended_early": learning.get("ended_early"),
                "early_reason": learning.get("response", {}).get("early_reason"),
                "interruptions": block.get("learning_notes", {}).get("response", {}).get(
                    "interruptions", learning.get("response", {}).get("interruptions")),
                "app_session_id": app_session_id,
                "app_origin": block.get("ready", {}).get("response", {}).get("app_origin"),
                "paper2learn_initial_tools": json.dumps(preferences["initial"]) if preferences is not None else None,
                "paper2learn_final_tools": json.dumps(preferences["final"]) if preferences is not None else None,
                "paper2learn_theme": preferences["theme"] if preferences is not None else None,
                "paper2learn_preference_changes": preferences["changes"] if preferences is not None else None,
                **{key: survey.get(key) for key in RATINGS},
                "features": ";".join(survey.get("features", [])),
                "most_helpful": survey.get("most_helpful"),
                "confusing": survey.get("confusing"), "adaptation": survey.get("adaptation"),
            }
            for phase, scores in (("pre", pre), ("post", post), ("application", application)):
                for item in scores["items"]:
                    row[f"{phase}_{item['question_id']}_answer"] = item["response"]
                    row[f"{phase}_{item['question_id']}_correct"] = item["correct"]
            rows.append(row)
            paper_groups.setdefault(paper["id"], []).append(row)
    valid_rows = [r for r in rows if r["gain_points"] is not None]
    summary = {
        "generated_at": now(), "demo": demo,
        "participants_enrolled": len(runs),
        "participants_complete": sum(r["stage"] == "complete" for r in runs),
        "paper_sessions_started": len(rows),
        "paper_sessions_complete": sum(r["paper_completed"] for r in rows),
        "participants_with_paired_scores": len({r["participant_id"] for r in valid_rows}),
        "paper_sessions_with_paired_scores": len(valid_rows),
        "interpretation": "Exploratory within-participant pilot comparing Paper2Learn with a basic paper chatbot. Each participant uses each condition on a different paper; paper, prior knowledge, order, and unequal assignment can explain differences. Paper sessions from the same person are correlated. Identical pre/post questions can cause practice effects. Gain uses only the four repeated questions. Post-only application scores are reported separately; they have no pretest and are not learning gains or a correction for pretest exposure. Report individual contrasts descriptively; no causal, general superiority, retention, or significance claim is supported. Skipped items make a total score and paired gain unavailable; explicit 'dont_know' counts as incorrect. Gain contrasts require both completed paper blocks and complete pre/post assessments; rating contrasts require both ratings. Ratings are custom items, not a validated composite scale.",
        "papers": {}, "by_paper_condition": {}, "participant_contrasts": [],
        "paper2learn_preferences_join": {
            "source": app_source, "matched_paper_sessions": matched_blocks,
            "unmatched_session_ids": sorted(unmatched_ids),
            "preferences_unavailable_session_ids": sorted(unavailable_ids),
            "unreferenced_export_sessions": len(set(app_sessions) - linked_ids) if app_source is not None else None,
            "note": "Optional join by linked Paper2Learn session ID, only for the paper2learn condition. Initial/final tools are available selections, not evidence of use. Preference changes include tool and color edits, not a detailed interaction history. Missing or legacy preferences remain null; unreferenced app sessions are not imported.",
        },
    }
    if planned_config is not None:
        summary["allocation"] = {
            "planned": allocation_balance(planned_config),
            "enrolled": allocation_balance(planned_config, {state["participant_id"]: state["order"] for state in runs}),
            "completed": allocation_balance(planned_config, {state["participant_id"]: state["order"] for state in runs if state["stage"] == "complete"}),
            "note": "Enrolled counts describe assigned sequences, including unfinished sessions. Completed counts include only participants who finished both papers and the final survey.",
        }
    for paper_id, group in paper_groups.items():
        summary["papers"][paper_id] = {
            "title": group[0]["paper_title"], "note": "Combines conditions; use by_paper_condition for the condition breakdown.",
            **group_summary(group),
        }
        summary["by_paper_condition"][paper_id] = {
            condition: group_summary([r for r in group if r["condition"] == condition]) for condition in CONDITIONS
        }
    for state in runs:
        participant_rows = {r["condition"]: r for r in rows if r["participant_id"] == state["participant_id"]}
        baseline, p2l = participant_rows.get("baseline", {}), participant_rows.get("paper2learn", {})
        complete = (baseline.get("paper_completed") and p2l.get("paper_completed")
                    and baseline.get("gain_points") is not None and p2l.get("gain_points") is not None)
        assignments = {a["condition"]: a["paper_id"] for a in state["order"]}
        contrast = {
            "participant_id": state["participant_id"], "participant_status": state["stage"],
            "baseline_paper_id": assignments["baseline"], "paper2learn_paper_id": assignments["paper2learn"],
            "baseline_gain_points": baseline.get("gain_points"), "paper2learn_gain_points": p2l.get("gain_points"),
            "gain_difference_points": p2l["gain_points"] - baseline["gain_points"] if complete else None,
            "rating_differences": {key: p2l[key] - baseline[key]
                                   if p2l.get(key) is not None and baseline.get(key) is not None else None
                                   for key in RATINGS},
            "preferred_approach": state.get("final", {}).get("response", {}).get("preferred_approach"),
        }
        summary["participant_contrasts"].append(contrast)
    summary["contrast_summary"] = {
        "direction": "Paper2Learn minus basic paper chatbot; each uses a different paper.",
        "gain_difference_points": descriptives(r["gain_difference_points"] for r in summary["participant_contrasts"]),
        "rating_differences": {key: descriptives(r["rating_differences"][key] for r in summary["participant_contrasts"])
                               for key in RATINGS},
        "preference_counts": {value: sum(r["preferred_approach"] == value for r in summary["participant_contrasts"])
                              for value in CONDITIONS + ("same", "unsure")},
        "preferences_skipped_or_not_reached": sum(r["preferred_approach"] is None for r in summary["participant_contrasts"]),
    }
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    (output / "raw.json").write_text(json.dumps({"demo": demo, "planned_config": planned_config, "sessions": runs}, indent=2, ensure_ascii=False) + "\n")
    (output / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    headers = list(dict.fromkeys(key for row in rows for key in row)) or ["participant_id", "paper_id", "pre_score", "post_score", "gain_points"]
    with (output / "sessions.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        # Prevent participant text from becoming spreadsheet formulas on open.
        for row in rows:
            writer.writerow({k: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v
                             for k, v in row.items()})
    return summary


def stored_sessions(data_dir):
    db = Path(data_dir) / "study.sqlite3"
    if not db.exists():
        raise StudyError(f"No study database at {db}.")
    with database(db) as conn:
        return [json.loads(row[0]) for row in conn.execute("SELECT state FROM sessions ORDER BY participant_id")]


def delete_participant(data_dir, participant_id, confirmation):
    if not participant_id or confirmation != participant_id:
        raise StudyError("Deletion requires --confirm followed by the same participant code.")
    db = Path(data_dir) / "study.sqlite3"
    if not db.exists():
        raise StudyError(f"No study database at {db}.")
    with database(db) as conn:
        conn.execute("PRAGMA secure_delete=ON")
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='preparations'").fetchone():
            conn.execute("DELETE FROM preparations WHERE token IN (SELECT token FROM sessions WHERE participant_id=?)", (participant_id,))
        deleted = conn.execute("DELETE FROM sessions WHERE participant_id=?", (participant_id,))
        if deleted.rowcount != 1:
            raise StudyError("Participant code not found; nothing was deleted.")


class Handler(BaseHTTPRequestHandler):
    server_version = "Paper2LearnStudy/1"

    def log_message(self, format, *args):
        # Session tokens can appear in request URLs; never put them in logs.
        sys.stderr.write(f"{self.command} {urlsplit(self.path).path}\n")

    def send_bytes(self, body, content_type="application/json; charset=utf-8", status=200, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, payload, status=200):
        self.send_bytes(json.dumps(payload).encode(), status=status)

    def check_request(self):
        host = self.headers.get("Host", "")
        try:
            parsed = urlsplit("//" + host)
            valid = parsed.hostname in LOCAL_HOSTS and parsed.port == self.server.server_port
        except ValueError:
            valid = False
        if not valid:
            raise StudyError("This server accepts local study requests only.", 403)
        origin = self.headers.get("Origin")
        if origin is not None and origin not in {f"http://{host}", f"https://{host}"}:
            raise StudyError("Cross-origin study requests are not allowed.", 403)

    def error(self, exc):
        payload = {"error": str(exc)}
        if exc.state is not None:
            payload["state"] = exc.state
        self.send_json(payload, exc.status)

    def do_GET(self):
        try:
            self.check_request()
            route = urlsplit(self.path)
            if route.path == "/api/config":
                self.send_json(self.server.study.public_config())
            elif route.path == "/api/session":
                self.send_json(self.server.study.get(parse_qs(route.query).get("token", [None])[0]))
            elif route.path == "/api/preparation":
                self.send_json(self.server.study.preparation_status(parse_qs(route.query).get("token", [None])[0]))
            elif route.path in ("/", "/index.html", "/style.css", "/app.js"):
                filename = "index.html" if route.path == "/" else route.path[1:]
                types = {"index.html": "text/html; charset=utf-8", "style.css": "text/css; charset=utf-8", "app.js": "text/javascript; charset=utf-8"}
                file = HERE / filename
                if not file.exists():
                    raise StudyError("Study interface is missing.", 404)
                self.send_bytes(file.read_bytes(), types[filename])
            else:
                raise StudyError("Not found.", 404)
        except StudyError as exc:
            self.error(exc)

    def do_POST(self):
        try:
            self.check_request()
            if self.headers.get_content_type() != "application/json":
                raise StudyError("Send JSON requests only.", 415)
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                raise StudyError("Invalid request length.") from None
            if not 1 <= length <= MAX_BODY:
                raise StudyError("Request is empty or too large.", 413)
            try:
                payload = json.loads(self.rfile.read(length))
            except (json.JSONDecodeError, UnicodeDecodeError):
                raise StudyError("Invalid JSON request.") from None
            route = urlsplit(self.path).path
            if route == "/api/start":
                result = self.server.study.start(payload)
            elif route == "/api/prepare":
                result = self.server.study.prepare(payload)
            elif route == "/api/results":
                from results import build_results_zip
                object_value(payload, "Request")
                try:
                    filename, contents = build_results_zip(self.server.study, payload.get("token"))
                except (OSError, sqlite3.Error, ValueError):
                    raise StudyError("Your results could not be packaged. Your saved responses are kept; try downloading again.", 503) from None
                self.send_bytes(contents, "application/zip", headers={"Content-Disposition": f'attachment; filename="{filename}"'})
                return
            elif route in ("/api/advance", "/api/stop"):
                result = self.server.study.advance(payload, stop=route == "/api/stop")
            else:
                raise StudyError("Not found.", 404)
            self.send_json(result)
        except StudyError as exc:
            self.error(exc)


def make_server(study, port=8766):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.study = study
    study.base_url = f"http://127.0.0.1:{server.server_port}"
    server.daemon_threads = True
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="Run the local participant interface")
    serve.add_argument("--config", type=Path, default=HERE / "study.json")
    serve.add_argument("--data-dir", type=Path)
    serve.add_argument("--port", type=int, default=8766)
    serve.add_argument("--demo", action="store_true", help="Rehearse with clearly labeled data in a separate directory")
    serve.add_argument("--participants", type=int, help="Generate a stable four-sequence schedule for 1–100 participants")
    serve.add_argument("--self-serve", action="store_true", help="Prepare assigned learning sessions automatically after the prequiz")
    serve.add_argument("--backend-url", default="http://127.0.0.1:8000")
    serve.add_argument("--paper-cache", type=Path)
    serve.add_argument("--baseline-data-dir", type=Path)
    serve.add_argument("--backend-data-dir", type=Path)
    validate = commands.add_parser("validate", help="Check the question bank and assignments")
    validate.add_argument("--config", type=Path, default=HERE / "study.json")
    validate.add_argument("--participants", type=int, help="Preview the generated schedule for 1–100 participants")
    export = commands.add_parser("export", help="Export scores, ratings, and raw records locally")
    export.add_argument("--data-dir", type=Path, default=HERE / "data")
    export.add_argument("--output", type=Path)
    export.add_argument("--include-demo", action="store_true")
    export.add_argument("--paper2learn-export", type=Path, help="Optional backend/export_data.py JSON to link initial/final tool selections")
    listing = commands.add_parser("list", help="List participant progress without exposing response data")
    listing.add_argument("--data-dir", type=Path, default=HERE / "data")
    resume = commands.add_parser("resume", help="Print a local recovery link for one participant")
    resume.add_argument("participant_id")
    resume.add_argument("--data-dir", type=Path, default=HERE / "data")
    resume.add_argument("--port", type=int, default=8766)
    delete = commands.add_parser("delete", help="Remove one participant from the local study database")
    delete.add_argument("participant_id")
    delete.add_argument("--data-dir", type=Path, default=HERE / "data")
    delete.add_argument("--confirm", required=True, help="Repeat the participant code to confirm deletion")
    args = parser.parse_args(argv)
    try:
        if args.command == "delete":
            delete_participant(args.data_dir, args.participant_id, args.confirm)
            print(f"Removed {args.participant_id} from the study database. Regenerate or remove previous exports, clear this participant's browser drafts, and separately remove any linked learning-app data if requested.")
            return
        if args.command in ("list", "resume"):
            sessions = stored_sessions(args.data_dir)
            if args.command == "list":
                for session in sessions:
                    print(f"{session['participant_id']}\t{session['stage']}\tpaper {session['paper_index'] + 1}/{len(session['order'])}\t{'DEMO' if session['demo'] else 'REAL'}")
                if not sessions:
                    print("No participants enrolled.")
            else:
                session = next((s for s in sessions if s["participant_id"] == args.participant_id), None)
                if session is None:
                    raise StudyError("Participant code not found.")
                print(f"http://127.0.0.1:{args.port}/#resume={session['token']}")
                print("This recovery link grants access to that participant's current step. Use it only on the facilitator's study computer.", file=sys.stderr)
            return
        if args.command == "export":
            output = args.output or args.data_dir / "export"
            summary = export_data(args.data_dir, output, args.include_demo, args.paper2learn_export)
            print(f"Exported {summary['participants_enrolled']} participants / {summary['paper_sessions_started']} paper sessions to {output}")
            if summary["demo"]:
                print("DEMO DATA: exclude from study findings.")
            return
        config = validate_config(json.loads(args.config.read_text()))
        if args.participants is not None:
            config = configure_participants(config, args.participants)
        if args.command == "validate":
            print(f"Valid: {config['title']} v{config['version']}; {len(config['assignments'])} participants, two papers each.")
            print_allocation(config)
            unreviewed = [p["title"] for p in config["papers"] if not p["reviewed"]]
            print("Both question sets are marked reviewed." if not unreviewed else "Draft questions: facilitator should review against the source before the study: " + "; ".join(unreviewed))
            return
        data_dir = args.data_dir or HERE / ("demo-data" if args.demo else "data")
        study = Study(config, data_dir, args.demo, self_serve=args.self_serve,
                      backend_url=args.backend_url, paper_cache=args.paper_cache,
                      baseline_data_dir=args.baseline_data_dir, backend_data_dir=args.backend_data_dir)
        server = make_server(study, args.port)
        print(f"{'DEMO' if args.demo else 'REAL'} study: http://127.0.0.1:{server.server_port}", flush=True)
        print(f"Data: {data_dir}; Ctrl+C to stop. " + ("Learning preparation uses the app backend and its configured model/budget." if args.self_serve else "The questionnaire does not call a model."), flush=True)
        print_allocation(config)
        if not study.ready and not args.demo:
            print("Draft questions: facilitator should review both question sets against the source before the study.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
    except (StudyError, OSError, json.JSONDecodeError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
