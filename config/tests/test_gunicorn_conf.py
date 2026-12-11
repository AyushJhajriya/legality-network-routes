import runpy

from django.conf import settings


def load_conf():
    return runpy.run_path(str(settings.BASE_DIR / "gunicorn.conf.py"))


def test_each_worker_serves_one_request_at_a_time():
    # GraphSync mutates the graph in place; gthread with threads=1 was measured to stall requests ~5 s
    conf = load_conf()

    assert conf["worker_class"] == "sync"
    assert conf.get("threads", 1) == 1
