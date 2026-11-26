"""CLI entrypoint for matching real archived GTFS-RT data and training/evaluating ML models."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import pandas as pd

from mosaic_ml.anomaly_model import AnomalyDetector
from mosaic_ml.arrival_model import train_arrival_models
from mosaic_ml.datasets import build_anomaly_telemetry_frame, build_arrival_training_frame
from mosaic_ml.gtfs_static import audit_to_dict, ingest_static_gtfs, write_data_audit_md
from mosaic_ml.matching import match_positions_to_stops
from mosaic_ml.registry import save_artifact, write_model_card
from mosaic_ml.segment_model import build_segment_travel_stats


def _read_positions_tree(path: Path) -> pd.DataFrame:
    if path.is_file():
        return pd.read_parquet(path)
    files = sorted(path.rglob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"No parquet position files found under {path}")
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mosaic-ml", description="MOSAIC v3.1 ML CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    match_cmd = sub.add_parser("match", help="Match GTFS-RT positions Parquet to static GTFS")
    match_cmd.add_argument("--positions", required=True, help="Parquet file or directory of vehicle positions")
    match_cmd.add_argument("--gtfs-dir", required=True, help="Directory with trips.txt, stops.txt, stop_times.txt")
    match_cmd.add_argument("--out", required=True, help="Output directory for matched stop_events & headways")
    match_cmd.add_argument("--service-date", default=None, help="Optional YYYY-MM-DD service date")

    train_a = sub.add_parser("train-arrival", help="Train Model A (arrival & run-time) on matched stop_events")
    train_a.add_argument("--stop-events", required=True, help="Matched observed stop_events Parquet")
    train_a.add_argument("--artifacts-dir", default="artifacts", help="Artifact output directory")
    train_a.add_argument("--model-cards-dir", default="docs/MODEL_CARDS", help="Model cards directory")
    train_a.add_argument("--version", default="v1", help="Model version identifier")

    train_b = sub.add_parser("train-segments", help="Build Model B segment travel-time stats")
    train_b.add_argument("--stop-events", required=True, help="Matched observed stop_events Parquet")
    train_b.add_argument("--artifacts-dir", default="artifacts", help="Artifact output directory")
    train_b.add_argument("--version", default="v1", help="Model version identifier")

    train_c = sub.add_parser("train-anomaly", help="Fit Model C anomaly detector on observed telemetry")
    train_c.add_argument("--telemetry", required=True, help="Observed telemetry Parquet")
    train_c.add_argument("--artifacts-dir", default="artifacts", help="Artifact output directory")
    train_c.add_argument("--version", default="v1", help="Model version identifier")

    static_cmd = sub.add_parser("ingest-static", help="Audit static GTFS feeds and export scheduled Parquet tables")
    static_cmd.add_argument("--gtfs-root", default="data/raw/gtfs_static", help="Parent directory containing extracted GTFS feeds")
    static_cmd.add_argument("--out-root", default="data/processed/gtfs_static", help="Output directory for scheduled Parquet tables")
    static_cmd.add_argument("--audit-md", default="docs/DATA_AUDIT.md", help="Output Markdown path for DATA_AUDIT.md")

    all_cmd = sub.add_parser("train-all", help="Match archived positions and train/evaluate Models A, B, and C")
    all_cmd.add_argument("--positions-dir", default="data/raw/vehicle_positions", help="Archived positions Parquet root")
    all_cmd.add_argument("--gtfs-dir", default="data/raw/gtfs_static/mdb-3666-202611231654", help="Static GTFS directory")
    all_cmd.add_argument("--matched-dir", default="data/processed/matched/latest", help="Matched Parquet output directory")
    all_cmd.add_argument("--artifacts-dir", default="artifacts", help="Model artifact directory")
    all_cmd.add_argument("--model-cards-dir", default="docs/MODEL_CARDS", help="Model cards directory")
    all_cmd.add_argument("--version", default="preliminary_v1", help="Model version label")
    all_cmd.add_argument("--purge-gap-seconds", type=int, default=0, help="Chronological purge gap seconds")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "match":
        pos_df = pd.read_parquet(args.positions)
        gtfs = Path(args.gtfs_dir)
        trips = pd.read_csv(gtfs / "trips.txt")
        stops = pd.read_csv(gtfs / "stops.txt")
        stop_times = pd.read_csv(gtfs / "stop_times.txt")
        shapes = pd.read_csv(gtfs / "shapes.txt") if (gtfs / "shapes.txt").exists() else None

        summary = match_positions_to_stops(
            pos_df, trips, stop_times, stops, shapes=shapes, service_date=args.service_date
        )
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        summary.stop_events.to_parquet(out / "stop_events.parquet", index=False)
        summary.headways.to_parquet(out / "headways.parquet", index=False)
        report = {
            "total_positions": summary.total_positions,
            "total_trips_seen": summary.total_trips_seen,
            "matched_trips": summary.matched_trips,
            "low_confidence_trips": summary.low_confidence_trips,
            "discarded_trips": summary.discarded_trips,
            "discard_reasons": summary.discard_reasons,
            "coverage_by_route": summary.coverage_by_route,
            "notes": summary.notes,
        }
        (out / "validation_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 0

    if args.command == "train-arrival":
        df = pd.read_parquet(args.stop_events)
        if "observed_at" not in df.columns and "actual_arrival" in df.columns:
            df["observed_at"] = df["actual_arrival"]
        bundle = train_arrival_models(df, model_version=args.version)
        save_artifact(
            bundle,
            name="model_a_arrival",
            version=args.version,
            artifacts_dir=args.artifacts_dir,
            metadata=bundle.evaluation,
        )
        write_model_card(
            model_name="model_a_arrival",
            version=args.version,
            output_dir=args.model_cards_dir,
            data_window=f"{df['observed_at'].min()} -> {df['observed_at'].max()}",
            row_counts=bundle.evaluation["split_counts"],
            coverage_note="Computed on matched observed stop events.",
            metrics=bundle.evaluation,
            limitations=[
                "OTD static stop_times are constant-speed estimates; schedule deviation is not used as target.",
                f"Recommended predictor: {bundle.recommended_model} (beats_median_baseline={bundle.evaluation['beats_median_baseline']}).",
            ],
        )
        print(json.dumps(bundle.evaluation, indent=2))
        return 0

    if args.command == "train-segments":
        df = pd.read_parquet(args.stop_events)
        model = build_segment_travel_stats(df, model_version=args.version)
        save_artifact(
            model,
            name="model_b_segment_stats",
            version=args.version,
            artifacts_dir=args.artifacts_dir,
            metadata={"n_segment_hour_day_buckets": len(model.by_seg_band_day)},
        )
        print(json.dumps({"buckets": len(model.by_seg_band_day), "segments": len(model.by_seg)}, indent=2))
        return 0

    if args.command == "train-anomaly":
        df = pd.read_parquet(args.telemetry)
        detector = AnomalyDetector(model_version=args.version).fit(df)
        report = detector.detect(df)
        save_artifact(
            detector,
            name="model_c_anomaly",
            version=args.version,
            artifacts_dir=args.artifacts_dir,
            metadata={
                "flagged_rows": report.flagged_rows,
                "flagged_per_day": report.flagged_per_day,
                "false_alarms_per_day": report.false_alarms_per_day,
            },
        )
        print(
            json.dumps(
                {
                    "total_rows": report.total_rows,
                    "flagged_rows": report.flagged_rows,
                    "flagged_per_day": report.flagged_per_day,
                    "false_alarms_per_day": report.false_alarms_per_day,
                },
                indent=2,
            )
        )
        return 0

    if args.command == "ingest-static":
        gtfs_root = Path(args.gtfs_root)
        out_root = Path(args.out_root)
        audits = []
        for feed_dir in sorted(p for p in gtfs_root.iterdir() if p.is_dir()):
            audit = ingest_static_gtfs(
                feed_dir, feed_id=feed_dir.name, out_dir=out_root / feed_dir.name
            )
            audits.append(audit)
        write_data_audit_md(audits, args.audit_md)
        print(json.dumps([audit_to_dict(a) for a in audits], indent=2))
        return 0

    if args.command == "train-all":
        pos_df = _read_positions_tree(Path(args.positions_dir))
        gtfs = Path(args.gtfs_dir)
        trips = pd.read_csv(gtfs / "trips.txt")
        stops = pd.read_csv(gtfs / "stops.txt")
        stop_times = pd.read_csv(gtfs / "stop_times.txt")
        shapes = pd.read_csv(gtfs / "shapes.txt") if (gtfs / "shapes.txt").exists() else None

        summary = match_positions_to_stops(pos_df, trips, stop_times, stops, shapes=shapes)
        matched_dir = Path(args.matched_dir)
        matched_dir.mkdir(parents=True, exist_ok=True)
        summary.stop_events.to_parquet(matched_dir / "stop_events.parquet", index=False)
        summary.headways.to_parquet(matched_dir / "headways.parquet", index=False)

        match_report = {
            "total_positions": summary.total_positions,
            "total_trips_seen": summary.total_trips_seen,
            "matched_trips": summary.matched_trips,
            "low_confidence_trips": summary.low_confidence_trips,
            "discarded_trips": summary.discarded_trips,
            "discard_reasons": summary.discard_reasons,
            "stop_events_count": len(summary.stop_events),
            "headways_count": len(summary.headways),
            "notes": summary.notes,
        }
        (matched_dir / "validation_report.json").write_text(
            json.dumps(match_report, indent=2), encoding="utf-8"
        )

        arrival_df = build_arrival_training_frame(summary.stop_events, summary.headways)
        if len(arrival_df) < 15:
            raise RuntimeError(
                f"Only {len(arrival_df)} matched observed segment run times collected so far; "
                "need >= 15 for chronological train/val/test split. Keep collector running longer."
            )

        bundle = train_arrival_models(
            arrival_df,
            model_version=args.version,
            purge_gap_seconds=args.purge_gap_seconds,
        )
        save_artifact(
            bundle,
            name="model_a_arrival",
            version=args.version,
            artifacts_dir=args.artifacts_dir,
            metadata=bundle.evaluation,
        )
        data_window = f"{arrival_df['observed_at'].min()} -> {arrival_df['observed_at'].max()}"
        ts_series = pd.to_datetime(arrival_df["observed_at"], utc=True)
        unique_days = int(ts_series.dt.tz_convert("Asia/Kolkata").dt.date.nunique())
        prelim_note = (
            f"Preliminary model trained on {unique_days} service day(s); "
            "PRD §5.3 targets 3-4 weeks for production evaluation."
            if unique_days < 21
            else "Trained on >= 21 service days."
        )
        write_model_card(
            model_name="model_a_arrival",
            version=args.version,
            output_dir=args.model_cards_dir,
            data_window=data_window,
            row_counts=bundle.evaluation["split_counts"],
            coverage_note=f"Matched {summary.matched_trips}/{summary.total_trips_seen} live trips. {prelim_note}",
            metrics=bundle.evaluation,
            limitations=[
                prelim_note,
                "OTD live trip_ids differ from Mobility Database static trip_ids; fallback matches flagged low_confidence.",
                f"Recommended model: {bundle.recommended_model} (beats_median_baseline={bundle.evaluation['beats_median_baseline']}).",
            ],
        )

        seg_model = build_segment_travel_stats(
            summary.stop_events, model_version=args.version, min_observations=3
        )
        save_artifact(
            seg_model,
            name="model_b_segment_stats",
            version=args.version,
            artifacts_dir=args.artifacts_dir,
            metadata={
                "n_segment_hour_day_buckets": len(seg_model.by_seg_band_day),
                "n_segments": len(seg_model.by_seg),
            },
        )
        write_model_card(
            model_name="model_b_segment_stats",
            version=args.version,
            output_dir=args.model_cards_dir,
            data_window=data_window,
            row_counts={"segment_hour_day_buckets": len(seg_model.by_seg_band_day), "segments": len(seg_model.by_seg)},
            coverage_note=prelim_note,
            metrics={"buckets": len(seg_model.by_seg_band_day), "segments": len(seg_model.by_seg)},
            limitations=[prelim_note, "Sparse segments fall back to route-hour or OSM free-flow estimates (low_confidence)."],
        )

        telemetry_df = build_anomaly_telemetry_frame(pos_df, stops=stops, headways=summary.headways)
        telemetry_df.to_parquet(matched_dir / "telemetry.parquet", index=False)
        detector = AnomalyDetector(model_version=args.version).fit(telemetry_df)
        anom_report = detector.detect(telemetry_df)
        save_artifact(
            detector,
            name="model_c_anomaly",
            version=args.version,
            artifacts_dir=args.artifacts_dir,
            metadata={
                "total_rows": anom_report.total_rows,
                "flagged_rows": anom_report.flagged_rows,
                "flagged_per_day": anom_report.flagged_per_day,
                "service_days": anom_report.service_days,
            },
        )
        write_model_card(
            model_name="model_c_anomaly",
            version=args.version,
            output_dir=args.model_cards_dir,
            data_window=data_window,
            row_counts={"telemetry_rows": anom_report.total_rows, "flagged_rows": anom_report.flagged_rows},
            coverage_note=prelim_note,
            metrics={
                "rule_flagged_rows": anom_report.rule_flagged_rows,
                "ml_flagged_rows": anom_report.ml_flagged_rows,
                "flagged_per_day": anom_report.flagged_per_day,
            },
            limitations=[prelim_note, "No official OTD ServiceAlerts.pb feed; flagged events require manual verification."],
        )

        registry_summary = {
            "version": args.version,
            "preliminary": unique_days < 21,
            "service_days": unique_days,
            "note": prelim_note,
            "data_window": data_window,
            "matching": match_report,
            "models": {
                "model_a_arrival": bundle.evaluation,
                "model_b_segment_stats": {
                    "buckets": len(seg_model.by_seg_band_day),
                    "segments": len(seg_model.by_seg),
                    "routes_covered": len({k[0] for k in seg_model.by_route_band}),
                },
                "model_c_anomaly": {
                    "total_rows": anom_report.total_rows,
                    "flagged_rows": anom_report.flagged_rows,
                    "rule_flagged_rows": anom_report.rule_flagged_rows,
                    "ml_flagged_rows": anom_report.ml_flagged_rows,
                    "flagged_per_day": anom_report.flagged_per_day,
                },
            },
        }
        Path(args.artifacts_dir).mkdir(parents=True, exist_ok=True)
        (Path(args.artifacts_dir) / "registry_summary.json").write_text(
            json.dumps(registry_summary, indent=2), encoding="utf-8"
        )
        print(json.dumps(registry_summary, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())

