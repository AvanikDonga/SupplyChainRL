"""Black-box integration checks for the Compose stack (standard library only)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def fetch(base: str, path: str, data: dict | None = None, *, headers=None) -> bytes:
    request = Request(base.rstrip("/") + path,
                      data=None if data is None else json.dumps(data).encode(),
                      headers={"Content-Type": "application/json", **(headers or {})})
    with urlopen(request, timeout=120) as response:
        return response.read()


def get_json(base: str, path: str, data: dict | None = None):
    return json.loads(fetch(base, path, data))


def check_web(base: str) -> None:
    html = fetch(base, "/").decode()
    assert "SupplyChainRL" in html
    assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', html)
    assert any(asset.endswith(".js") for asset in assets), "built JavaScript missing"
    for asset in assets:
        assert fetch(base, asset), f"empty asset: {asset}"
    assert "Swagger UI" in fetch(base, "/docs").decode()
    assert "/api/v1/risk-runs" in get_json(base, "/openapi.json")["paths"]
    try:
        fetch(base, "/", headers={"Host": "external.invalid"})
    except HTTPError as exc:
        assert exc.code == 403
    else:
        raise AssertionError("unexpected external Host accepted")


def create_and_verify(base: str, output: Path) -> None:
    check_web(base)
    health = get_json(base, "/api/v1/health")
    assert health == {"status": "ok", "storage": "sqlite", "native_backend": True}
    settings = {"episodes": 8, "seed": 123, "bootstrap_samples": 10}
    python_run = get_json(base, "/api/v1/risk-runs", settings)
    rust_run = get_json(base, "/api/v1/risk-runs", {
        **settings, "backend": "rust", "workers": 4})
    assert python_run["report"]["scenarios"] == rust_run["report"]["scenarios"]
    assert rust_run["report"]["backend"] == "rust_replay"
    assert python_run["run_id"] != rust_run["run_id"]
    assert get_json(base, "/api/v1/risk-runs", settings)["run_id"] == python_run["run_id"]
    for run in (python_run, rust_run):
        path = "/api/v1/runs/" + run["run_id"]
        assert get_json(base, path) == run
        assert len(get_json(base, path + "/metrics?scenario=combined_stress")) == 3
    try:
        get_json(base, "/api/v1/risk-runs", {"episodes": 501})
    except HTTPError as exc:
        assert exc.code == 422
    else:
        raise AssertionError("invalid request accepted")
    output.write_text(json.dumps([python_run, rust_run]), encoding="utf-8")
    print("Compose web assets, proxy, Python/Rust parity and storage checks passed.")


def verify_persisted(base: str, state: Path) -> None:
    check_web(base)
    runs = json.loads(state.read_text(encoding="utf-8"))
    listed = {run["run_id"] for run in get_json(base, "/api/v1/runs")}
    for run in runs:
        assert run["run_id"] in listed
        assert get_json(base, "/api/v1/runs/" + run["run_id"]) == run
    print("Experiment data survived container removal and recreation.")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", default="http://127.0.0.1:8080")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--write-state", type=Path)
    group.add_argument("--verify-state", type=Path)
    args = p.parse_args()
    if args.write_state:
        create_and_verify(args.base, args.write_state)
    else:
        verify_persisted(args.base, args.verify_state)


if __name__ == "__main__":
    main()
