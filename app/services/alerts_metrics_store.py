"""Local SQLite metrics history and scheduled WhatsApp summary helpers for Crashing-Alerts!."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Iterable, Optional

WEEKDAY_NAMES_SHORT = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]


@dataclass
class ServerPeriodStats:
    server_id: str
    server_name: str
    host: str
    cpu_avg: float
    cpu_max: float
    ram_avg: float
    ram_max: float
    samples: int
    cpu_spikes: int
    ram_spikes: int


class MetricsHistoryStore:
    """Thread-safe 1-minute bucketed CPU/RAM history store backed by SQLite."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False, timeout=10.0)
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA synchronous=NORMAL;")
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS metric_buckets (
                server_id   TEXT NOT NULL,
                server_name TEXT NOT NULL,
                host        TEXT NOT NULL,
                minute_ts   INTEGER NOT NULL,
                cpu_sum     REAL NOT NULL,
                ram_sum     REAL NOT NULL,
                cpu_max     REAL NOT NULL,
                ram_max     REAL NOT NULL,
                samples     INTEGER NOT NULL,
                cpu_spikes  INTEGER NOT NULL DEFAULT 0,
                ram_spikes  INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (server_id, minute_ts)
            );
            """
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_metric_buckets_minute ON metric_buckets(minute_ts);"
        )
        self._conn.commit()
        self._pending: dict[tuple[str, int], list[Any]] = {}
        self._last_flush_mono = time.monotonic()
        self._last_prune_mono = 0.0

    def record_sample(
        self,
        server_id: str,
        server_name: str,
        host: str,
        cpu_pct: float,
        ram_pct: float,
        cpu_spike: bool = False,
        ram_spike: bool = False,
        ts: Optional[float] = None,
    ) -> None:
        if cpu_pct < 0 or ram_pct < 0:
            return
        now_wall = float(ts) if ts is not None else time.time()
        minute_ts = (int(now_wall) // 60) * 60
        key = (server_id, minute_ts)
        now_mono = time.monotonic()
        should_flush = False

        with self._lock:
            entry = self._pending.get(key)
            if entry is None:
                self._pending[key] = [
                    server_name,
                    host,
                    float(cpu_pct),
                    float(ram_pct),
                    float(cpu_pct),
                    float(ram_pct),
                    1,
                    1 if cpu_spike else 0,
                    1 if ram_spike else 0,
                ]
            else:
                entry[0] = server_name
                entry[1] = host
                entry[2] += float(cpu_pct)
                entry[3] += float(ram_pct)
                if cpu_pct > entry[4]:
                    entry[4] = float(cpu_pct)
                if ram_pct > entry[5]:
                    entry[5] = float(ram_pct)
                entry[6] += 1
                if cpu_spike:
                    entry[7] += 1
                if ram_spike:
                    entry[8] += 1
            if len(self._pending) >= 64 or (now_mono - self._last_flush_mono) >= 10.0:
                should_flush = True

        if should_flush:
            self.flush()

    def flush(self) -> None:
        with self._lock:
            if not self._pending:
                self._last_flush_mono = time.monotonic()
                return
            batch = []
            for (srv_id, min_ts), vals in self._pending.items():
                batch.append((srv_id, vals[0], vals[1], min_ts, *vals[2:]))
            try:
                self._conn.executemany(
                    """
                    INSERT INTO metric_buckets (
                        server_id, server_name, host, minute_ts,
                        cpu_sum, ram_sum, cpu_max, ram_max,
                        samples, cpu_spikes, ram_spikes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(server_id, minute_ts) DO UPDATE SET
                        server_name = excluded.server_name,
                        host        = excluded.host,
                        cpu_sum     = metric_buckets.cpu_sum + excluded.cpu_sum,
                        ram_sum     = metric_buckets.ram_sum + excluded.ram_sum,
                        cpu_max     = MAX(metric_buckets.cpu_max, excluded.cpu_max),
                        ram_max     = MAX(metric_buckets.ram_max, excluded.ram_max),
                        samples     = metric_buckets.samples + excluded.samples,
                        cpu_spikes  = metric_buckets.cpu_spikes + excluded.cpu_spikes,
                        ram_spikes  = metric_buckets.ram_spikes + excluded.ram_spikes;
                    """,
                    batch,
                )
                now_mono = time.monotonic()
                if (now_mono - self._last_prune_mono) >= 3600.0:
                    cutoff = int(time.time()) - 35 * 86400
                    self._conn.execute("DELETE FROM metric_buckets WHERE minute_ts < ?;", (cutoff,))
                    self._last_prune_mono = now_mono
                self._conn.commit()
                self._pending.clear()
                self._last_flush_mono = now_mono
            except Exception:
                pass

    def query_summary(
        self,
        start_dt: datetime,
        end_dt: datetime,
        server_ids: Optional[list[str]] = None,
        filter_weekdays: Optional[set[int]] = None,
    ) -> dict[str, ServerPeriodStats]:
        self.flush()
        start_ts = int(start_dt.timestamp())
        end_ts = int(end_dt.timestamp())
        if end_ts <= start_ts:
            return {}

        with self._lock:
            if server_ids:
                placeholders = ",".join("?" for _ in server_ids)
                sql = (
                    "SELECT server_id, server_name, host, minute_ts, "
                    "cpu_sum, ram_sum, cpu_max, ram_max, samples, cpu_spikes, ram_spikes "
                    f"FROM metric_buckets WHERE minute_ts >= ? AND minute_ts < ? AND server_id IN ({placeholders})"
                )
                params: list[Any] = [start_ts, end_ts, *server_ids]
            else:
                sql = (
                    "SELECT server_id, server_name, host, minute_ts, "
                    "cpu_sum, ram_sum, cpu_max, ram_max, samples, cpu_spikes, ram_spikes "
                    "FROM metric_buckets WHERE minute_ts >= ? AND minute_ts < ?"
                )
                params = [start_ts, end_ts]
            rows = self._conn.execute(sql, params).fetchall()

        agg: dict[str, list[Any]] = {}
        for row in rows:
            srv_id, srv_name, host, min_ts, cpu_sum, ram_sum, cmax, rmax, smp, cspk, rspk = row
            if filter_weekdays is not None:
                wd = datetime.fromtimestamp(min_ts).weekday()
                if wd not in filter_weekdays:
                    continue
            cur = agg.get(srv_id)
            if cur is None:
                agg[srv_id] = [
                    srv_name,
                    host,
                    float(cpu_sum),
                    float(ram_sum),
                    float(cmax),
                    float(rmax),
                    int(smp),
                    int(cspk),
                    int(rspk),
                ]
            else:
                cur[0] = srv_name
                cur[1] = host
                cur[2] += float(cpu_sum)
                cur[3] += float(ram_sum)
                if cmax > cur[4]:
                    cur[4] = float(cmax)
                if rmax > cur[5]:
                    cur[5] = float(rmax)
                cur[6] += int(smp)
                cur[7] += int(cspk)
                cur[8] += int(rspk)

        out: dict[str, ServerPeriodStats] = {}
        for srv_id, v in agg.items():
            samples = max(1, v[6])
            out[srv_id] = ServerPeriodStats(
                server_id=srv_id,
                server_name=v[0],
                host=v[1],
                cpu_avg=v[2] / samples,
                cpu_max=v[4],
                ram_avg=v[3] / samples,
                ram_max=v[5],
                samples=v[6],
                cpu_spikes=v[7],
                ram_spikes=v[8],
            )
        return out

    def close(self) -> None:
        self.flush()
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass


def compute_summary_window(
    window_kind: str,
    now: Optional[datetime] = None,
    measure_days: Optional[list[int]] = None,
) -> tuple[datetime, datetime, Optional[set[int]], str]:
    """Computes (start_dt, end_dt, optional_weekday_filter, label) for the requested window."""
    ref = now or datetime.now()
    kind = (window_kind or "weekend").strip().lower()
    today_0 = ref.replace(hour=0, minute=0, second=0, microsecond=0)
    wd = ref.weekday()

    if kind == "weekend":
        if wd == 5:
            start_dt = today_0
            end_dt = ref
            sat_d = start_dt
            sun_d = start_dt + timedelta(days=1)
        elif wd == 6:
            start_dt = today_0 - timedelta(days=1)
            end_dt = ref
            sat_d = start_dt
            sun_d = today_0
        elif wd == 0:
            start_dt = today_0 - timedelta(days=2)
            end_dt = today_0
            sat_d = start_dt
            sun_d = today_0 - timedelta(days=1)
        else:
            last_mon = today_0 - timedelta(days=wd)
            start_dt = last_mon - timedelta(days=2)
            end_dt = last_mon
            sat_d = start_dt
            sun_d = last_mon - timedelta(days=1)
        label = f"Fin de semana (Sáb {sat_d.strftime('%d/%m')} - Dom {sun_d.strftime('%d/%m')})"
        return start_dt, end_dt, None, label

    if kind == "last_24h":
        return ref - timedelta(hours=24), ref, None, "Últimas 24 horas"

    if kind == "last_48h":
        return ref - timedelta(hours=48), ref, None, "Últimas 48 horas"

    if kind == "last_7d":
        return ref - timedelta(days=7), ref, None, "Últimos 7 días"

    if kind == "workweek":
        if wd <= 4:
            start_dt = today_0 - timedelta(days=wd)
            end_dt = ref
        else:
            start_dt = today_0 - timedelta(days=wd)
            end_dt = start_dt + timedelta(days=5)
        fri_d = start_dt + timedelta(days=4)
        label = f"Semana laboral (Lun {start_dt.strftime('%d/%m')} - Vie {fri_d.strftime('%d/%m')})"
        return start_dt, end_dt, None, label

    if kind == "custom_days":
        clean_days = sorted({int(d) for d in (measure_days or [5, 6]) if 0 <= int(d) <= 6})
        if not clean_days:
            clean_days = [5, 6]
        names = ", ".join(WEEKDAY_NAMES_SHORT[d] for d in clean_days)
        return ref - timedelta(days=7), ref, set(clean_days), f"Días seleccionados: {names}"

    return compute_summary_window("weekend", ref, measure_days)


def should_trigger_scheduled_summary(
    summary_enabled: bool,
    send_days: list[int],
    time_str: str,
    last_sent_slot: str,
    now: Optional[datetime] = None,
    grace_minutes: int = 15,
) -> tuple[bool, str]:
    """Returns (True, 'YYYY-MM-DD HH:MM') when the scheduled summary should run now."""
    if not summary_enabled:
        return False, ""
    ref = now or datetime.now()
    clean_days = {int(d) for d in send_days if 0 <= int(d) <= 6}
    if ref.weekday() not in clean_days:
        return False, ""

    try:
        hh_s, mm_s = (time_str or "09:00").strip().split(":", 1)
        hh = max(0, min(23, int(hh_s)))
        mm = max(0, min(59, int(mm_s)))
    except Exception:
        hh, mm = 9, 0

    slot_dt = ref.replace(hour=hh, minute=mm, second=0, microsecond=0)
    slot_key = slot_dt.strftime("%Y-%m-%d %H:%M")
    if slot_key == (last_sent_slot or "").strip():
        return False, ""

    diff_sec = (ref - slot_dt).total_seconds()
    if 0 <= diff_sec <= grace_minutes * 60:
        return True, slot_key
    return False, ""


def format_next_schedule_hint(
    summary_enabled: bool,
    send_days: list[int],
    time_str: str,
    window_kind: str,
    measure_days: Optional[list[int]] = None,
) -> str:
    """Formats a short human-readable summary of the configured schedule."""
    if not summary_enabled:
        return "Programación pausada · podés probarla ya con 'Enviar resumen ahora'."
    clean_days = sorted({int(d) for d in send_days if 0 <= int(d) <= 6})
    if not clean_days:
        return "Seleccioná al menos un día de envío para activar el envío automático."
    days_txt = ", ".join(WEEKDAY_NAMES_SHORT[d] for d in clean_days)
    win_map = {
        "weekend": "Fin de semana (Sáb y Dom)",
        "last_24h": "Últimas 24 h",
        "last_48h": "Últimas 48 h",
        "last_7d": "Últimos 7 días",
        "workweek": "Semana laboral (Lun a Vie)",
        "custom_days": "Días: " + ", ".join(
            WEEKDAY_NAMES_SHORT[d] for d in sorted({int(x) for x in (measure_days or [5, 6]) if 0 <= int(x) <= 6})
        ),
    }
    win_txt = win_map.get((window_kind or "weekend").lower(), "Fin de semana")
    return f"Activo: {days_txt} a las {time_str} · Período: {win_txt}"


def build_scheduled_summary_messages(
    period_label: str,
    targets: Iterable[Any],
    stats_by_id: dict[str, ServerPeriodStats],
    max_chars: int = 1200,
) -> list[str]:
    """Builds one or more WhatsApp-safe summary messages starting with the standard header."""
    header_base = f"Mensaje automático enviado por Crashing Alerts!\nResumen de servidores — {period_label}\n"
    entries: list[str] = []
    has_any_data = False

    for srv in targets:
        st = stats_by_id.get(srv.id)
        label = f"{srv.name} ({srv.host})" if (srv.host and srv.host.lower() != srv.name.lower()) else srv.name
        if st and st.samples > 0:
            has_any_data = True
            line = (
                f"- {label}: Procesador/CPU prom {st.cpu_avg:.1f}% (máx {st.cpu_max:.1f}%) | "
                f"Memoria RAM prom {st.ram_avg:.1f}% (máx {st.ram_max:.1f}%)"
            )
            if st.cpu_spikes > 0 or st.ram_spikes > 0:
                line += f" | Picos: CPU {st.cpu_spikes}, RAM {st.ram_spikes}"
        else:
            line = f"- {label}: Sin datos registrados en el período"
        entries.append(line)

    if not entries:
        entries.append("- Sin servidores seleccionados.")
    if not has_any_data:
        entries.append("Nota: dejá monitoreando los servidores en Crashing-Alerts! para acumular promedios.")

    chunks: list[list[str]] = []
    cur: list[str] = []
    cur_len = len(header_base) + 16

    for line in entries:
        add_len = len(line) + 1
        if cur and (cur_len + add_len) > max_chars:
            chunks.append(cur)
            cur = [line]
            cur_len = len(header_base) + 16 + add_len
        else:
            cur.append(line)
            cur_len += add_len
    if cur:
        chunks.append(cur)

    total = len(chunks)
    if total == 1:
        return [header_base + "\n".join(chunks[0])]
    out: list[str] = []
    for idx, ch in enumerate(chunks, start=1):
        out.append(
            f"Mensaje automático enviado por Crashing Alerts!\n"
            f"Resumen de servidores (Parte {idx}/{total}) — {period_label}\n"
            + "\n".join(ch)
        )
    return out
