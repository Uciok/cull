import io
import json
import logging

from cull.logs import bind, configure_logging, get_logger, unbind


def _last(buf: io.StringIO) -> dict[str, object]:
    line = buf.getvalue().strip().splitlines()[-1]
    data: dict[str, object] = json.loads(line)
    return data


def test_json_line_with_bound_context() -> None:
    buf = io.StringIO()
    configure_logging("worker", stream=buf)
    bind(job_id="j1")
    try:
        get_logger("test").info("photo_analyzed", ms=12)
    finally:
        unbind("job_id")
    line = _last(buf)
    assert line["event"] == "photo_analyzed"
    assert line["job_id"] == "j1"
    assert line["ms"] == 12
    assert line["service"] == "worker"
    assert line["level"] == "info"
    assert "ts" in line


def test_stdlib_logging_is_json() -> None:
    buf = io.StringIO()
    configure_logging("api", stream=buf)
    logging.getLogger("uvicorn.error").warning("server %s", "up")
    line = _last(buf)
    assert (line["event"], line["level"], line["service"]) == ("server up", "warning", "api")


def test_unbind_removes_context() -> None:
    buf = io.StringIO()
    configure_logging("worker", stream=buf)
    bind(photo_id="p1")
    unbind("photo_id")
    get_logger("test").info("x")
    assert "photo_id" not in _last(buf)
