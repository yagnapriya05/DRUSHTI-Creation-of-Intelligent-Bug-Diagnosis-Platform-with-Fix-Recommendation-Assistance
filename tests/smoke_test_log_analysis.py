from agents.log_analysis_agent import analyze_logs


def run_smoke_tests() -> None:
    cases = [
        (
            "null_attribute_error",
            "\x1b[31mERROR\x1b[0m 2026-11-29 order_service.py:88 - failed\n"
            "Traceback (most recent call last):\n"
            "  File \"/app/routes/orders.py\", line 42, in create_order\n"
            "    return service.checkout(payload)\n"
            "  File \"/app/services/order_service.py\", line 88, in checkout\n"
            "    total += item.price.amount\n"
            "AttributeError: 'NoneType' object has no attribute 'amount'",
            None,
        ),
        (
            "timeout_connection_failure",
            "2026-11-29T10:12:01Z ERROR payment_client.py:61 - Connection to billing-db:5432 timed out after 5000ms\n"
            "sqlalchemy.exc.OperationalError: (psycopg2.OperationalError) connection timed out",
            "Payment authorization fails during peak traffic",
        ),
        (
            "serialization_validation_error",
            "TypeError: Object of type UUID is not JSON serializable\n"
            "  at serializePayload (/srv/app/src/webhooks/dispatcher.ts:77:11)\n"
            "  at dispatchWebhook (/srv/app/src/webhooks/dispatcher.ts:31:9)",
            None,
        ),
        (
            "unstructured_or_missing_logs",
            "Users seeing random 502s when saving profile settings, no stack trace captured.",
            None,
        ),
    ]

    for name, logs, hint in cases:
        out = analyze_logs(logs, context_hint=hint)
        print(f"=== {name} ===")
        print(out.model_dump())
        print()


if __name__ == "__main__":
    run_smoke_tests()