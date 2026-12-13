
import csv
from pathlib import Path
from data_access import EvidenceRepository

dataset = Path(__file__).resolve().parent.parent / "dataset"
repo = EvidenceRepository(dataset)

with (dataset / "marketing_requests.csv").open(
    encoding="utf-8", newline=""
) as f:
    requests = list(csv.DictReader(f))

found = 0

for request in requests:
    try:
        evidence = repo.get_case_evidence(
            case_id=request["case_id"],
            campaign_id=request["campaign_id"],
            as_of=request["as_of"],
        )
    except (ValueError, LookupError):
        continue

    if evidence.ab_test_arms or evidence.video_segments:
        print(
            request["case_id"],
            request["campaign_id"],
            request["as_of"],
            "| A/B arms:", len(evidence.ab_test_arms),
            "| Video segments:", len(evidence.video_segments),
        )
        found += 1

print(f"\nFound {found} cases with relevant evidence.")
