import os
import json
import time
import threading
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional

class SarathiScheduler:
    def __init__(self, memory_dir: str = "./sarathi_memory"):
        self.memory_dir = Path(memory_dir)
        self.jobs_file = self.memory_dir / "jobs.json"
        self.log_file = self.memory_dir / "cron_execution.log"
        self._jobs: Dict[str, Dict[str, Any]] = {}
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.load_jobs()

    def load_jobs(self):
        with self._lock:
            if self.jobs_file.exists():
                try:
                    with open(self.jobs_file, "r", encoding="utf-8") as f:
                        self._jobs = json.load(f)
                except Exception:
                    self._jobs = {}
            else:
                self._jobs = {}

    def save_jobs(self):
        with self._lock:
            self.memory_dir.mkdir(parents=True, exist_ok=True)
            with open(self.jobs_file, "w", encoding="utf-8") as f:
                json.dump(self._jobs, f, indent=2)

    def add_job(self, cron_expr: str, prompt: str, name: Optional[str] = None) -> str:
        job_id = f"job_{int(time.time())}"
        job_name = name or prompt[:30]
        with self._lock:
            self._jobs[job_id] = {
                "id": job_id,
                "name": job_name,
                "cron": cron_expr,
                "prompt": prompt,
                "created_at": datetime.now().isoformat(),
                "last_run": None,
                "enabled": True,
                "run_count": 0
            }
        self.save_jobs()
        return job_id

    def list_jobs(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._jobs.values())

    def remove_job(self, job_id: str) -> bool:
        with self._lock:
            if job_id in self._jobs:
                del self._jobs[job_id]
                removed = True
            else:
                removed = False
        if removed:
            self.save_jobs()
        return removed

    def log_execution(self, job_id: str, prompt: str, result: str):
        self.memory_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        entry = f"[{timestamp}] Job {job_id} ('{prompt[:40]}'): {result}\n"
        try:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(entry)
        except Exception:
            pass

    def start(self, engine):
        if self._running:
            return
        self._running = True

        def _scheduler_loop():
            while self._running:
                now = datetime.now()
                # Check jobs every 30 seconds
                jobs_to_run = []
                with self._lock:
                    for j_id, j_data in self._jobs.items():
                        if not j_data.get("enabled", True):
                            continue
                        cron = j_data.get("cron", "* * * * *")
                        if self._matches_cron(cron, now):
                            last_run = j_data.get("last_run")
                            # Prevent running multiple times within the same minute
                            if last_run:
                                try:
                                    last_dt = datetime.fromisoformat(last_run)
                                    if (now - last_dt).total_seconds() < 55:
                                        continue
                                except Exception:
                                    pass
                            jobs_to_run.append((j_id, j_data.get("prompt", "")))

                for j_id, prompt in jobs_to_run:
                    with self._lock:
                        if j_id in self._jobs:
                            self._jobs[j_id]["last_run"] = now.isoformat()
                            self._jobs[j_id]["run_count"] = self._jobs[j_id].get("run_count", 0) + 1
                    self.save_jobs()

                    # Execute prompt via engine in background
                    try:
                        res = engine.run_agent_turn(prompt)
                        self.log_execution(j_id, prompt, res[:200])
                    except Exception as ex:
                        self.log_execution(j_id, prompt, f"Error: {ex}")

                time.sleep(30)

        self._thread = threading.Thread(target=_scheduler_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False

    def _matches_cron(self, cron_expr: str, dt: datetime) -> bool:
        """Simple standard 5-part cron evaluator: minute hour day month day-of-week"""
        parts = cron_expr.strip().split()
        if len(parts) != 5:
            # Simple interval alias e.g. "every_minute" or "hourly"
            if cron_expr.strip() in ["hourly", "@hourly"]:
                return dt.minute == 0
            if cron_expr.strip() in ["daily", "@daily"]:
                return dt.minute == 0 and dt.hour == 0
            return False

        minute, hour, dom, month, dow = parts

        def match_field(field_val: str, current_val: int) -> bool:
            if field_val == "*":
                return True
            if field_val.startswith("*/"):
                try:
                    step = int(field_val[2:])
                    return (current_val % step) == 0
                except Exception:
                    return False
            if "," in field_val:
                try:
                    vals = [int(v.strip()) for v in field_val.split(",")]
                    return current_val in vals
                except Exception:
                    return False
            try:
                return int(field_val) == current_val
            except Exception:
                return False

        # dow: 0=Monday (Python weekday), but cron standard is 0 or 7 = Sunday
        # dt.weekday(): Monday is 0, Sunday is 6
        cron_dow = (dt.weekday() + 1) % 7 # Sunday = 0, Monday = 1 ... Saturday = 6

        return (
            match_field(minute, dt.minute) and
            match_field(hour, dt.hour) and
            match_field(dom, dt.day) and
            match_field(month, dt.month) and
            match_field(dow, cron_dow)
        )

# Global scheduler singleton
scheduler = SarathiScheduler()
