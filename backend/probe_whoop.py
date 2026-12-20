"""One-off, read-only WHOOP v2 comparison against the local CSV import.

No OAuth tokens or API payloads are written to disk or printed.
"""

import argparse
import getpass
import json
import math
import os
import secrets
import socket
import ssl
import subprocess
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .storage import connect, database_path


PRIVATE_DIR = Path.home() / ".config/wearables-dashboard"
CONFIG_PATH = PRIVATE_DIR / "whoop-oauth.json"
CALLBACK_PORT = 8766
REDIRECT_URI = f"https://localhost:{CALLBACK_PORT}/whoop/callback"
BASE_URL = "https://api.prod.whoop.com"
SCOPES = "read:cycles read:recovery read:sleep read:workout"
USER_AGENT = "AllenamentoRecuperoLocalProbe/0.1"
COLLECTIONS = {
    "cycles": "/developer/v2/cycle",
    "recovery": "/developer/v2/recovery",
    "sleeps": "/developer/v2/activity/sleep",
    "workouts": "/developer/v2/activity/workout",
}
OAUTH_ERROR_CODES = {
    "invalid_client", "invalid_grant", "invalid_request", "invalid_scope",
    "unauthorized_client", "unsupported_grant_type",
}


def oauth_error_summary(error):
    media_type = error.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
    is_json = media_type == "application/json" or media_type.endswith("+json")
    content_type = media_type if is_json or media_type in {"text/html", "text/plain"} else "altro"
    code = None
    if is_json:
        try:
            parsed = json.loads(error.read(2048))
            if isinstance(parsed, dict) and parsed.get("error") in OAUTH_ERROR_CODES:
                code = parsed["error"]
        except (ValueError, UnicodeDecodeError):
            pass
    detail = f", errore OAuth {code}" if code else ""
    return f"WHOOP HTTP {error.code} durante lo scambio del token OAuth (risposta {content_type}{detail})"


def setup():
    PRIVATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    if CONFIG_PATH.exists():
        raise ValueError(f"File già presente: {CONFIG_PATH}. Non è stato sovrascritto.")
    client_id = getpass.getpass("WHOOP Client ID (input nascosto): ").strip()
    client_secret = getpass.getpass("WHOOP Client Secret (input nascosto): ").strip()
    if not client_id or not client_secret:
        raise ValueError("Client ID e Secret sono obbligatori")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(CONFIG_PATH, flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        json.dump({"client_id": client_id, "client_secret": client_secret}, file)
    print(f"Credenziali salvate solo in {CONFIG_PATH} (permessi 0600).")


def credentials():
    stat = CONFIG_PATH.stat()
    if stat.st_uid != os.getuid() or stat.st_mode & 0o077:
        raise ValueError(f"Il file {CONFIG_PATH} deve appartenere all'utente e avere permessi 0600")
    with CONFIG_PATH.open(encoding="utf-8") as file:
        value = json.load(file)
    if not value.get("client_id") or not value.get("client_secret"):
        raise ValueError("Client ID o Secret mancante nel file privato")
    return value


def local_time(value, offset):
    offset = normalized_offset(offset)
    hours, minutes = map(int, offset[1:].split(":"))
    delta = timedelta(hours=hours, minutes=minutes)
    if offset[0] == "-":
        delta = -delta
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone(delta)).replace(tzinfo=None)


def normalized_offset(value):
    value = value.removeprefix("UTC")
    return "+00:00" if value == "Z" else value


def csv_second(value):
    # WHOOP's CSV timestamps have second precision; its API includes milliseconds.
    return value.replace(microsecond=0)


def close(a, b, tolerance):
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tolerance


def hrv_matches_csv(api_value, csv_value):
    if api_value is None or csv_value is None:
        return api_value is None and csv_value is None
    # Verified on this WHOOP export: the CSV truncates fractional milliseconds.
    return math.floor(float(api_value)) == float(csv_value)


def local_records(db):
    with connect(db, read_only=True) as connection:
        cycles = connection.execute("SELECT cycle_start, cycle_timezone, recovery, hrv, resting_hr FROM whoop_cycles").fetchall()
        sleeps = connection.execute("SELECT sleep_onset, wake_onset, asleep_minutes, nap, cycle_start, cycle_timezone FROM whoop_sleeps").fetchall()
        workouts = connection.execute("SELECT workout_start, workout_end, activity, duration, strain, cycle_start, cycle_timezone FROM whoop_workouts").fetchall()
    return cycles, sleeps, workouts


def oauth_code(client_id, cert, key, *, scopes=SCOPES):
    state = secrets.token_urlsafe(24)
    result = {}
    done = threading.Event()

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass  # The query string contains the one-time authorization code.

        def do_GET(self):
            parsed = urllib.parse.urlsplit(self.path)
            if parsed.path != "/whoop/callback":
                self.send_error(404)
                return
            query = urllib.parse.parse_qs(parsed.query)
            if query.get("state", [None])[0] != state:
                result["error"] = "OAuth state non valido"
            elif "error" in query:
                result["error"] = "Autorizzazione WHOOP rifiutata"
            elif "code" in query:
                result["code"] = query["code"][0]
            else:
                result["error"] = "Codice OAuth mancante"
            body = b"<html><script>history.replaceState(null,'','/whoop/callback')</script><body>Autorizzazione ricevuta. Torna al Terminale per verificare l'esito.</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            done.set()

    class IPv6Server(ThreadingHTTPServer):
        address_family = socket.AF_INET6

        def server_bind(self):
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            super().server_bind()

    servers = []
    threads = []
    try:
        servers.append(ThreadingHTTPServer(("127.0.0.1", CALLBACK_PORT), Callback))
        servers.append(IPv6Server(("::1", CALLBACK_PORT), Callback))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        for server in servers:
            server.socket = context.wrap_socket(server.socket, server_side=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            threads.append(thread)
        params = urllib.parse.urlencode({
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": REDIRECT_URI,
            "scope": scopes,
            "state": state,
        })
        print("Apro il consenso WHOOP nel browser. Conferma solo gli scope in sola lettura.", flush=True)
        print(f"Il certificato HTTPS di localhost è temporaneo: il browser potrebbe chiedere di confermarlo su {REDIRECT_URI}.", flush=True)
        if not webbrowser.open(f"{BASE_URL}/oauth/oauth2/auth?{params}"):
            raise RuntimeError("Browser WHOOP non aperto")
        if not done.wait(300):
            raise TimeoutError("Nessun redirect ricevuto entro 5 minuti")
        if "error" in result:
            raise ValueError(result["error"])
        return result["code"]
    finally:
        for server, thread in zip(servers, threads):
            server.shutdown()
            thread.join(timeout=3)
        for server in servers:
            server.server_close()


def get_token(code, config):
    data = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "code": code,
        "client_id": config["client_id"],
        "client_secret": config["client_secret"],
        "redirect_uri": REDIRECT_URI,
    }).encode()
    request = urllib.request.Request(
        f"{BASE_URL}/oauth/oauth2/token",
        data=data,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            body = json.load(response)
    except urllib.error.HTTPError as error:
        raise ValueError(oauth_error_summary(error)) from None
    token = body.get("access_token")
    if not token:
        raise ValueError("WHOOP non ha restituito un access token")
    granted_scopes = set(body.get("scope", "").split())
    return token, granted_scopes


def collection(token, name, path, start, end, *, max_pages=10):
    records = []
    next_token = None
    seen_tokens = set()
    for _ in range(max_pages):
        params = {"start": start, "end": end, "limit": 25}
        if next_token:
            params["nextToken"] = next_token
        request = urllib.request.Request(
            f"{BASE_URL}{path}?{urllib.parse.urlencode(params)}",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                page = json.load(response)
        except urllib.error.HTTPError as error:
            raise ValueError(f"WHOOP HTTP {error.code} durante la lettura di {name}") from None
        records.extend(page.get("records", []))
        next_token = page.get("next_token")
        if not next_token:
            return records
        if next_token in seen_tokens:
            raise ValueError(f"Paginazione {name}: cursore ripetuto")
        seen_tokens.add(next_token)
    raise ValueError(f"Paginazione {name}: superato il limite di {max_pages} pagine")


def compare(api, local, *, with_fields=False):
    cycles, sleeps, workouts = local
    local_cycles = {(row[0], normalized_offset(row[1])): row for row in cycles}
    local_sleeps = {(row[0], row[1]): row for row in sleeps}
    local_workouts = {(row[0], row[1]): row for row in workouts}
    cycle_by_id = {row["id"]: row for row in api["cycles"]}
    results = {}
    details = {
        "recovery": {"recovery_score": 0, "hrv_ms": 0, "resting_hr_bpm": 0},
        "sleeps": {"asleep_minutes": 0, "nap": 0},
        "workouts": {"activity": 0, "duration_minutes": 0, "strain": 0},
    }
    hrv_pairs = []

    matched = mismatches = 0
    for row in api["recovery"]:
        cycle = cycle_by_id.get(row["cycle_id"])
        if not cycle:
            continue
        key = (csv_second(local_time(cycle["start"], cycle["timezone_offset"])), normalized_offset(cycle["timezone_offset"]))
        old = local_cycles.get(key)
        if not old:
            continue
        matched += 1
        score = row.get("score") if row.get("score_state") == "SCORED" else None
        values = (score.get("recovery_score"), score.get("hrv_rmssd_milli"), score.get("resting_heart_rate")) if score else (None, None, None)
        if values[1] is not None and old[3] is not None:
            hrv_pairs.append((float(values[1]), float(old[3])))
        checks = [
            close(values[0], old[2], 0.1),
            hrv_matches_csv(values[1], old[3]),
            close(values[2], old[4], 1),
        ]
        for field, equal in zip(details["recovery"], checks):
            details["recovery"][field] += not equal
        if not all(checks):
            mismatches += 1
    results["recovery"] = (len(api["recovery"]), matched, mismatches)

    matched = mismatches = 0
    for row in api["sleeps"]:
        offset = row["timezone_offset"]
        key = (csv_second(local_time(row["start"], offset)), csv_second(local_time(row["end"], offset)))
        old = local_sleeps.get(key)
        if not old:
            continue
        matched += 1
        stage = (row.get("score") or {}).get("stage_summary") or {}
        minutes = sum(stage.get(field, 0) for field in (
            "total_light_sleep_time_milli", "total_slow_wave_sleep_time_milli", "total_rem_sleep_time_milli"
        )) / 60000 if stage else None
        checks = [close(minutes, old[2], 1), bool(row["nap"]) == old[3]]
        for field, equal in zip(details["sleeps"], checks):
            details["sleeps"][field] += not equal
        if not all(checks):
            mismatches += 1
    results["sleeps"] = (len(api["sleeps"]), matched, mismatches)

    matched = mismatches = 0
    for row in api["workouts"]:
        offset = row["timezone_offset"]
        key = (csv_second(local_time(row["start"], offset)), csv_second(local_time(row["end"], offset)))
        old = local_workouts.get(key)
        if not old:
            continue
        matched += 1
        duration = (key[1] - key[0]).total_seconds() / 60
        strain = (row.get("score") or {}).get("strain")
        checks = [
            row.get("sport_name", "").casefold() == old[2].casefold(),
            close(duration, old[3], 1), close(strain, old[4], 0.1),
        ]
        for field, equal in zip(details["workouts"], checks):
            details["workouts"][field] += not equal
        if not all(checks):
            mismatches += 1
    results["workouts"] = (len(api["workouts"]), matched, mismatches)
    hrv_diagnostic = {
        "available": len(hrv_pairs),
        "csv_equals_truncated_api": sum(math.floor(a) == b for a, b in hrv_pairs),
        "csv_equals_rounded_api": sum(round(a) == b for a, b in hrv_pairs),
        "within_one_ms": sum(abs(a - b) <= 1 for a, b in hrv_pairs),
        "api_above_csv": sum(a > b for a, b in hrv_pairs),
        "api_below_csv": sum(a < b for a, b in hrv_pairs),
    }
    return (results, details, hrv_diagnostic) if with_fields else results


def gap_bucket(seconds):
    seconds = abs(seconds)
    if seconds <= 1:
        return "<=1s"
    if seconds <= 60:
        return "<=1m"
    if seconds <= 3600:
        return "<=1h"
    if seconds <= 86400:
        return "<=1d"
    return ">1d"


def shift_bucket(seconds):
    # Keep the diagnostic aggregate-only while distinguishing clock shifts.
    if abs(seconds - 3600) <= 1:
        return "+1h"
    if abs(seconds + 3600) <= 1:
        return "-1h"
    return "other"


def unmatched_time_diagnostics(api, local):
    """Aggregate-only clues for records that miss the exact CSV time key."""
    cycles = {row["id"]: row for row in api["cycles"]}
    sleep_keys = {(row[0], row[1]) for row in local[1]}
    workout_keys = {(row[0], row[1]) for row in local[2]}
    sleeps_by_cycle = defaultdict(list)
    for row in local[1]:
        sleeps_by_cycle[(row[4], normalized_offset(row[5]))].append(row)

    sleep_gaps = Counter()
    for row in api["sleeps"]:
        start = local_time(row["start"], row["timezone_offset"])
        end = local_time(row["end"], row["timezone_offset"])
        if (csv_second(start), csv_second(end)) in sleep_keys:
            continue
        cycle = cycles.get(row["cycle_id"])
        if not cycle:
            sleep_gaps["cycle_absent"] += 1
            continue
        cycle_key = (csv_second(local_time(cycle["start"], cycle["timezone_offset"])), normalized_offset(cycle["timezone_offset"]))
        candidates = sleeps_by_cycle.get(cycle_key, [])
        if not candidates:
            sleep_gaps["csv_cycle_absent"] += 1
            continue
        same_nap = [candidate for candidate in candidates if candidate[3] == bool(row["nap"])]
        candidate = min(same_nap or candidates, key=lambda item: abs((start - item[0]).total_seconds()))
        start_gap = (start - candidate[0]).total_seconds()
        end_gap = (end - candidate[1]).total_seconds()
        sleep_gaps["cycle_candidate"] += 1
        sleep_gaps["start_" + gap_bucket(start_gap)] += 1
        sleep_gaps["end_" + gap_bucket(end_gap)] += 1
        sleep_gaps["start_shift_" + shift_bucket(start_gap)] += 1
        sleep_gaps["end_shift_" + shift_bucket(end_gap)] += 1
        if abs(start_gap - end_gap) <= 1:
            sleep_gaps["same_start_end_shift"] += 1

    workout_gaps = Counter()
    for row in api["workouts"]:
        start = local_time(row["start"], row["timezone_offset"])
        end = local_time(row["end"], row["timezone_offset"])
        if (csv_second(start), csv_second(end)) in workout_keys:
            continue
        if not local[2]:
            workout_gaps["csv_empty"] += 1
            continue
        candidate = min(local[2], key=lambda item: abs((start - item[0]).total_seconds()))
        start_gap = (start - candidate[0]).total_seconds()
        end_gap = (end - candidate[1]).total_seconds()
        workout_gaps["start_" + gap_bucket(start_gap)] += 1
        workout_gaps["end_" + gap_bucket(end_gap)] += 1
        workout_gaps["start_shift_" + shift_bucket(start_gap)] += 1
        workout_gaps["end_shift_" + shift_bucket(end_gap)] += 1
        if abs(start_gap - end_gap) <= 1:
            workout_gaps["same_start_end_shift"] += 1
        if abs(start_gap) <= 3600:
            workout_gaps["nearby"] += 1
            if row.get("sport_name", "").casefold() == candidate[2].casefold():
                workout_gaps["nearby_activity_equal"] += 1
    return sleep_gaps, workout_gaps


def shifted_key_diagnostics(api_rows, csv_rows, *, offset_index, with_pairs=False):
    """Count exact and +1h timestamp pairs without assuming nearest records match."""
    by_key = defaultdict(list)
    for index, row in enumerate(csv_rows):
        by_key[(row[0], row[1])].append(index)
    counts = Counter()
    offset_pairs = Counter()
    selected = []
    shifted_pairs = []
    csv_starts = [row[0] for row in csv_rows]
    for row in api_rows:
        start = csv_second(local_time(row["start"], row["timezone_offset"]))
        end = csv_second(local_time(row["end"], row["timezone_offset"]))
        exact = by_key.get((start, end), [])
        shifted = by_key.get((start + timedelta(hours=1), end + timedelta(hours=1)), [])
        if exact:
            kind, candidates = "exact", exact
        elif shifted:
            kind, candidates = "shifted_+1h", shifted
        else:
            counts["unmatched"] += 1
            if csv_starts:
                position = "before" if start < min(csv_starts) else "after" if start > max(csv_starts) else "within"
                counts["unmatched_" + position + "_csv_range"] += 1
            continue
        if len(candidates) != 1:
            counts["ambiguous_" + kind] += 1
            continue
        counts[kind] += 1
        index = candidates[0]
        selected.append(index)
        if kind == "shifted_+1h":
            offset_pairs[(normalized_offset(row["timezone_offset"]), normalized_offset(csv_rows[index][offset_index]))] += 1
            shifted_pairs.append((row, csv_rows[index]))
    counts["csv_collisions"] = len(selected) - len(set(selected))
    counts["csv_unmatched"] = len(csv_rows) - len(set(selected))
    return (counts, offset_pairs, shifted_pairs) if with_pairs else (counts, offset_pairs)


def shifted_field_diagnostics(pairs, *, sleep):
    differences = Counter()
    activity_pairs = set()
    for api_row, csv_row in pairs:
        if sleep:
            stage = (api_row.get("score") or {}).get("stage_summary") or {}
            minutes = sum(stage.get(field, 0) for field in (
                "total_light_sleep_time_milli", "total_slow_wave_sleep_time_milli", "total_rem_sleep_time_milli"
            )) / 60000 if stage else None
            checks = {
                "asleep_minutes": close(minutes, csv_row[2], 1),
                "nap": bool(api_row["nap"]) == csv_row[3],
            }
        else:
            start = csv_second(local_time(api_row["start"], api_row["timezone_offset"]))
            end = csv_second(local_time(api_row["end"], api_row["timezone_offset"]))
            duration = (end - start).total_seconds() / 60
            checks = {
                "activity": api_row.get("sport_name", "").casefold() == csv_row[2].casefold(),
                "duration_minutes": close(duration, csv_row[3], 1),
                "strain": close((api_row.get("score") or {}).get("strain"), csv_row[4], 0.1),
            }
            if not checks["activity"]:
                activity_pairs.add((api_row.get("sport_name", "").casefold(), csv_row[2].casefold()))
                differences["activity_equal_after_trim"] += (
                    api_row.get("sport_name", "").strip().casefold() == csv_row[2].strip().casefold()
                )
        for field, equal in checks.items():
            differences[field] += not equal
        differences["records_with_difference"] += not all(checks.values())
    differences["pairs"] = len(pairs)
    if not sleep:
        differences["distinct_activity_mismatch_pairs"] = len(activity_pairs)
    return differences


def probe(db, *, history=False):
    config = credentials()
    if not db.is_file():
        raise ValueError(f"Database CSV locale non trovato: {db}")
    local = local_records(db)
    local_starts = [row[0] for table in local for row in table]
    if not local_starts:
        raise ValueError("Archivio WHOOP locale vuoto")
    latest = max(row[0] for row in local[0])
    earliest = min(local_starts) if history else latest - timedelta(days=30)
    start = (earliest - timedelta(days=2) if history else earliest).date().isoformat() + "T00:00:00Z"
    end = (max(local_starts) + timedelta(days=2) if history else latest + timedelta(days=2)).date().isoformat() + "T00:00:00Z"
    with tempfile.TemporaryDirectory(prefix="whoop-oauth-") as temp:
        cert, key = Path(temp) / "cert.pem", Path(temp) / "key.pem"
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
            "-keyout", str(key), "-out", str(cert),
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        key.chmod(0o600)
        code = oauth_code(config["client_id"], cert, key)
    print("Redirect OAuth ricevuto; scambio il token.")
    token, granted_scopes = get_token(code, config)
    if granted_scopes:
        print("Scope concessi:", ", ".join(sorted(granted_scopes & set(SCOPES.split()))))
    else:
        print("WHOOP non ha indicato gli scope nella risposta token.")
    api = {}
    errors = []
    for name, path in COLLECTIONS.items():
        print(f"Lettura {name}...")
        try:
            api[name] = collection(token, name, path, start, end, max_pages=100 if history else 10)
        except ValueError as error:
            errors.append(str(error))
    if errors:
        raise ValueError("; ".join(errors))
    for name in ("cycles", "sleeps", "workouts"):
        ids = [row["id"] for row in api[name]]
        if len(ids) != len(set(ids)):
            raise ValueError(f"ID API duplicati nella collezione {name}")
    results, details, hrv_diagnostic = compare(api, local, with_fields=True)
    if history:
        local_cycle_keys = {(row[0], normalized_offset(row[1])) for row in local[0]}
        api_cycle_keys = {
            (csv_second(local_time(row["start"], row["timezone_offset"])), normalized_offset(row["timezone_offset"]))
            for row in api["cycles"]
        }
        print(
            f"Archivio CSV locale: cycles {len(local[0])}, sleeps {len(local[1])}, "
            f"workouts {len(local[2])}. Cycles associati {len(local_cycle_keys & api_cycle_keys)}; "
            "ID API unici nelle tre collezioni."
        )
    print("Confronto API WHOOP v2 / CSV locale (nessun ID o valore personale stampato):")
    for name, (read, matched, mismatches) in results.items():
        print(f"  {name}: API {read}, corrispondenze CSV {matched}, differenze di campo {mismatches}")
        changed = [f"{field} {count}" for field, count in details[name].items() if count]
        if changed:
            print("    campi diversi: " + ", ".join(changed))
    print(
        "HRV (aggregato): valori " + str(hrv_diagnostic["available"])
        + ", CSV=troncamento API " + str(hrv_diagnostic["csv_equals_truncated_api"])
        + ", CSV=arrotondamento API " + str(hrv_diagnostic["csv_equals_rounded_api"])
        + ", scarto <=1 ms " + str(hrv_diagnostic["within_one_ms"])
        + ", API sopra CSV " + str(hrv_diagnostic["api_above_csv"])
        + ", API sotto CSV " + str(hrv_diagnostic["api_below_csv"])
    )
    if history:
        sleep_gaps, workout_gaps = unmatched_time_diagnostics(api, local)
        for name, counts in (("sleeps", sleep_gaps), ("workouts", workout_gaps)):
            print(f"Diagnosi orari {name} non associati: " + ", ".join(
                f"{key} {count}" for key, count in sorted(counts.items())
            ))
        for name, api_rows, csv_rows, offset_index in (
            ("sleeps", api["sleeps"], local[1], 5),
            ("workouts", api["workouts"], local[2], 6),
        ):
            counts, offsets, pairs = shifted_key_diagnostics(
                api_rows, csv_rows, offset_index=offset_index, with_pairs=True
            )
            print(f"Abbinamenti orari {name}: " + ", ".join(
                f"{key} {count}" for key, count in sorted(counts.items())
            ))
            print(f"Offset scarti +1h {name}: " + ", ".join(
                f"API {api_offset} CSV {csv_offset} {count}"
                for (api_offset, csv_offset), count in sorted(offsets.items())
            ))
            differences = shifted_field_diagnostics(pairs, sleep=name == "sleeps")
            print(f"Campi abbinati +1h {name}: " + ", ".join(
                f"{key} {count}" for key, count in sorted(differences.items())
            ))
    print("Lo storico cloud e i token non sono stati modificati.")


def main():
    parser = argparse.ArgumentParser(description="Prova WHOOP v2 locale in sola lettura")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--setup", action="store_true", help="Salva Client ID e Secret in un file locale 0600")
    mode.add_argument("--probe", action="store_true", help="OAuth locale e confronto con il CSV già importato")
    mode.add_argument("--history", action="store_true", help="Confronta l'intero periodo coperto dall'archivio CSV")
    parser.add_argument("--db", type=Path, default=database_path())
    args = parser.parse_args()
    try:
        if args.setup:
            setup()
        else:
            probe(args.db.expanduser(), history=args.history)
    except urllib.error.HTTPError as error:
        parser.exit(1, f"WHOOP ha risposto HTTP {error.code}; nessun payload o token stampato.\n")
    except (OSError, ValueError, TimeoutError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Prova WHOOP interrotta: {error}\n")


if __name__ == "__main__":
    main()
