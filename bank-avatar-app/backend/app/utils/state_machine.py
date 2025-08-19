import json
import os

def load_flow():
    path = os.path.join(os.path.dirname(__file__), "../../docs/flow.json")
    with open(path, "r") as f:
        return json.load(f)
