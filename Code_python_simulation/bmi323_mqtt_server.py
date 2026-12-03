#!/usr/bin/env python3
"""Service MQTT du Raspberry Pi 400 pour le simulateur BMI323.

Reçoit les requêtes sur bmi323/requests et répond sur
bmi323/responses/<client_id>. Crée automatiquement la base et les tables SQLite.
"""

import configparser
import json
import logging
import os
import re
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

import paho.mqtt.client as mqtt

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "bmi323_server.ini"


def load_config():
    cfg = configparser.ConfigParser()
    if not cfg.read(CONFIG_FILE):
        raise FileNotFoundError(
            f"Fichier de configuration introuvable : {CONFIG_FILE}. "
            "Copiez bmi323_server.ini.example vers bmi323_server.ini."
        )
    return cfg


CFG = load_config()
DB_PATH = CFG.get("sqlite", "database", fallback=str(BASE_DIR / "bmi323.db"))
MQTT_HOST = CFG.get("mqtt", "host", fallback="127.0.0.1")
MQTT_PORT = CFG.getint("mqtt", "port", fallback=1883)
MQTT_USERNAME = CFG.get("mqtt", "username", fallback="")
MQTT_PASSWORD = CFG.get("mqtt", "password", fallback="")
REQUEST_TOPIC = "bmi323/requests"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("bmi323-server")


def db_connect():
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    return con


def initialize_database():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with db_connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_key TEXT NOT NULL UNIQUE,
            display_name TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS balls (
            ball_number TEXT PRIMARY KEY,
            manufacture_date TEXT NOT NULL,
            registered_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS games (
            game_id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            ball_number TEXT NOT NULL,
            started_at TEXT NOT NULL,
            ended_at TEXT NOT NULL,
            duration_seconds INTEGER NOT NULL,
            hit_count INTEGER NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(user_id),
            FOREIGN KEY(ball_number) REFERENCES balls(ball_number)
        );
        CREATE TABLE IF NOT EXISTS hits (
            hit_id INTEGER PRIMARY KEY AUTOINCREMENT,
            game_id TEXT NOT NULL,
            hit_number INTEGER NOT NULL,
            hit_time TEXT NOT NULL,
            elapsed_seconds INTEGER NOT NULL,
            accel_x REAL NOT NULL,
            accel_y REAL NOT NULL,
            accel_z REAL NOT NULL,
            accel_total REAL NOT NULL,
            weak INTEGER NOT NULL,
            medium INTEGER NOT NULL,
            strong INTEGER NOT NULL,
            damped INTEGER NOT NULL,
            FOREIGN KEY(game_id) REFERENCES games(game_id) ON DELETE CASCADE,
            UNIQUE(game_id, hit_number)
        );
        CREATE TABLE IF NOT EXISTS records (
            user_id INTEGER PRIMARY KEY,
            best_hit_count INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            best_game_id TEXT,
            FOREIGN KEY(user_id) REFERENCES users(user_id)
        );
        CREATE INDEX IF NOT EXISTS idx_games_user ON games(user_id);
        CREATE INDEX IF NOT EXISTS idx_hits_game ON hits(game_id);
        """)
    log.info("Base SQLite prête : %s", DB_PATH)


def valid_date(value):
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except (TypeError, ValueError):
        return False


def response(client, payload):
    client_id = payload.get("client_id")
    request_id = payload.get("request_id")
    if not client_id or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(client_id)):
        log.warning("Requête sans client_id valide ignorée")
        return
    body = {
        "request_id": request_id,
        "ok": False,
        "action": payload.get("action", "unknown"),
        "error": "request_failed",
    }
    body.update(payload.get("_response", {}))
    client.publish(f"bmi323/responses/{client_id}", json.dumps(body, ensure_ascii=False), qos=1)


def handle_login(data):
    user_key = str(data.get("user", "")).strip()
    ball_number = str(data.get("ball_number", "")).strip()
    if not user_key or not ball_number:
        return {"ok": False, "error": "missing_user_or_ball"}

    with db_connect() as con:
        ball = con.execute(
            "SELECT ball_number FROM balls WHERE ball_number = ?", (ball_number,)
        ).fetchone()
        if not ball:
            return {"ok": False, "error": "ball_not_found", "ball_number": ball_number}

        # Un utilisateur est créé automatiquement à sa première connexion.
        now = datetime.now().isoformat(timespec="seconds")
        con.execute(
            "INSERT OR IGNORE INTO users(user_key, display_name, created_at) VALUES (?, ?, ?)",
            (user_key.casefold(), user_key, now),
        )
        user = con.execute(
            "SELECT user_id, display_name FROM users WHERE user_key = ?", (user_key.casefold(),)
        ).fetchone()
        record = con.execute(
            "SELECT best_hit_count FROM records WHERE user_id = ?", (user["user_id"],)
        ).fetchone()
        best = record["best_hit_count"] if record else 0
        return {
            "ok": True,
            "user_id": user["user_id"],
            "user": user["display_name"],
            "ball_number": ball_number,
            "best_hit_count": best,
        }


def handle_register_ball(data):
    ball_number = str(data.get("ball_number", "")).strip()
    manufacture_date = str(data.get("manufacture_date", "")).strip()
    if not ball_number or not valid_date(manufacture_date):
        return {"ok": False, "error": "invalid_ball_or_date"}
    now = datetime.now().isoformat(timespec="seconds")
    with db_connect() as con:
        try:
            con.execute(
                "INSERT INTO balls(ball_number, manufacture_date, registered_at) VALUES (?, ?, ?)",
                (ball_number, manufacture_date, now),
            )
        except sqlite3.IntegrityError:
            return {"ok": False, "error": "ball_already_registered"}
    return {"ok": True, "ball_number": ball_number, "registered": True}


def handle_finish_game(data):
    game_id = str(data.get("game_id") or uuid.uuid4())
    user_key = str(data.get("user", "")).strip().casefold()
    ball_number = str(data.get("ball_number", "")).strip()
    hits = data.get("hits", [])
    if not user_key or not ball_number or not isinstance(hits, list):
        return {"ok": False, "error": "invalid_game_data"}

    hit_count = int(data.get("hit_count", len(hits)))
    duration = max(0, int(data.get("duration_seconds", 0)))
    started_at = str(data.get("started_at") or datetime.now().isoformat(timespec="seconds"))
    ended_at = str(data.get("ended_at") or datetime.now().isoformat(timespec="seconds"))

    with db_connect() as con:
        existing = con.execute("SELECT game_id FROM games WHERE game_id = ?", (game_id,)).fetchone()
        if existing:
            return {"ok": True, "duplicate": True, "game_id": game_id}

        user = con.execute("SELECT user_id FROM users WHERE user_key = ?", (user_key,)).fetchone()
        ball = con.execute("SELECT ball_number FROM balls WHERE ball_number = ?", (ball_number,)).fetchone()
        if not user:
            return {"ok": False, "error": "user_not_found"}
        if not ball:
            return {"ok": False, "error": "ball_not_found"}

        con.execute("""INSERT INTO games
            (game_id, user_id, ball_number, started_at, ended_at, duration_seconds, hit_count)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (game_id, user["user_id"], ball_number, started_at, ended_at, duration, hit_count))

        for index, hit in enumerate(hits, start=1):
            con.execute("""INSERT INTO hits
                (game_id, hit_number, hit_time, elapsed_seconds, accel_x, accel_y, accel_z,
                 accel_total, weak, medium, strong, damped)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (game_id, index, str(hit.get("time", "")), int(hit.get("elapsed_seconds", 0)),
                 float(hit.get("x", 0)), float(hit.get("y", 0)), float(hit.get("z", 0)),
                 float(hit.get("total", 0)), int(bool(hit.get("weak"))),
                 int(bool(hit.get("medium"))), int(bool(hit.get("strong"))),
                 int(bool(hit.get("damped")))))

        previous = con.execute(
            "SELECT best_hit_count FROM records WHERE user_id = ?", (user["user_id"],)
        ).fetchone()
        previous_best = previous["best_hit_count"] if previous else 0
        new_record = hit_count > previous_best
        if new_record:
            con.execute("""INSERT INTO records(user_id, best_hit_count, updated_at, best_game_id)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    best_hit_count=excluded.best_hit_count,
                    updated_at=excluded.updated_at,
                    best_game_id=excluded.best_game_id""",
                (user["user_id"], hit_count, ended_at, game_id))
        elif previous is None:
            con.execute("INSERT INTO records(user_id, best_hit_count, updated_at) VALUES (?, 0, ?)",
                        (user["user_id"], ended_at))

    return {"ok": True, "game_id": game_id, "hit_count": hit_count,
            "previous_record": previous_best,
            "best_hit_count": max(previous_best, hit_count), "new_record": new_record}


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        log.info("Connecté au broker MQTT %s:%s", MQTT_HOST, MQTT_PORT)
        client.subscribe(REQUEST_TOPIC, qos=1)
    else:
        log.error("Connexion MQTT refusée : %s", reason_code)


def on_message(client, userdata, msg):
    try:
        data = json.loads(msg.payload.decode("utf-8"))
        action = data.get("action")
        log.info("Requête reçue : %s", action)
        if action == "login":
            result = handle_login(data)
        elif action == "register_ball":
            result = handle_register_ball(data)
        elif action == "finish_game":
            result = handle_finish_game(data)
        else:
            result = {"ok": False, "error": "unknown_action"}

        result.update({"request_id": data.get("request_id"), "action": action})
        client_id = str(data.get("client_id", ""))
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", client_id):
            log.warning("client_id invalide : réponse non envoyée")
            return
        client.publish(f"bmi323/responses/{client_id}",
                       json.dumps(result, ensure_ascii=False), qos=1)
    except Exception:
        log.exception("Erreur pendant le traitement MQTT")
        try:
            client_id = str(data.get("client_id", ""))
            if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", client_id):
                client.publish(f"bmi323/responses/{client_id}", json.dumps({
                    "request_id": data.get("request_id"), "ok": False,
                    "error": "server_internal_error"
                }), qos=1)
        except Exception:
            pass


def main():
    initialize_database()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="BMI323-SQLite-Server")
    if MQTT_USERNAME:
        client.username_pw_set(MQTT_USERNAME, MQTT_PASSWORD)
    client.on_connect = on_connect
    client.on_message = on_message
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    log.info("Démarrage du service BMI323. Ctrl+C pour arrêter.")
    client.connect(MQTT_HOST, MQTT_PORT, keepalive=60)
    client.loop_forever()


if __name__ == "__main__":
    main()
