"""Publish the compact Phase 3 historical bundle from Phase 2 normalized reports."""

import argparse
from datetime import timedelta
import gzip
import json
from pathlib import Path

from app.engines.historical import REPLAY_DAY, station_hour_bins, summarize_station
from app.repositories.database import HOST_URL, local_table
from app.repositories.phase2 import PreparedData
from prepare_history import winters


def prepare(processed, ids):
    metadata = json.loads((processed / "historical-coverage.json").read_text())
    observed = {s["station_id"]: s for s in metadata["stations"]}
    expected = [start + timedelta(hours=index) for start, end in winters().values()
                for index in range((end - start) // timedelta(hours=1))]
    stations, replay = [], {}
    for station in ids:
        source = observed[station]
        with gzip.open(processed / f"{station}.reports.ndjson.gz", "rt", encoding="utf-8") as stream:
            bins = station_hour_bins(json.loads(line) for line in stream)
        stations.append({
            "id": station, "name": source["name"], "coordinate": source["station_coordinate"],
            "accepted_records": source["accepted_visibility_records"], "inputs": source["inputs"],
            **summarize_station(bins, expected),
        })
        replay[station] = {
            str(hour.hour): {"visibility": item["visibility"], "present_weather": list(item["weather"].values())}
            for hour, item in sorted(bins.items()) if hour.date().isoformat() == REPLAY_DAY
        }
    return {"stations": stations, "replay_day": REPLAY_DAY,
            "attribution": metadata["attribution"], "replay_observations": replay}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processed", type=Path, default=Path("data/processed"))
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    if args.publish:
        store = PreparedData(local_table(HOST_URL, read_timeout=20))
        version = store.version()
        stations = store.get(version, "corridor")["stations"]
    else:
        stations = ["INI0000VIDP", "INI0000VIDD", "INMU0020368", "INM00042137"]
    bundle = prepare(args.processed, stations)
    for station in bundle["stations"]:
        hour = station["utc_hours"]["3"]
        print(station["id"], "all hours", station["overall"]["observed_hours"],
              "03 UTC", hour["observed_hours"], f"{hour['below_1000_frequency']:.1%}",
              f"{hour['below_200_frequency']:.1%}", hour["support"])
        print("replay visibility", [
            ((bundle["replay_observations"][station["id"]].get(str(h), {}).get("visibility") or {}).get("visibility_m"))
            for h in (3, 6, 9)
        ])
    target = args.processed / "phase3-history.json"
    target.write_text(json.dumps(bundle, separators=(",", ":"), ensure_ascii=False, allow_nan=False))
    if args.publish:
        store.put(version, "intelligence-history", bundle)
        print("Published historical intelligence for snapshot", version)


if __name__ == "__main__":
    main()
