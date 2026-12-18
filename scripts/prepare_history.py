"""Prepare local NOAA GHCNh snapshots from the explicit PSV headers."""

from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
import argparse
import csv
import gzip
from hashlib import file_digest
import io
import json
import math
from pathlib import Path
import re
from zoneinfo import ZoneInfo

STATION_CODES = {"220", "221", "222", "223", "347", "348"}
ISD_CODES = {"313", "314", "315", "322", "335", "343", "344", "346"}
WEATHER_FIELDS = [f"pres_wx_{kind}{index}" for kind in ("MW", "AW", "AU") for index in range(1, 4)]
STATIONS = ("INI0000VIDP", "INI0000VIDD", "INMU0020368", "INM00042137",
            "INM00042261", "INI0000VICG", "INM00042257", "INM00042262")
IST = ZoneInfo("Asia/Kolkata")
LIMIT_METRES = 1000
SOURCE_PATH = "s3://noaa-ghcnh-pds/hourly/access/by-year/"
NOAA = {
    "provider": "NOAA NCEI GHCNh", "version": "1.1.0",
    "dataset": "https://registry.opendata.aws/noaa-ghcnh/",
    "licence": "CC0", "data_type": "derived_from_station_observations",
}
MANUAL_SNAPSHOT_COUNTS = dict(zip(STATIONS, (
    (21407, 10744), (4053, 3793), (3548, 3548), (369, 369),
    (1356, 1083), (1395, 980), (1, 1), (0, 0),
), strict=True))


def codes(row, field):
    return {
        key: row.get(f"{field}_{name}", "").strip()
        for key, name in (("measurement", "Measurement_Code"), ("quality", "Quality_Code"),
                          ("source", "Source_Code"), ("report_type", "Report_Type"),
                          ("source_station", "Source_Station_ID"))
    }


def numeric(text, *, minimum=None, maximum=None):
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    if not math.isfinite(value) or (minimum is not None and value < minimum) or (
        maximum is not None and value > maximum
    ):
        return None
    return value


def quality(meta):
    code, source = meta["quality"], meta["source"]
    if source in STATION_CODES:
        return {"1": "accepted", "4": "calculated"}.get(code, "rejected")
    if source in ISD_CODES:
        if source == "343":
            return "unqualified"
        if code in ("1", "5"):
            return "accepted"
        if code == "R":
            return "calculated"
        return "rejected"
    return "unqualified" if source else "missing_source"


def visibility_status(meta):
    status = quality(meta)
    if meta["source"] in STATION_CODES:
        return status if meta["measurement"] == "P" else "unsupported_measurement"
    if meta["source"] in ISD_CODES:
        return status if meta["measurement"] == "N" else "unsupported_measurement"
    return status


def weather_meaning(field, value, measurement):
    kind = field[-3:-1]
    token = value.split(":")[-1]
    prefix = value.partition(":")[0] if ":" in value else ""
    if kind == "MW" and token == "40":
        return "fog_at_distance"
    if (kind, token) in {("MW", "28"), ("AW", "20")}:
        return "fog_preceding_hour"
    if kind == "AU":
        descriptors = re.findall(r"[A-Z]{2}", value)
        vicinity = measurement in {"4", "VC"} or "VC" in descriptors or value.startswith("4:")
        if "FG" in descriptors and token == "2":
            return "fog_at_distance" if vicinity else "fog_at_station"
        if set(descriptors) & {"BR", "HZ", "FU", "DU", "SA", "VA", "SS", "DS", "PY"}:
            return "other_obstruction"
        return "other_weather" if descriptors else "unknown"
    if kind == "MW" and token in {"11", "12", *(str(n) for n in range(41, 50))}:
        return "fog_at_station"
    if kind == "AW" and token in {"30", "31", "32", "33", "34", "35"}:
        return "fog_at_station"
    if prefix in {"BR", "HZ", "FU", "DU", "SA", "VA", "SS", "DS"} or (
        kind == "MW" and token in {"04", "05", "06", "07", "08", "09", "10", "30", "31", "32", "33", "34", "35"}
    ) or (kind == "AW" and token in {"04", "05", "07", "10", "27", "28", "29"}):
        return "other_obstruction"
    return "other_weather" if re.fullmatch(r"[0-9]{2}", token) else "unknown"


def parse_report(row):
    fields = {key: codes(row, key) for key in ("visibility", "wind_speed", "wind_gust")}
    measures = {}
    for name, factor, unit in (("visibility", 1000, "m"), ("wind_speed", 3.6, "km/h"), ("wind_gust", 3.6, "km/h")):
        raw = row[name].strip()
        value = numeric(raw, minimum=0)
        status = visibility_status(fields[name]) if name == "visibility" else quality(fields[name])
        measures[name] = {
            "value": round(value * factor, 6) if value is not None else None,
            "unit": unit, **fields[name],
            "status": status if value is not None else "malformed" if raw else "missing",
        }
    weather = []
    for field in WEATHER_FIELDS:
        raw = row.get(field, "").strip()
        if raw:
            meta = codes(row, field)
            weather.append({"field": field, "code": raw, **meta, "status": quality(meta),
                            "class": weather_meaning(field, raw, meta["measurement"])})
    return measures, weather


def winters():
    return {f"{year}–{str(year + 1)[-2:]}": (datetime(year, 12, 1, tzinfo=UTC),
                                             datetime(year + 1, 3, 1, tzinfo=UTC))
            for year in range(2021, 2026)}


def season_of(timestamp):
    year = timestamp.year if timestamp.month == 12 else timestamp.year - 1
    key = f"{year}–{str(year + 1)[-2:]}"
    bounds = winters().get(key)
    return key if bounds and bounds[0] <= timestamp < bounds[1] else None


def compact_record(record):
    return json.dumps(record, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"


@contextmanager
def gzip_output(path):
    with path.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", mtime=0, fileobj=raw) as archive:
        with io.TextIOWrapper(archive, encoding="utf-8") as stream:
            yield stream


def bucket(expected, observed):
    return {"expected_hours": expected, "observed_hours": observed,
            "missing_hours": expected - observed, "coverage_fraction": observed / expected}


def summarize(selected):
    hours = sorted(selected)
    months, seasons, local_hours = Counter(), Counter(), Counter()
    expected_months, expected_local_hours = Counter(), Counter()
    for start, end in winters().values():
        for offset in range((end - start) // timedelta(hours=1)):
            hour = start + timedelta(hours=offset)
            expected_months[hour.strftime("%Y-%m")] += 1
            expected_local_hours[hour.astimezone(IST).hour] += 1
    weather_hours = Counter()
    low_hours = 0
    for hour in hours:
        months[hour.strftime("%Y-%m")] += 1
        seasons[season_of(hour)] += 1
        local_hours[hour.astimezone(IST).hour] += 1
        low_hours += selected[hour]["visibility_m"] < LIMIT_METRES
        weather_hours.update(label for label in selected[hour]["weather_classes"])
    result = bucket(sum(expected_months.values()), len(hours))
    return result | {
        "months_utc": {m: bucket(n, months[m]) for m, n in sorted(expected_months.items())},
        "winters_utc": {s: bucket((end - start) // timedelta(hours=1), seasons[s])
                        for s, (start, end) in winters().items()},
        "hours_ist": {str(h): bucket(expected, local_hours[h]) for h, expected in sorted(expected_local_hours.items())},
        "low_visibility_hours": low_hours,
        "low_visibility_fraction_of_observed": low_hours / len(hours) if hours else None,
        "weather_class_hours_among_selected_reports": dict(weather_hours),
    }


def process_station(root, output, station, metadata):
    files = sorted(root.glob(f"*/GHCNh_{station}_*.psv"))
    if not files:
        raise FileNotFoundError(f"No NOAA observations for {station}")
    sources, statuses, accepted, skipped = [], Counter(), 0, Counter()
    classes = defaultdict(Counter)
    chosen, seen = {}, set()
    normalized = output / f"{station}.reports.ndjson.gz"
    hourly = output / f"{station}.hourly.ndjson.gz"
    with gzip_output(normalized) as records:
        for file in files:
            with file.open("rb") as raw:
                digest = file_digest(raw, "sha256").hexdigest()
            relative = file.relative_to(root)
            uri = f"{SOURCE_PATH}{relative.parent}/psv/{relative.name}"
            sources.append({"source_uri": uri, "sha256": digest})
            with file.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream, delimiter="|")
                required = {"DATE", "STATION", "LATITUDE", "LONGITUDE", "visibility", "wind_speed",
                            "wind_gust", *WEATHER_FIELDS}
                if not required.issubset(reader.fieldnames or []):
                    raise ValueError(f"Missing required NOAA headers in {relative}")
                for row in reader:
                    if None in row or any(v is None for v in row.values()):
                        skipped["malformed_row"] += 1
                        continue
                    try:
                        time = datetime.fromisoformat(row["DATE"]).replace(tzinfo=UTC)
                        coordinates = [float(row["LONGITUDE"]), float(row["LATITUDE"])]
                        if row["STATION"] != station or not (
                            -180 <= coordinates[0] <= 180 and -90 <= coordinates[1] <= 90
                        ):
                            raise ValueError("Invalid station coordinates or ID")
                    except (TypeError, ValueError):
                        skipped["invalid_timestamp_or_station"] += 1
                        continue
                    if season_of(time) is None:
                        continue
                    measurements, weather = parse_report(row)
                    visibility = measurements["visibility"]
                    statuses[visibility["status"]] += 1
                    accepted += visibility["status"] == "accepted"
                    if not weather and all(m["status"] == "missing" for m in measurements.values()):
                        continue
                    report = {"station_id": station, "time": time.isoformat(), "coordinate": coordinates,
                              "measurements": measurements, "present_weather": weather}
                    line = compact_record(report)
                    if line in seen:
                        skipped["duplicate_report"] += 1
                        continue
                    seen.add(line)
                    for entry in weather:
                        classes[entry["status"]][entry["class"]] += 1
                    labels = {w["class"] for w in weather if w["status"] in {"accepted", "calculated"}}
                    observed_labels = {w["class"] for w in weather if w["status"] == "accepted"}
                    records.write(compact_record({**report, "source_uri": uri,
                                                  "classified_weather": sorted(labels) or ["unknown"]}))
                    if visibility["status"] != "accepted":
                        continue
                    hour = time.replace(minute=0, second=0, microsecond=0)
                    # Pick the earliest valid report in the hour. Break simultaneous ties by
                    # source and full normalized record, independently of input row order.
                    rank = (time, visibility["source"], line)
                    if hour not in chosen or rank < chosen[hour][0]:
                        value = visibility["value"]
                        if value < LIMIT_METRES and "fog_at_station" not in observed_labels:
                            labels.add("low_visibility_without_confirmed_fog")
                        chosen[hour] = (rank, {
                            "station_id": station, "hour_utc": hour.isoformat(), "reported_at": time.isoformat(),
                            "coordinate": coordinates, "visibility_m": value, "visibility_codes": visibility,
                            "wind_speed": measurements["wind_speed"], "wind_gust": measurements["wind_gust"],
                            "weather_classes": sorted(labels) or ["unknown"],
                            "observed_weather_classes": sorted(observed_labels),
                            "present_weather": weather, "source_uri": uri,
                        })
    selected = {hour: item for hour, (_, item) in chosen.items()}
    with gzip_output(hourly) as records:
        for hour in sorted(selected):
            records.write(compact_record(selected[hour]))
    return {
        "station_id": station, "name": metadata["NAME"],
        "station_coordinate": [float(metadata["LONGITUDE"]), float(metadata["LATITUDE"])],
        "inputs": sources, "coverage": summarize(selected), "accepted_visibility_records": accepted,
        "visibility_status_counts": dict(statuses), "skipped": dict(skipped),
        "present_weather_classes_by_quality": {key: dict(value) for key, value in classes.items()},
        "artifacts": [normalized.name, hourly.name],
    }


def prepare(root, output, stations):
    output.mkdir(parents=True, exist_ok=True)
    with (root / "ghcnh-station-list.csv").open(encoding="utf-8-sig", newline="") as stream:
        metadata = {row["GHCN_ID"]: row for row in csv.DictReader(stream) if row["GHCN_ID"] in stations}
    report = {
        "attribution": NOAA, "winter_boundaries": {
            label: [start.isoformat(), end.isoformat()] for label, (start, end) in winters().items()},
        "low_visibility_threshold_m": LIMIT_METRES,
        "stations": [process_station(root, output, station, metadata[station]) for station in stations],
    }
    (output / "historical-coverage.json").write_text(compact_record(report), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("data/raw/noaa"))
    parser.add_argument("--output", type=Path, default=Path("data/processed"))
    parser.add_argument("--stations", nargs="+", default=STATIONS)
    parser.add_argument("--verify-manual-snapshot", action="store_true",
                        help="Compare the eight stations with the approved research counts")
    args = parser.parse_args()
    report = prepare(args.input, args.output, args.stations)
    for station in report["stations"]:
        coverage = station["coverage"]
        print(station["station_id"], station["accepted_visibility_records"],
              f"{coverage['observed_hours']}/{coverage['expected_hours']}", f"{coverage['coverage_fraction']:.2%}")
    if args.verify_manual_snapshot:
        actual = {s["station_id"]: (s["accepted_visibility_records"], s["coverage"]["observed_hours"])
                  for s in report["stations"]}
        if actual != MANUAL_SNAPSHOT_COUNTS:
            raise SystemExit(f"Manual snapshot counts differ: {actual}")
        print("All eight station visibility counts match the approved research snapshot.")


if __name__ == "__main__":
    main()
