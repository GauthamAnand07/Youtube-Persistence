"""Build dated prediction rows from the development manifests."""
import pandas as pd

from data import LABELS


WEEK = pd.Timedelta(days=7)
EVENTS = {"stop", "restart", "complete", "censored"}


def load_uploads(split_dir, observed_through):
    train = split_dir / "train"
    attempts = pd.read_csv(train / "train_challenge_attempts.csv")
    uploads = pd.read_csv(train / "train_video_attempt_assignments.csv")
    uploads["upload_date"] = pd.to_datetime(uploads["upload_date"], format="%Y-%m-%d", errors="coerce")
    cols = ["attempt_id", "creator_id", "youtube_id", "upload_date"]
    uploads = uploads[cols]
    if uploads[cols].isna().any().any() or uploads["youtube_id"].duplicated().any():
        raise ValueError("Uploads need unique IDs, valid dates, and an attempt and creator.")
    if attempts[["attempt_id", "creator_id"]].isna().any().any() or attempts.attempt_id.duplicated().any():
        raise ValueError("Attempt manifest needs unique IDs and a creator for each attempt.")
    matched = uploads.merge(attempts[["attempt_id", "creator_id"]], on=["attempt_id", "creator_id"],
                            how="inner", validate="many_to_one")
    if len(matched) != len(uploads):
        raise ValueError("An upload's attempt and creator do not match the attempt manifest.")
    if uploads["upload_date"].max() > observed_through:
        raise ValueError("The observation date precedes at least one upload in your manifest. "
                         "Confirm the date through which these channels were collected.")
    return attempts, uploads.sort_values(["attempt_id", "upload_date", "youtube_id"]).reset_index(drop=True)


def read_events(path, attempts, observed_through):
    events = pd.read_csv(path, usecols=["attempt_id", "event_type", "event_date"])
    events["event_date"] = pd.to_datetime(events["event_date"], format="%Y-%m-%d", errors="coerce")
    if events.isna().any().any() or events.attempt_id.duplicated().any():
        raise ValueError("Use one complete dated event/censoring row per attempt.")
    if not events.event_type.isin(EVENTS).all() or not events.attempt_id.isin(attempts.attempt_id).all():
        raise ValueError("Events must reference development attempts and use stop, restart, complete, or censored.")
    if events.event_date.gt(observed_through).any():
        raise ValueError("Event/censoring dates must be within the observed dataset.")
    return events.set_index("attempt_id").to_dict("index")


def anchor_rows(attempts, uploads, options):
    outcomes = attempts.set_index("attempt_id").outcome_label
    events = (read_events(options.events, attempts, options.observed_through) if options.events else {})
    records = []
    for attempt_id, history in uploads.groupby("attempt_id", sort=False):
        origin = history.upload_date.iloc[0]
        creator = history.creator_id.iloc[0]
        event = events.get(attempt_id)
        if event and event["event_date"] < origin:
            raise ValueError(f"Event/censoring date precedes the first upload for {attempt_id}.")
        if options.task == "upload":
            days = history.upload_date.drop_duplicates().tolist()
            next_day = dict(zip(days, days[1:]))
            for row in history.itertuples():
                age = (row.upload_date - origin).days + 1
                if age > options.max_age_days:
                    break
                following = next_day.get(row.upload_date)
                observed = row.upload_date + WEEK <= options.observed_through
                label = int(following is not None and following <= row.upload_date + WEEK) if observed else None
                records.append((row.youtube_id, attempt_id, creator, origin, row.upload_date, age,
                                row.youtube_id, label, "eligible" if observed else "incomplete_followup"))
            continue

        cutoffs = (options.weeks if options.task == "weekly"
                   else range(1, options.max_age_days // 7 + 1))
        for week in cutoffs:
            age = 7 * week
            date = origin + pd.Timedelta(days=age - 1)
            label, status = checkpoint_label(options, date, event, outcomes[attempt_id])
            records.append((f"{attempt_id}__d{age}", attempt_id, creator, origin, date, age,
                            None, label, status))
    return pd.DataFrame(records, columns=["anchor_id", "attempt_id", "creator_id", "origin",
                                         "anchor_date", "age_days", "youtube_id", "label", "status"])


def checkpoint_label(options, date, event, outcome):
    if date > options.observed_through:
        return None, "checkpoint_not_observed"
    if options.task == "weekly":
        if event and event["event_date"] <= date:
            return None, "event_or_censoring_already_known"
        label = LABELS.get(outcome)
        return label, "eligible" if label is not None else "unknown_day75_outcome"

    if event is None:
        return None, "no_reviewed_event_record"
    event_date, kind = event["event_date"], event["event_type"]
    if event_date <= date:
        return None, "event_or_censoring_already_known"
    if event_date < date + WEEK and kind == "censored":
        return None, "incomplete_followup"
    return int(kind in {"stop", "restart"} and event_date <= date + WEEK), "eligible"
