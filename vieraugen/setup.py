"""Demo company shared by the API and the app. Both build the same records, so they can work on one database."""
from .demo_data import Demo
from .service import Service
from .workflows import load_all


def build(path=None, text_agent=None, examples=40):
    demo, flows = Demo(1), load_all()
    samples = {w: [demo.normal(w) for _ in range(examples)] for w in sorted(flows)}
    data = {w: dict(records=demo.records[w], history=demo.history(w)) for w in sorted(flows)}
    return Service(flows, data, path, text_agent=text_agent), samples
