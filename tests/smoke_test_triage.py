from agents.triage_agent import triage_bug
from schemas import BugSubmission


def run_smoke_tests() -> None:
    samples = [
        BugSubmission(
            bug_id="BUG-201",
            title="Checkout returns HTTP 500 on payment authorization",
            description="Customers get a 500 error and cannot complete purchases on the checkout page.",
            environment="production",
            raw_logs="ERROR payment-gateway: ReadTimeoutError after 5000ms on /v1/authorize",
        ),
        BugSubmission(
            bug_id="BUG-202",
            title="Order history search filters ignore date range",
            description="Filtering orders by custom date range fails; users must export CSV manually as a workaround.",
            environment="production",
        ),
        BugSubmission(
            bug_id="BUG-203",
            title="CSV export fails when optional notes column has commas",
            description="Bulk export skips optional notes formatting on edge-case rows; standard export works.",
            environment="production",
        ),
        BugSubmission(
            bug_id="BUG-204",
            title="Outdated annual plan price badge shown on main pricing banner",
            description="Pricing banner displays an old promo label ahead of today's launch campaign; checkout charges right amount.",
            environment="production",
        ),
        BugSubmission(
            bug_id="BUG-205",
            title="Minor typo in notification preferences tooltip",
            description="Tooltip says 'recieve' instead of 'receive' on account settings page.",
            environment="staging",
        ),
        BugSubmission(
            bug_id="BUG-206",
            title="App feels sluggish sometimes",
            description="Things seem slow occasionally.",
            environment="unknown",
        ),
    ]

    for sample in samples:
        result = triage_bug(sample)
        print(f"=== {sample.bug_id}: {sample.title} ===")
        print(result.model_dump())
        print()


if __name__ == "__main__":
    run_smoke_tests()