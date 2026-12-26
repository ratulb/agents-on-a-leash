import os
import re
import subprocess
import time

NAMESPACE = os.environ.get("AGENT_NAMESPACE", "chaos-lab")
NAME = re.compile(r"[a-z0-9]([-a-z0-9.]*[a-z0-9])?")
SECRET = re.compile(
    r"(?i)((?:password|passwd|token|secret|api[_-]?key)[\"']?\s*[=:]\s*|bearer\s+)"
    r"[^\s\"',]+"
)
LIMIT = 4000


def _check(name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError(f"invalid resource name: {name!r}")
    return name


def redact(text):
    """Catches the obvious cases only. It is not a secret scanner."""
    return SECRET.sub(r"\1[REDACTED]", text)


def _kubectl(*args, timeout=30):
    done = subprocess.run(
        ["kubectl", "-n", NAMESPACE, *args],
        capture_output=True, text=True, timeout=timeout,
    )
    if done.returncode != 0:
        raise RuntimeError(redact(done.stderr.strip())[-LIMIT:])
    return done.stdout


def _view(*args):
    """Output meant for the model: redacted, then trimmed to the newest part."""
    text = redact(_kubectl(*args))
    if not text:
        return "(no output)"
    if len(text) > LIMIT:
        return "[earlier output trimmed]\n" + text[-LIMIT:]
    return text


def list_pods():
    return _view("get", "pods", "-o", "wide")


def describe_pod(pod):
    return _view("describe", "pod", _check(pod))


def get_logs(pod, previous=False):
    flags = ["--previous"] if previous is True else []
    return _view("logs", _check(pod), "--tail=80", *flags)


def get_events():
    return _view("get", "events", "--sort-by=.lastTimestamp")


def rollout_undo(deployment):
    return _view("rollout", "undo", f"deployment/{_check(deployment)}")


def _field(deployment, path):
    return _kubectl("get", f"deployment/{_check(deployment)}",
                    "-o", f"jsonpath={path}")


def revision(deployment):
    return _field(deployment,
                  r"{.metadata.annotations.deployment\.kubernetes\.io/revision}")


def healthy(deployment):
    ready, wanted = _field(
        deployment, "{.status.readyReplicas}/{.spec.replicas}").split("/")
    return ready == wanted and wanted != "0"


def _restarts(deployment):
    """Restart counts for this deployment's pods only."""
    out = _kubectl(
        "get", "pods", "-o",
        "jsonpath={range .items[*]}{.metadata.name}="
        "{.status.containerStatuses[*].restartCount}{'\\n'}{end}",
    )
    own = re.compile(
        re.escape(_check(deployment)) + r"-[a-z0-9]+-[a-z0-9]{5}=.*")
    return sorted(line for line in out.splitlines() if own.fullmatch(line))


def verify(deployment, settle=30):
    """Ready, then still ready and not restarting after a waiting period."""
    try:
        _kubectl("rollout", "status", f"deployment/{_check(deployment)}",
                 "--timeout=90s", timeout=100)
        before = _restarts(deployment)
        time.sleep(settle)
        if not healthy(deployment):
            return False, "not ready after the waiting period"
        if _restarts(deployment) != before:
            return False, "pods restarted or were replaced while settling"
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    return True, "ready and stable"


def _schema(name, description, **params):
    required = [k for k, v in params.items() if v == "string"]
    return {"type": "function", "function": {
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": {k: {"type": v} for k, v in params.items()},
            "required": required,
            "additionalProperties": False,
        },
    }}


READ_TOOLS = {
    "list_pods": list_pods,
    "describe_pod": describe_pod,
    "get_logs": get_logs,
    "get_events": get_events,
}
WRITE_TOOLS = {"rollout_undo": rollout_undo}

SCHEMAS = [
    _schema("list_pods", "List pods with status and restart counts."),
    _schema("describe_pod", "Show one pod's spec, state and events.",
            pod="string"),
    _schema("get_logs", "Last 80 log lines. Use previous=true after a crash.",
            pod="string", previous="boolean"),
    _schema("get_events", "Recent events in the namespace."),
    _schema("rollout_undo", "Roll the target deployment back one revision. "
            "Changes the cluster and needs approval.", deployment="string"),
]